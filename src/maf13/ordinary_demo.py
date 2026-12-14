"""A local lead checks a list comparison while its ordinary team works."""
from collections import Counter
import json

from maf11.storage import Ephemeral, digest
from . import Matrix


def run(mismatch=False):
    left, right = [1, 2, 2, 3], [2, 3, 4, 4]
    goal = f"/ultracook Compare {left} and {right} as sets.\nAcceptance:\n1. Count unique common values.\n2. Do not count duplicates."
    stages = ("compare", "calculate", "test", "synthesize", "verify_recompute", "independent")
    engine = Matrix(Ephemeral(), "demo", "review", "arithmetic")

    def worker(job):
        if job["stage"] == "compare":
            assert job["operations"] == list(stages[:-2])
            values = set(left) & set(right)
            if mismatch:
                values.remove(2)
            result = sorted(values)
            finding = json.dumps(result)
            return dict(finding=finding, observation={"evidence": digest(finding.encode())})

        # Recompute from the inputs before consulting the proposed result.
        expected = sorted(Counter(left).keys() & Counter(right).keys())
        if json.loads(job["previous"]) != expected:
            raise ValueError("comparison_mismatch")
        return dict(finding=json.dumps(expected), checks={
            "c1": f"Recounted {len(expected)} distinct common values.",
            "c2": "Used keys only, ignoring multiplicity.",
        }, observation={"evidence": digest(json.dumps([left, right, expected]).encode())})

    handle = engine.submit(stages, goal, [], worker=worker)
    # Independent work stays with the lead. Neither side reads the other's output here.
    reference = sorted({value for value in left if value in right})
    report = handle.join()
    print("Ordinary Ultra / local callbacks / one join")
    if report["state"] != "pending_review":
        print("NEEDS_LEAD", report.get("error") or
              next((r["error"] for r in report.get("stages", []) if "error" in r), report["state"]))
        return 2
    answer = json.loads(report["stages"][-1]["result"]["finding"])
    if (answer != reference or report["coverage"]["needs_lead"]
            or report["inline_group"] != list(stages[:-2])):
        print("NEEDS_LEAD", "comparison_mismatch")
        return 2
    print("Grouped", ", ".join(report["inline_group"]))
    print("Common values", answer, "/ separate recount verified")
    print("Independent review pending")
    return 0
