"""Quality and cost histories for host-verified worker observations."""
import hashlib
import json
import re
from statistics import median

OUTCOMES = ("accepted", "reworked", "rejected")
WIDTH = {"pair": 2, "trio": 3, "quad": 4}
FACTORS = dict(tokens="usage_tokens", time="elapsed_ns", retries="retries")
METRICS = (*FACTORS.values(), "startup_ns", "work_ns", "calls")
NONLOCAL_DEFAULTS = ("go_worker", "free_worker")


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _pin(value):
    return type(value) is str and bool(re.fullmatch("[a-f0-9]{64}", value))


def validate_factors(factors, choices):
    if (type(factors) is not dict or set(factors) != set(choices) or len(choices) != len(factors)
            or any(type(row) is not dict or row.keys() != FACTORS.keys()
                   or any(type(band) is not str or band not in ("low", "mid", "high", "unknown")
                          for band in row.values()) for row in factors.values())):
        raise ValueError("invalid_experience_factors")
    return True


def _number(value):
    return type(value) is int and 0 <= value < 2**63


def _observed(node):
    return (node.get("outcome") == "returned" and _pin(node.get("evidence"))
            and type(node.get("thread")) is str and bool(node["thread"].strip()))


def _cost(rows, retries=None):
    # Only returned rows can carry observed costs. Keep the attempt count,
    # but never rank a partial group as if its observed portion were the total.
    if not all(map(_observed, rows)):
        return {**dict.fromkeys(METRICS), "calls": len(rows)}

    def total(field):
        counts = [r.get(field) for r in rows]
        return sum(counts) if all(map(_number, counts)) else None

    startup = total("startup_ns")
    work = elapsed = None
    if all(_number(r.get("started_ns")) and _number(r.get("ended_ns"))
           and r["ended_ns"] >= r["started_ns"] for r in rows):
        work = sum(r["ended_ns"] - r["started_ns"] for r in rows)
        # Wall span counts parallel work once. Work is the sum of worker intervals.
        if startup is not None and all(r["started_ns"] >= r["startup_ns"] for r in rows):
            elapsed = max(r["ended_ns"] for r in rows) - min(r["started_ns"] - r["startup_ns"] for r in rows)
    return dict(calls=len(rows), usage_tokens=total("usage_tokens"), startup_ns=startup,
                work_ns=work, elapsed_ns=elapsed, retries=total("retries") if retries is None else retries)


def _eligible(node):
    return (_observed(node) and node.get("coverage") != "structure_only"
            and node.get("issue") not in ("blocked", "unsafe", "held"))


def _swarm_scores(sub, rows, prefix):
    """Reconstruct role-to-judge bindings from the graph and verified flat payloads."""
    links = {(prefix + a, prefix + b) for a, b, action in sub.get("edges", []) if action == "finding"}
    current = {}
    scores = {}
    for judge in rows:
        if judge["role"] != "quality":
            current[judge["role"]] = judge
            continue
        if not _eligible(judge) or type(judge.get("output")) is not list:
            continue
        # A later repair replaces the prior result for this role. A stale edge
        # must never transfer the new review back to the original assignment.
        for role, member in current.items():
            if ((member["key"], judge["key"]) not in links or not _eligible(member)
                    or judge["thread"] == member["thread"] or judge["evidence"] == member["evidence"]
                    or role in (judge.get("held") or [])):
                continue
            selected = [s for s in judge["output"] if s["role"] == role]
            if len(selected) != 1:
                continue
            score, issue = selected[0].get("score"), selected[0].get("issue")
            if type(score) is not int or not 0 <= score <= 100:
                continue
            if issue == "none" and score >= 70:
                label = "accepted"
            elif issue in ("missing", "mismatch", "unsupported", "invalid"):
                label = "rejected"
            else:
                continue
            scores[member["key"]] = (label, judge["evidence"])
    return scores


def _team_result(sub, rows, scores, terminal):
    latest = {r["role"]: r for r in rows if r["role"] != "quality"}
    if not latest or any(r["key"] not in scores for r in latest.values()):
        return None
    labels = [scores[r["key"]][0] for r in latest.values()]
    if "rejected" in labels:
        return "rejected"
    if sub.get("state") != "ready":
        return None
    if terminal == "rejected":
        return "rejected"
    return "reworked" if sub.get("repairs") or terminal == "reworked" else "accepted"


def _profile_features(node, stage):
    phase = ("check" if node["role"] == "quality" or stage.startswith("verify_") else
             "revise" if node.get("round") else "dispatch")
    return dict(role=node["role"], stage=phase, issue="none")


