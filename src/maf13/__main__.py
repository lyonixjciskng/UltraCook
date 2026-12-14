"""Run a reproducible, model-free comparison on the bundled catalog data."""
import argparse
import json

from aiops100.validation import RESOURCES, read_json
from maf11.storage import Ephemeral
from . import Matrix, __version__


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--ordinary", action="store_true", help="dispatch a local comparison and join once")
    mode.add_argument("--persistent", action="store_true", help="run the two-step local Persistent board")
    parser.add_argument("--mismatch", action="store_true", help="change one ID in memory")
    args = parser.parse_args(argv)
    if args.ordinary:
        from .ordinary_demo import run
        return run(mismatch=args.mismatch)
    sources = {}
    for lang in ("en", "ru"):
        rules = read_json(RESOURCES / lang / ".aiops" / "rules.json")
        ids = sorted(row["id"] for row in rules)
        if args.mismatch and lang == "ru":
            ids[-1] = "DEMO-CHANGED"
        sources[lang] = "\n".join(ids)

    if args.persistent:
        from .persistent_demo import run
        return run(sources)

    def worker(job):
        left, right = ([line.split(": ", 1)[1] for line in job["sources"][name].splitlines()]
                       for name in ("S1", "S2"))
        if job["stage"] == "compare":
            return {"finding": f"Counts: {len(left)} and {len(right)}"}
        if set(left) != set(right) or len(set(left)) != len(left) or len(set(right)) != len(right):
            raise ValueError("catalog_mismatch")
        return {"finding": f"Both catalogs have the same {len(left)} unique IDs.",
                "checks": {"c1": "Compared membership and uniqueness."}}

    matrix = Matrix(Ephemeral(), "catalog-example", "review", "research")
    report = matrix.run(["compare", "verify_grounding", "independent"],
                        "Compare the catalogs", ["The same unique IDs must occur in both."],
                        worker=worker, sources=sources, skill="table_skill")
    print(f"Ultra Cook {__version__} / local catalog check / no model calls")
    for step in report["stages"]:
        detail = step["result"]["finding"] if "result" in step else step["error"]
        if step["stage"] != "independent":
            print(step["stage"], step["mode"], detail, sep=" / ")
    print("Coverage", json.dumps(report["coverage"], sort_keys=True))
    if report["state"] != "pending_review":
        print("NEEDS_LEAD")
        return 2
    print("Independent review pending")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
