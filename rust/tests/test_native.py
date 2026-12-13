"""Cross-language contract tests. Build the locked Rust workspace first."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from uuid import uuid4

from maf11.native import Native, NativeError
from maf11.storage import canonical, digest

RUST = Path(__file__).resolve().parents[1]
ROOT = RUST.parent


class NativeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.native = Native.from_workspace(RUST)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name) / "local demo"
        self.work.mkdir()

    def test_memory_router_context_and_team(self):
        def review(*args):
            return subprocess.run([sys.executable, "-X", "utf8", ROOT / "examples/native_review.py",
                                   "--bin-dir", self.native.directory, *args], cwd=self.work,
                                  capture_output=True, encoding="utf-8", timeout=40)
        good = review()
        self.assertEqual(good.returncode, 0, good.stderr + good.stdout)
        observed = json.loads(good.stdout.splitlines()[0])
        self.assertEqual(observed["evidence"], ["cinema-player-v2", "line:3"])
        source = (RUST / "memory/fixtures/cinema-v2.md").read_text(encoding="utf-8")
        self.assertEqual(observed["finding"], source.splitlines()[2])
        self.assertIn("independent review pending", good.stdout)
        stale = review("--stale")
        self.assertEqual(stale.returncode, 2, stale.stderr)
        self.assertIn("source_sha_mismatch", stale.stdout)
        self.assertNotIn("graph ready", stale.stdout)

    def test_matrix_requires_a_consistent_replay(self):
        sample = RUST / "router/examples"
        journal = self.work / "route.json"
        report = self.native.json("router-matrix", "compare", sample / "drawing.json",
                                  sample / "decisions.json", journal)
        self.assertEqual([r["stop"]["status"] for r in report["runs"]], ["clarify", "complete"])
        self.assertFalse(report["model_invoked"])
        self.assertEqual(self.native.json("router-matrix", "replay", journal)["status"], "verified")
        wrong = json.loads(journal.read_bytes())
        wrong["runs_sha256"] = "0" * 64
        journal.write_bytes(canonical(wrong))
        with self.assertRaises(NativeError):
            self.native.json("router-matrix", "replay", journal)

    def test_experience_and_experiment(self):
        fixtures = RUST / "experience/demo"
        summary = self.native.json("experience-profile", fixtures / "sample.json", fixtures / "selection.json")
        self.assertEqual(summary["unique_attempts"], 12)
        self.assertEqual(summary["provenance"], "synthetic_fixture")
        self.assertTrue(summary["comparisons"])
        result = self.native.run("harness-experiments", ULTRACOOK_EXPERIMENT_DIR=self.work)
        self.assertIn(b'activation:', result)
        self.assertIn(b'active="packer:B"', result.split(b'rollback:')[0])
        self.assertIn(b'active="packer:A"', result.split(b'rollback:')[1].splitlines()[0])
        self.assertIn(b'"inconclusive"', result.split(b'missing-result:')[1])
        self.assertTrue((self.work / "runs").is_dir())

    def test_connector_claim_and_task_state(self):
        journal = self.work / "claims.jsonl"
        claim = dict(event="claim", key="sample", owner="lead", fingerprint=digest(b"one"))
        def dispatch(**changes):
            return self.native.json("connector-journal", journal, payload={**claim, **changes})
        with self.assertRaises(NativeError):
            self.native.json("connector-journal", journal, payload={"event": "claim"})
        self.assertFalse(journal.exists())
        self.assertEqual(dispatch()["kind"], "send")
        self.assertEqual(dispatch()["kind"], "original")
        self.assertEqual(dispatch(fingerprint=digest(b"two"))["kind"], "conflict")
        with self.assertRaises(NativeError):
            dispatch(event="finish", owner="other", result="done")
        with self.assertRaises(NativeError):
            dispatch(event="finish", owner="", result="done")
        with self.assertRaises(NativeError):
            dispatch(event="finish", fingerprint=digest(b"two"), result="done")
        self.assertEqual(dispatch(event="finish", result="done")["kind"], "stored")
        self.assertEqual(dispatch()["result"], "done")
        card = self.native.json("pult-core", self.work / "tasks", "read")
        self.assertEqual(card["status"], "draft")
        failure = self.native.json("pult-core", self.work / "tasks", "apply", payload={})
        self.assertEqual(failure["status"], 400)

    def test_registry_separates_offered_and_used(self):
        run = str(uuid4())
        work = self.work / run / "decision-1"
        work.mkdir(parents=True)
        request = work / "request.json"
        state = dict(executors=[dict(id="demo", eligible=True, reason=None)], job=dict(available_lead_skills=[]))
        request.write_bytes(canonical(dict(questions="example", state=json.dumps(state))))
        query = dict(schema="registry-task-query/1", run_id=run, revision="decision-1",
                     request_sha256=digest(request.read_bytes()))
        data = dict(query=query, request_path=str(request), receipts=[])
        row, = self.native.json("registry-task-project", payload=data)["rows"]
        self.assertEqual(row["id"], "demo")
        self.assertEqual(row["use"]["status"], "неизвестно")
        request.write_bytes(b"{}")
        with self.assertRaises(NativeError):
            self.native.json("registry-task-project", payload=data)

    def test_reels_rejects_an_unavailable_source(self):
        case = dict(schema_version="reels-case/1", case_id="demo", tool="counter",
                    task="Check counts", mechanism="Compare", verdict="review",
                    sources=[dict(id="source", ref="example", snapshot="first", fact="two")],
                    primary_source="source", limit="Local fixture", quick_step="Recount",
                    options=[dict(id="keep", text="Keep"), dict(id="drop", text="Drop")])
        decision = dict(schema_version="reels-decision/1", case_id="demo", selected="keep",
                        source_ids=["source"], model="fixture", reason="Observed count")
        data = dict(schema_version="reels-validation-request/1", expected_id="demo", case=case, decision=decision)
        self.assertEqual(self.native.json("reels-validator", payload=data)["status"], "valid")
        decision["source_ids"] = ["missing"]
        with self.assertRaises(NativeError):
            self.native.json("reels-validator", payload=data)

    def test_missing_tool_and_invalid_name_stop(self):
        with self.assertRaises(NativeError):
            Native(self.work).json("router-matrix")
        with self.assertRaises(ValueError):
            self.native.json("../router-matrix")


if __name__ == "__main__":
    unittest.main()
