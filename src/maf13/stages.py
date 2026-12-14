"""Stage-scoped host callbacks. The host owns admission, isolation and final acceptance."""
from copy import deepcopy
import re
import time

from maf11 import graph
from maf11.storage import require
from maf12 import freehand, routing
from . import continuation, inline
from .context import prepare, view
from .practices import acceptance_checks, guidance
from .experience import Book
from .measure import meter
from .procedures import procedure


def coverage(plan, records):
    checks = set()
    lines = {f"S{i}": set() for i in range(1, len(plan.sources) + 1)}
    guest = set()
    for row in records:
        if row["outcome"] != "returned":
            continue
        data = row.get("inputs", {})
        checks.update(data.get("checks", []))
        guest.update(data.get("guest", []))
        for source in data.get("spans", []):
            for start, end in source["shown"]:
                lines[source["id"]].update(range(start, end + 1))
    seen = {f"S{i}" for i, (_, text) in enumerate(plan.sources, 1)
            if text.strip() and len(lines[f"S{i}"]) == len(text.splitlines())}
    missing = sorted(lines.keys() - seen)
    remaining = sorted(set(range(1, len(plan.checks) + 1)) - checks)
    return dict(checks=sorted(checks), sources=sorted(seen), missing_checks=remaining,
                missing_sources=missing, guest_available=sorted(guest),
                needs_lead=bool(missing or remaining))


def _inputs(batch, sources=True):
    return dict(checks=list(batch["coverage"]["checks"]),
                spans=deepcopy(batch["local_index"]) if sources else [],
                window_bytes=batch["coverage"]["bytes"])