class Book:
    def __init__(self, store, scope, shape):
        if (not isinstance(shape, (list, tuple)) or len(shape) < 2
                or not all(type(v) is str and v.strip() for v in (scope, *shape[:2]))):
            raise ValueError("invalid_experience_family")
        self.store = store
        self.family = ["maf13/experience/1", scope, *shape[:2]]

    def _key(self, axis, features):
        if axis not in ("assignment", "formation", "stage_mode"):
            raise ValueError("unknown_experience_axis")
        return _digest([*self.family, axis, features["stage"], features["role"], features.get("issue", "none")])

    def record(self, case, report, witness, assessments=(), outcome=None):
        """Store costs and quality independently, so a late rating never duplicates cost.

        The host must authenticate assessments against an independent review.
        No content, paths or prompts enter the store.
        """
        if not case or not _pin(witness) or outcome not in (*OUTCOMES, None):
            raise ValueError("invalid_experience_source")
        rows = report["records"]
        nodes = {r["key"]: r for r in rows}
        if len(nodes) != len(rows):
            raise ValueError("duplicate_experience_node")
        grades = {}
        for item in assessments:
            node = nodes.get(item.get("key"))
            if (not node or not _eligible(node) or node.get("held") or node["key"] in grades
                    or item.get("evidence") != node["evidence"] or item.get("outcome") not in OUTCOMES
                    or not _pin(item.get("witness")) or item["witness"] == node["evidence"]):
                raise ValueError("invalid_individual_assessment")
            grades[node["key"]] = (item["outcome"], item["witness"])

        events = []

        def add(axis, features, choice, unit, members, grade, retries=None):
            key = self._key(axis, features)
            identity = [key, case, unit]
            source = _digest([[r["key"], r.get("evidence")] for r in members])
            events.append((_digest([identity, "cost"]), key, dict(choice=choice, source=source,
                           witness=witness, cost=_cost(members, retries))))
            if grade:
                events.append((_digest([identity, "quality"]), key, dict(choice=choice, source=source,
                               outcome=grade[0], witness=grade[1])))

        stages = report.get("stages")
        if stages is None:
            stages = [dict(key="", stage="", mode="swarm", state="returned")]
        for step in stages:
            stage, mode, key = step["stage"], step["mode"], step["key"]
            prefix = key + "_" if key else ""
            group = [r for r in rows if r["key"].startswith(prefix) and (not key or r.get("stage") == stage)]
            if not group:
                continue
            retries = None
            if mode == "swarm":
                sub = report.get("subteams", {}).get(key, {}) if key else report
                scores = _swarm_scores(sub, group, prefix)
                fixes = {prefix + b for _, b, action in sub.get("edges", []) if action == "specific_fix"}
                if "edges" in sub:
                    retries = len(fixes)
                for node in group:
                    add("assignment", _profile_features(node, stage), node["profile"], node["key"],
                        [node], scores.get(node["key"]), int(node["key"] in fixes) if retries is not None else None)
                # The final verdict is attributable to a formation only if it owned the entire run.
                result = _team_result(sub, group, scores, outcome if len(stages) == 1 else None)
                grade = (result, witness) if result else None
                formation = sub.get("formation")
                initial = {r["role"] for r in group if r["role"] != "quality" and r.get("round") == 0}
                if WIDTH.get(formation) == len(initial):
                    add("formation", dict(role="lead", stage="plan"), formation, key, group, grade, retries)
            else:
                # Freehand uses several calls under the same assignment. Only the last yields a finding.
                node = group[-1]
                if len({(r["role"], r["profile"]) for r in group}) != 1:
                    raise ValueError("inconsistent_single_assignment")
                grade = grades.pop(node["key"], None)
                if grade and (step["state"] != "returned" or step.get("result", {}).get("gap")):
                    raise ValueError("unconfirmed_assignment")
                add("assignment", _profile_features(node, stage), node["profile"], key, group, grade)
            if key:
                add("stage_mode", dict(role="lead", stage=stage), mode, key, group, grade, retries)
        if grades:
            raise ValueError("unbound_assessment")
        return sum(self.store.append(*event) for event in events)

    def stats(self, axis, features, options):
        history = self.store.events(self._key(axis, features))
        result = {}
        for option in options:
            rows = [r for r in history if r["choice"] == option]
            labels = [r["outcome"] for r in rows if "outcome" in r]
            costs = [r["cost"] for r in rows if "cost" in r]
            n = len(labels)
            score = (1 + labels.count("accepted") + .5 * labels.count("reworked")) / (n + 2)
            band = ("new" if not n else "limited" if n < 3 else "proven" if score >= .7
                    else "weak" if score < .42 else "mixed")
            stats = dict(n=n, score=score, band=band, observations=len(costs), measured={})
            for name in METRICS:
                values = [c[name] for c in costs if c[name] is not None]
                stats[name] = median(values) if values else None
                stats["measured"][name] = len(values)
            result[option] = stats
        return result

    def recommend(self, axis, features, options, default):
        """Respect admission and cold-start defaults. Compare costs only after quality."""
        if default not in options or default in NONLOCAL_DEFAULTS:
            raise ValueError("ineligible_default")
        stats = self.stats(axis, features, options)
        ratings = {k: v["band"] for k, v in stats.items()}
        factors = {k: {} for k in options}
        for name, field in FACTORS.items():
            values = [s[field] for s in stats.values() if s[field] is not None]
            for k, s in stats.items():
                v = s[field]
                factors[k][name] = ("unknown" if v is None else "mid" if min(values) == max(values)
                                    else "low" if v == min(values) else "high" if v == max(values) else "mid")
        validate_factors(factors, options)
        eligible = [k for k in options if k not in NONLOCAL_DEFAULTS and stats[k]["n"] >= 3]
        best = max((stats[k]["score"] for k in eligible), default=0)
        leaders = [k for k in eligible if stats[k]["score"] == best]
        if leaders and (best >= .7 or ratings[default] == "weak" or default in leaders):
            common = [f for f in ("retries", "usage_tokens", "elapsed_ns")
                      if all(stats[k]["measured"][f] >= 3 for k in leaders)]
            default = min(leaders, key=lambda k: ([stats[k][f] for f in common], k != default))
        return dict(default=default, ratings=ratings, factors=factors, samples=sum(s["n"] for s in stats.values()))
