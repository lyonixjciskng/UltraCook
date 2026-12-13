"""Offline context experiment on two bundled rule catalogs. No model calls."""
import argparse
import json

from aiops100.validation import RESOURCES, read_json
from .memory import History
from .storage import Ephemeral, canonical, digest

GOAL = "Identify the same rule IDs added in version 1.1.0 in both catalogs."
RULES = ["Read only.", "Reject missing evidence or conflicting IDs.",
         "Keep independent review pending."]
SKILLS = {"verify": "aiops-verification", "handover": "aiops-handover"}
FEATURES = dict(role="logic", stage="check", issue="none")
OPTIONS = ("full", "fields", "counts")
MODES = ("all", "scoped", "learned", "counts")


def catalogs():
    return {lang: read_json(RESOURCES / lang / ".aiops" / "rules.json") for lang in ("en", "ru")}


def skill(name):
    if name not in SKILLS.values():
        raise ValueError("unavailable skill")
    return (RESOURCES / "en" / ".agents" / "skills" / name / "SKILL.md").read_text(encoding="utf-8")


def project(data, choice):
    if choice == "full":
        return data
    if choice == "fields":
        return {lang: [{k: row[k] for k in ("id", "version")} for row in rows]
                for lang, rows in data.items()}
    if choice == "counts":
        return {lang: len(rows) for lang, rows in data.items()}
    raise ValueError("unknown context choice")


def verify(data):
    result = []
    for lang in ("en", "ru"):
        rows = data.get(lang)
        if not isinstance(rows, list) or not rows:
            raise ValueError("rule IDs and versions required")
        found = {}
        for row in rows:
            if not isinstance(row, dict) or not all(isinstance(row.get(k), str) and row[k].strip()
                                                    for k in ("id", "version")):
                raise ValueError("missing rule ID or version")
            if row["id"] in found:
                raise ValueError("duplicate rule ID")
            found[row["id"]] = row["version"]
        result.append(found)
    if result[0] != result[1]:
        raise ValueError("catalogs disagree")
    return {"count": len(result[0]), "added": sorted(k for k, v in result[0].items() if v == "1.1.0")}


def observe(history, sample):
    """Measure equivalent results on a local exercise. Never touch live project memory."""
    reference = verify(sample)
    for choice in OPTIONS:
        view = project(sample, choice)
        try:
            same = verify(view) == reference
        except ValueError:
            same = False
        key = history.key("context", FEATURES)
        history.store.append(digest(canonical([key, sample, choice])), key,
                             dict(choice=choice, outcome="accepted" if same else "rejected"))


def choose(history, data):
    scores = history.compare("context", FEATURES, OPTIONS)
    if not any(row["n"] for row in scores.values()):
        return "full"
    return min(OPTIONS, key=lambda opt: (-scores[opt]["score"], len(canonical(project(data, opt)))))


def packet(stage, mode, choice, data, evidence=None):
    """Construct a fresh host-controlled input. A previous prompt is never appended."""
    if mode not in MODES or stage not in SKILLS:
        raise ValueError("unknown mode or stage")
    selected = SKILLS.values() if mode == "all" else [SKILLS[stage]]
    body = dict(goal=GOAL, rules=RULES, step=stage, skills={key: skill(key) for key in selected})
    if stage == "verify" or mode == "all":
        body["catalogs"] = project(data, choice)
    if stage == "handover":
        if not isinstance(evidence, dict) or evidence.get("source") != digest(canonical(data)):
            raise ValueError("missing or stale evidence")
        if evidence != dict(verify(data), source=evidence["source"]):
            raise ValueError("unexpected handover content")
        body["evidence"] = evidence
    return json.loads(canonical(body))


def run(data, mode, history):
    choice = "counts" if mode == "counts" else "full"
    if mode == "learned":
        choice = choose(history, data)
    first = packet("verify", mode, choice, data)
    packets = [first]
    try:
        observation = verify(first["catalogs"])
    except ValueError as exc:
        return dict(mode=mode, choice=choice, packets=packets, error=str(exc))
    observation["source"] = digest(canonical(data))
    packets.append(packet("handover", mode, choice, data, observation))
    return dict(mode=mode, choice=choice, packets=packets, result=packets[-1]["evidence"])


def experiment(mode="compare", mismatch=False):
    data = catalogs()
    history = History(Ephemeral(), "offline-example", "review", "catalogs")
    # Use only the earlier catalog subset as a calibration exercise.
    if mode in ("learned", "compare"):
        observe(history, {lang: [r for r in rows if r["version"] == "1.0.0"]
                          for lang, rows in data.items()})
    if mismatch:
        data["ru"][-1]["id"] = "DEMO-CHANGED"
    return [run(data, name, history) for name in (MODES if mode == "compare" else [mode])]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("compare", *MODES), default="compare")
    parser.add_argument("--mismatch", action="store_true", help="change one ID without changing the count")
    parser.add_argument("--show", action="store_true", help="show complete local inputs as JSON")
    args = parser.parse_args(argv)
    runs = experiment(args.mode, args.mismatch)
    if args.show:
        print(json.dumps(runs, indent=2))
    else:
        print("Ultra Cook  /  offline context experiment  /  UTF-8 bytes")
        for row in runs:
            sizes = [len(canonical(p)) for p in row["packets"]]
            print(f"{row['mode']:8} {row['choice']:7} {sum(sizes):7}  " +
                  ("STOP " + row["error"] if "error" in row else " -> ".join(
                      "+".join(p["skills"]) for p in row["packets"])))
        if "result" in runs[0]:
            print("Added IDs  /  " + ", ".join(runs[0]["result"]["added"]))
    if args.mode == "compare":
        results = [r.get("result") for r in runs[:-1]]
        return 0 if all(results) and results.count(results[0]) == len(results) and (
            runs[-1].get("error") == "rule IDs and versions required") else 2
    return 2 if "error" in runs[0] else 0


if __name__ == "__main__":
    raise SystemExit(main())
