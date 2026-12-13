"""Check a corrected instruction with Rust memory, routing and context plus the Python graph."""
import argparse
import json
from pathlib import Path
import shutil
import tempfile

from maf11 import graph
from maf11.native import Native, NativeError
from maf11.storage import canonical, digest, require

RUST = Path(__file__).resolve().parents[1] / "rust"


def fingerprint(value):
    return digest(canonical(value))


def resolve(native, work):
    # This fixture is copied so even a failed run leaves the checkout unchanged.
    shutil.copytree(RUST / "memory/fixtures", work / "fixtures")
    shutil.copyfile(RUST / "memory/Cargo.toml", work / "Cargo.toml")

    def memory(*args):
        return native.json("harness-memory-pilot", *args, ULTRACOOK_MEMORY_DIR=work)

    memory("seed", "--cinema")
    query = "fixtures/cinema-query.json"
    previous = memory("query", "--request", query)
    chain = previous["selected"]["chain"]
    memory("correct", "--decision-id", chain["decision_id"], "--expected-previous", chain["revision_id"],
           "--summary", "Updated cinema failover procedure", "--source", "fixtures/cinema-v2.md")
    current = memory("query", "--request", query)
    require(current["status"] == "verified", "memory unresolved")
    latest = current["selected"]["chain"]
    require(latest["previous_revision_id"] == chain["revision_id"], "broken revision chain")
    return previous, current


def route(native, work, current):
    chain = current["selected"]["chain"]
    version = chain["version"]
    doc = dict(project_id=chain["project_id"], revision_id=chain["revision_id"],
               version_id=version["id"], logical_path=version["logical_path"],
               sha256=version["sha256"], content_bytes=current["content_bytes"])
    facts = dict(schema="harness-maf-memory/1", run_id="fixture-run",
                 trace_id="trace:fixture-run", document=doc)
    constraints = ["use_exact_revision", "cite_version_and_line",
                   "preserve_player_number", "no_external_actions"]
    request = dict(schema="harness-maf-cinema-route-request/1", run_id=facts["run_id"],
                   trace_id=facts["trace_id"], facts=facts, facts_sha256=fingerprint(facts),
                   criterion=dict(goal=current["query"], source_version=version["id"],
                                  required_constraints=constraints))
    journal = work / "route.json"
    plan = native.json("router-matrix", "cinema-route", journal, payload=request)
    require(plan["readiness"]["instruction"]["status"] == "ready", "route blocked")
    replay = native.json("router-matrix", "cinema-replay", journal, payload=request)
    require(replay["route"] == plan["route"] and replay["source"] == plan["source"],
            "route replay mismatch")
    return plan


def assemble(native, work, plan, goal):
    def write(name, data):
        path = work / name
        path.write_bytes(canonical(data))
        return path

    src = plan["source"]
    role = plan["target"]["role"]
    template = {"schema": "context.prompt-template/1", "roles": [role], "styles": [
        dict(task_intro="Check the active revision.", evidence_intro="Source", reverse_requirements=False)]}
    write("template.json", template)
    pin = dict(id=src["version_id"], version=src["revision_id"], sha256=src["sha256"])
    line = dict(number=int(src["locator"].split(":")[1]), required=True, mode="verbatim")
    date = "2026-07-01T00:00:00Z"
    catalog = write("catalog.json", dict(
        schema="context.local-catalog/1", project_id=src["project_id"], manifests=[],
        sources=[dict(pin=pin, path="instruction.md", available_at=date, lines=[line])],
        templates=[dict(pin=dict(id="prompt:quote", version="1", sha256=fingerprint(template)),
                        path="template.json")]))
    task = dict(goal=goal, requirements=["Use the current revision."], acceptance=["Cite the exact line."])
    request = write("request.json", dict(
        schema_version="1.0.0", kind="context.request", operation_id=plan["run_id"],
        trace_id=plan["trace_id"], payload=dict(
            task=task, target={k: plan["target"][k] for k in ("provider", "model_id", "role")},
            scope=dict(project_id=src["project_id"], audience="local", as_of=date,
                       allowed_sources=[pin], allowed_manifests=[]),
            budget=dict(max_input_tokens=2048, reserve_output_tokens=128), route=[])))
    prepared = native.json("harness-context", "prepare", request, catalog)
    signature = fingerprint(prepared)
    decision = write("selection.json", dict(
        schema="context.selection-response/1", input_sha256=signature,
        decision=dict(id="choice:source", model_id="local-fixture", origin="fixture",
                      request=dict(id="request:source", version="1", sha256=signature)),
        receipt=None, template=prepared["templates"][0]["pin"], template_why="Matches the assigned role.",
        selected=[dict(source=pin, locator=src["locator"], why="The routed revision and line.")]))
    context = native.json("harness-context", "run", request, catalog, decision, "-", work / "journal")
    fragment, = context["payload"]["fragments"]
    require(fragment["source"] == pin and fragment["excerpt"] == src["excerpt"], "wrong fragment")
    return fragment


def check_graph(fragment, goal, current):
    spec = dict(text=goal, kind="review", domain="research", flags=["compare"], parallel=True,
                checks=["The quote and its location match the active source."], sources=fragment)

    def invoke(node, packet, schema):
        if node["role"] == "quality":
            votes = []
            for role, report in packet["branches"].items():
                ok = (report["finding"] == fragment["excerpt"] and
                      report["evidence"] == [fragment["source"]["id"], fragment["locator"]])
                votes.append(dict(role=role, score=100 if ok else 0, issue="none" if ok else "mismatch",
                                  fix="" if ok else "Read the active revision."))
            reply = {"scores": votes}
        else:
            src = packet["sources"]
            if node["role"] == "logic":
                # Check the quote against the underlying bytes independently of the excerpt.
                data = bytes(current["content_bytes"])
                require(digest(data) == src["source"]["sha256"], "unexpected source")
                line = int(src["locator"].removeprefix("line:"))
                finding = data.decode("utf-8").splitlines()[line - 1]
            else:
                finding = src["excerpt"]
            reply = dict(finding=finding, evidence=[src["source"]["id"], src["locator"]],
                         limits="Local fixture. No live reviewer.")
        return {"status": "returned", "text": json.dumps(reply)}

    report = graph.execute(spec, lambda *args: {"choice": args[-1]}, invoke)
    require(report["state"] == "ready", "review needs lead")
    return report["branches"]["sources"]


def run(native, work, stale=False):
    previous, current = resolve(native, work)
    plan = route(native, work, current)
    selected = previous if stale else current
    (work / "instruction.md").write_bytes(bytes(selected["content_bytes"]))
    fragment = assemble(native, work, plan, current["query"])
    return check_graph(fragment, current["query"], current)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stale", action="store_true", help="substitute old bytes after routing")
    parser.add_argument("--bin-dir", type=Path, help="directory with the trusted Rust binaries")
    args = parser.parse_args()
    native = Native(args.bin_dir) if args.bin_dir else Native.from_workspace(RUST)
    try:
        with tempfile.TemporaryDirectory() as temp:
            finding = run(native, Path(temp), args.stale)
    except NativeError as exc:
        if len(exc.args) == 3 and b'"source_sha_mismatch"' in exc.args[2]:
            print("STOP / source_sha_mismatch / the file differs from the routed revision")
            return 2
        print(f"STOP / {exc.args[0]}")
        return 2
    except ValueError as exc:
        print(f"STOP / {exc.args[0]}")
        return 2
    print(json.dumps(finding, ensure_ascii=False))
    print("Local graph ready / independent review pending")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
