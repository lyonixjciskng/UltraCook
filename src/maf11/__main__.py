"""Exercise the MAF 11 graph on the two bundled AIOPS-100 rule catalogs."""
import argparse
import json
import sqlite3
from pathlib import Path
import tempfile

from . import graph, rc_bridge
from .journal import Journal
from aiops100.validation import RESOURCES, read_json, validate_bundle

LANGUAGE = {"sources": "en", "logic": "ru"}


def select(name, axis, features, options, default):
    """Deterministic routing. Profiles are labels for this offline example."""
    if axis == "assignment" and features["role"] == "sources":
        return {"choice": "astra_high"}
    return {"choice": default}


class Paused(Exception):
    """The offline lead deliberately stops before authorizing a correction."""


def inventory(case, folder, *, journal=None, pause=False):
    """Use a scratch directory. The caller must supply an empty directory."""
    if any(folder.iterdir()):
        raise ValueError("the demo needs an empty directory")
    records, output = folder / "records", folder / "output"
    output.mkdir()
    checks = ["English and Russian catalogs list the same unique rule IDs"]
    contract = rc_bridge.make_contract(records, "catalog-demo", "lead", checks, "inventory.csv")
    rules = {lang: read_json(RESOURCES / lang / ".aiops" / "rules.json")
             for lang in LANGUAGE.values()}
    ids = {lang: {row["id"] for row in rows} for lang, rows in rules.items()}
    if ids["en"] != ids["ru"] or any(len(ids[k]) != len(rows) for k, rows in rules.items()):
        raise ValueError("catalog IDs differ or repeat")
    spec = dict(text="Check both rule counts for the release notes.", kind="review",
                domain="research", flags=["compare"], parallel=True,
                checks=checks, sources={"catalogs": "Bundled EN and RU rule files"})

    def invoke(node, packet, schema):
        role = node["role"]
        if role == "quality":
            scores = []
            for branch, report in packet["branches"].items():
                correct = report["finding"] == str(len(ids[LANGUAGE[branch]]))
                scores.append(dict(role=branch, score=100 if correct else 0,
                                   issue="none" if correct else "missing",
                                   fix="" if correct else "Count all versions of the catalog."))
            result = {"scores": scores}
        else:
            lang = LANGUAGE[role]
            rows = rules[lang]
            if role == "sources" and node["round"] == 0:
                if case == "timeout":
                    raise TimeoutError("simulated lost response")
                if case == "repair":
                    rows = [r for r in rows if r["version"] == "1.0.0"]
            result = dict(finding=str(len(rows)), evidence=[f"{lang}/.aiops/rules.json"],
                          limits="Only the bundled rules are counted.")
        return {"status": "returned", "text": json.dumps(result)}

    def decide(name, *args):
        if pause and name == "sources_0_repair":
            raise Paused
        return select(name, *args)

    run = journal.execute if journal else graph.execute
    report = run(spec, decide, invoke)
    if report["state"] != "ready":
        return report
    counts = {lang: int(report["branches"][role]["finding"]) for role, lang in LANGUAGE.items()}
    content = "language,rules\n" + "".join(f"{lang},{n}\n" for lang, n in counts.items())
    artifact = output / "inventory.csv"
    artifact.write_bytes(content.encode())
    expected = ["language,rules", f"en,{len(ids['en'])}", f"ru,{len(ids['ru'])}"]
    if artifact.read_text(encoding="utf-8").splitlines() != expected or validate_bundle():
        raise ValueError("inventory or bundle validation failed")
    rc_bridge.make_closeout(records, output, contract,
                            [f"Read back both CSV rows and compared {counts['en']} unique IDs."])
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=["repair", "clean", "timeout"], default="repair")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--journal", type=Path, help="create a private run directory")
    modes.add_argument("--resume", type=Path, help="reopen a saved run without creating a new one")
    parser.add_argument("--pause", action="store_true", help="stop before the first correction")
    args = parser.parse_args(argv)
    if args.pause and (not args.journal or args.case != "repair"):
        parser.error("--pause requires --journal and the repair case")
    print("MAF 11  /  offline catalog check  /  no model calls")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp).resolve()
        journal = None
        try:
            if args.journal or args.resume:
                catalogs = [read_json(RESOURCES / lang / ".aiops" / "rules.json")
                            for lang in LANGUAGE.values()]
                journal = Journal(args.journal or args.resume, dict(demo=1, case=args.case, catalogs=catalogs),
                                  resume=bool(args.resume))
            report = inventory(args.case, folder, journal=journal, pause=args.pause)
        except Paused:
            print("PAUSED  /  first review saved  /  correction pending")
            return 0
        except (OSError, sqlite3.Error, ValueError) as error:
            print(f"NEEDS_LEAD  /  {error}  /  no closeout")
            return 2
        finally:
            if journal:
                print(f"callbacks  /  reused {len(journal.reused)}  /  started {len(journal.started)}")
        for node in report["records"]:
            detail = node["outcome"]
            if node["role"] in LANGUAGE and detail == "returned":
                detail = f"{LANGUAGE[node['role']]}  {node['output']['finding']} rules"
            elif node["role"] == "quality" and detail == "returned":
                issues = [i["role"] for i in node["output"] if i["issue"] != "none"]
                detail = "revise " + ", ".join(issues) if issues else "counts agree"
            marker = "  [saved]" if journal and node["key"] in journal.reused else ""
            print(f"{node['key']:14} {node['profile']:14} {detail}{marker}")
        if report["state"] != "ready":
            print("NEEDS_LEAD  /  no retry  /  no closeout")
            return 2
        print("AIOPS-100  /  inventory.csv checked  /  independent review pending")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