class Matrix:
    def __init__(self, store, project, kind, domain, *, session=None):
        self.book = Book(store, project, [kind, domain])
        self.kind, self.domain = kind, domain
        self.project, self.session = project, session

    def submit(self, stages, goal, checks, **options):
        """Start one ordinary run. Join the returned handle when the lead needs it."""
        from .ordinary import submit
        options.setdefault("group_comparisons", True)
        return submit(self, stages, goal, checks, **options)

    def run(self, stages, goal, checks, *, worker, profiles=("default",), choose=None, skill="general",
            sources=None, protected=False, select=None, invoke=None, model=None, shell=None, persist=None,
            prior=None, read_receipt=None, allow_previous=None, group_comparisons=False,
            skills_root=None, pins=None):
        """Pass only permitted inputs and profiles. Run callbacks once per assignment."""
        if protected:
            return dict(state="solo", stages=[], records=[], shell=[])
        stages = tuple(stages)
        require(len(stages) > 1 and stages[-1] in ("independent", "independent_plus")
                and not any(s.startswith("independent") for s in stages[:-1]), "review_handoff_required")
        require(isinstance(goal, str) and goal.strip(), "missing_goal")
        require(isinstance(profiles, (list, tuple)) and profiles
                and all(isinstance(p, str) and re.fullmatch("[a-z][a-z0-9_-]{0,47}", p) for p in profiles)
                and len(set(profiles)) == len(profiles), "bad_profiles")
        require(allow_previous is None or callable(allow_previous), "invalid_transfer_policy")
        try:
            criteria = acceptance_checks(goal, checks)
        except ValueError as exc:
            if str(exc) != "acceptance_limit":
                raise
            return dict(state="needs_lead", error="acceptance_limit", stages=[], records=[], shell=[])
        plan = prepare({} if sources is None else sources, criteria)
        local = guidance(goal, self.kind, skills_root, pins)
        group = ()
        if group_comparisons:
            stages, group = inline.grouped(stages, goal, self.kind, self.domain, sources, prior, criteria)
        group_prompt = " ".join(inline.OPERATIONS[op] for op in group)
        method = procedure(skill)
        records, tools, teams, repairs = [], [], {}, []
        selected = []

        def pick(axis, options, default, features):
            stats = self.book.recommend(axis, features, options, default)
            packet = dict(axis=axis, options=tuple(options), stage=features["stage"],
                          role=features["role"], **stats)
            selected.append(deepcopy(packet))
            return packet

        def decide(key, stage, previous):
            options = routing.offers(stage, private=False, parallel=select is not None and invoke is not None,
                                     shell=model is not None and shell is not None)
            features = dict(role="lead", stage=stage, issue="none")
            default = "structured" if stage.startswith("verify_") else options[0]
            packet = pick("stage_mode", options, default, features)
            packet["prior"] = "available" if previous or prior is not None else "start"
            external = choose is not None and len(options) > 1
            choice = choose(deepcopy(packet)) if external else packet["default"]
            require(choice in options, "mode_not_admitted")
            return dict(choice=choice, origin="selector" if external else "local",
                        **packet)

        def execute(key, stage, mode, previous):
            if stage.startswith("independent"):
                return dict(handoff=True, finding=previous["finding"])
            carried = previous is None and prior is not None
            if carried and (allow_previous is None or not continuation.admitted(
                    prior, self.project, self.session, read_receipt)):
                raise ValueError("prior_requires_lead")
            text = previous["finding"] if previous else prior.text if carried else ""
            if text and (continuation.restricted(goal + "\n" + text) or
                         (allow_previous is not None and allow_previous(stage, mode, text) is not True)):
                raise ValueError("prior_requires_lead")
            grouped = stage == "compare" and bool(group)
            task = goal + "\nIn one pass: " + group_prompt if grouped else goal
            if mode == "freehand" and text and continuation.restricted(
                    freehand.INSTRUCTION + " " + task + " " + text):
                raise ValueError("prior_requires_lead")
            index = int(key.split("_")[1])
            role = "test" if stage.startswith("verify_") else "logic"
            batch = view(plan, stage, index, role)
            required = batch["checks"]
            require(required, "no_visible_checks")
            if mode == "swarm":
                def team_pick(name, axis, features, options, default):
                    if axis in ("formation", "assignment"):
                        advice = pick(axis, options, default, features)
                        default = advice["default"]
                        features = dict(features, cost_bands=advice["factors"], ratings=advice["ratings"])
                    return select(name, axis, features, options.copy(), default)

                sent = {}

                def team_invoke(node, packet, schema):
                    local = view(plan, stage, index, node["role"])
                    packet["checks"] = local["checks"]
                    packet["procedure"] = method.copy()
                    has_sources = "sources" in packet
                    if has_sources:
                        packet["sources"] = local["sources"]
                        packet["source_coverage"] = local["local_index"]
                    sent[node["key"]] = _inputs(local, has_sources)
                    return invoke(node.copy(), packet, schema)

                spec = dict(text=f"{task}\nStep: {stage}", kind=self.kind, domain=self.domain, flags=[],
                            parallel=True, checks=required, sources=batch["sources"])
                if text:
                    spec["text"] += "\nPrevious finding: " + text
                if allow_previous is not None:
                    spec["allow_previous"] = lambda role, payload: allow_previous(stage, mode, payload)
                team = graph.execute(spec, team_pick, team_invoke, extract_checks=False)
                teams[key] = team
                for item in team["records"]:
                    records.append(dict(item, stage=stage, key=key+"_"+item["key"], inputs=sent.get(item["key"])))
                repairs.extend(team.get("repairs", []))
                if team["state"] != "ready":
                    return dict(gap=True, finding="Team review needs the lead")
                return dict(finding="\n".join(b["finding"] for b in team["branches"].values()))

            phase = "check" if stage.startswith("verify_") else "dispatch"
            packet = pick("assignment", list(profiles), profiles[0], dict(role=role, stage=phase, issue="none"))
            profile = choose(deepcopy(packet)) if choose and len(profiles) > 1 else packet["default"]
            require(profile in profiles, "profile_not_admitted")

            def call(suffix, callback, inputs):
                row = dict(key=f"{key}_{suffix}", role=role, profile=profile, stage=stage,
                           inputs=inputs, started_ns=time.perf_counter_ns(), retries=0, outcome="unconfirmed")
                records.append(row)
                try:
                    reply = callback()
                finally:
                    row["ended_ns"] = time.perf_counter_ns()
                require(isinstance(reply, dict), "invalid_worker_result")
                # The adapter separates authenticated metadata from the model's answer.
                observation = reply.get("observation", {})
                require(isinstance(observation, dict), "invalid_observation")
                for field in ("evidence", "thread", "startup_ns", "usage_tokens"):
                    row[field] = observation.get(field)
                if observation.get("held") or observation.get("transferable", True) is not True:
                    row["held"] = True
                    raise ValueError("held_for_lead")
                row["outcome"] = "returned"
                return reply

            if mode == "freehand":
                trace = []
                tools.append(dict(stage=stage, trace=trace))
                source_files = {f"source{i}": s for i, s in enumerate(batch["sources"].values())}

                def ask(i, prompt):
                    if continuation.restricted(prompt):
                        raise ValueError("restricted_freehand_input")
                    return call(f"shell_{i}", lambda: model(i, prompt, profile), _inputs(batch, False))

                def guest(command, files):
                    returned = shell(command, files)
                    if returned["status"] == 0:
                        records[-1]["inputs"]["guest"] = list(batch["sources"])
                    return returned

                save = None if persist is None else lambda i, event: persist(stage, i, event)
                result, _ = freehand.cycle(f"{task}\nStep: {stage}", required, source_files, text,
                                           ask, guest, trace=trace, persist=save)
            else:
                job = dict(stage=stage, mode=mode, goal=task, checks=required.copy(), profile=profile,
                           sources=batch["sources"], source_coverage=batch["local_index"],
                           previous=text, procedure=method.copy())
                if grouped:
                    job["operations"] = list(group)
                reply = call("worker_0", lambda: worker(job), _inputs(batch))
                if mode == "structured" or stage.startswith("verify_"):
                    seen = reply.get("checks")
                    require(isinstance(seen, dict) and set(seen) == {f"c{i+1}" for i in range(len(required))}
                            and all(isinstance(v, str) and v.strip() for v in seen.values()), "incomplete_checks")
                result = {k: reply[k] for k in ("finding", "checks", "gap", "evidence", "limits") if k in reply}
            require(isinstance(result.get("finding"), str) and result["finding"].strip(), "missing_finding")
            return result

        rows = routing.run(stages, decide, execute)
        summary = coverage(plan, records)
        ready = (not summary["needs_lead"] and len(rows) == len(stages)
                 and all(r["state"] == "returned" and not r["result"].get("gap") for r in rows))
        report = dict(state="pending_review" if ready else "needs_lead", stages=rows, records=records,
                      local=local, checks=criteria, inline_group=list(group),
                      subteams=teams, repairs=repairs, shell=tools, coverage=summary, selections=selected)
        report["usage"] = meter(report)
        return report
