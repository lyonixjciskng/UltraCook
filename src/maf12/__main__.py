"""Run a stage comparison on the bundled catalogs. No credentials or model calls."""
import argparse
import json
from pathlib import Path
from functools import partial

from aiops100.validation import RESOURCES, read_json
from maf11.storage import Ephemeral
from . import Matrix


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mismatch", action="store_true", help="replace one ID, keeping both counts equal")
    parser.add_argument("--guest-dir", type=Path, help="trusted Windows QEMU asset bundle")
    parser.add_argument("--guest-sha256", help="trusted SHA-256 for its assets.json")
    args = parser.parse_args(argv)
    if bool(args.guest_dir) != bool(args.guest_sha256):
        parser.error("Provide both guest options together")
    rows = {k: read_json(RESOURCES / k / ".aiops" / "rules.json") for k in ("en", "ru")}
    ids = {k: sorted(item["id"] for item in v) for k, v in rows.items()}
    if args.mismatch:
        ids["ru"][-1] = "DEMO-CHANGED"
    sources = {lang: "\n".join(values) + "\n" for lang, values in ids.items()}

    def choose(packet):
        if packet["stage"] == "collect":
            return "freehand" if args.guest_dir else "guided"
        return "structured"

    def worker(job):
        if job["mode"] == "guided":
            return dict(finding=str(len(job["sources"]["en"].splitlines())))
        counts = [len(v) for v in ids.values()]
        if any(len(set(v)) != len(v) for v in ids.values()) or ids["en"] != ids["ru"]:
            raise ValueError("catalog_mismatch")
        if job["previous"]["finding"] != str(counts[0]):
            raise ValueError("wrong_count")
        return dict(finding=f"Both catalogs have the same {counts[0]} IDs.",
                    checks={"c1": "Compared sorted IDs and checked uniqueness."})

    # This deterministic driver demonstrates the isolated shell boundary. No LLM is used.
    def model(index, prompt):
        if index == 0:
            return dict(command="wc -l < source0")
        state = json.loads(prompt.split("\n")[-1])
        if state["output"]["status"]:
            raise ValueError("guest_command_failed")
        return dict(command="", finding=state["output"]["stdout"].strip(),
                    evidence=["wc -l < source0"], limits="Fixture callback")

    options = {}
    if args.guest_dir:
        from .guest import shell
        options.update(model=model, shell=partial(shell, args.guest_dir.resolve(),
                                                  manifest_sha256=args.guest_sha256))
    matrix = Matrix(Ephemeral(), "catalog-example", "review", "research")
    result = matrix.run(["collect", "verify_grounding", "independent"],
                        "Compare the catalogs", ["The same unique IDs must occur in both."],
                        worker=worker, choose=choose, sources=sources, **options)
    print("MAF 12 / local catalog example / no model calls")
    for row in result["stages"]:
        detail = row.get("error", row["state"])
        if row.get("result", {}).get("handoff"):
            detail = "handoff only"
        print(row["stage"], row["mode"], detail, sep=" / ")
    if result["state"] == "needs_lead":
        print("NEEDS_LEAD")
        return 2
    print(result["stages"][-1]["result"]["finding"])
    print("Independent review pending")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
