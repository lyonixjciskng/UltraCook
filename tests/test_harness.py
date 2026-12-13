import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from maf11 import graph, rc_bridge
from maf11.__main__ import inventory
from maf11.storage import SQLiteMemory


class Harness(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def test_selective_recount_binds_output_and_waits_for_review(self):
        result = inventory("repair", self.root)
        self.assertEqual([r["key"] for r in result["records"]],
                         ["sources_0", "logic_0", "quality_0", "sources_1", "quality_1"])
        first = result["records"][0]
        self.assertEqual((first["model"], first["effort"]), ("gpt-6.3-astra", "high"))
        self.assertEqual(first["output"]["finding"], "58")
        artifact = (self.root / "output/inventory.csv").read_bytes()
        self.assertEqual(artifact, b"language,rules\nen,62\nru,62\n")
        records = self.root / "records"
        closeout = json.loads((records / "closeout.json").read_bytes())
        self.assertEqual(closeout["artifacts"][0]["sha256"], hashlib.sha256(artifact).hexdigest())
        self.assertFalse((records / "review.json").exists())
        with self.assertRaisesRegex(ValueError, "review.json"):
            rc_bridge.verify(records, self.root / "output", closeout["contract_sha256"], "0" * 64)

    def test_clean_run_uses_two_specialists_and_one_check(self):
        result = inventory("clean", self.root)
        self.assertEqual(result["state"], "ready")
        self.assertEqual(len(result["records"]), 3)
        self.assertFalse(result["repairs"])

    def test_uncertain_effect_stops_before_closeout(self):
        result = inventory("timeout", self.root)
        self.assertEqual(result["state"], "needs_lead")
        self.assertEqual([r["key"] for r in result["records"]], ["sources_0", "logic_0"])
        self.assertFalse((self.root / "records/closeout.json").exists())
        self.assertFalse(list((self.root / "output").iterdir()))

    def test_unavailable_profile_never_launches(self):
        def choose(*args):
            return {"choice": "unregistered"}
        with self.assertRaisesRegex(ValueError, "unavailable_choice"):
            graph.execute(dict(text="Review", parallel=True, kind="review", domain="code", flags=[]),
                          choose, lambda *args: self.fail("unexpected invocation"))

    def test_immutable_sqlite_event_survives_reopen(self):
        path = self.root / "history.sqlite"
        row = dict(choice="astra_high", outcome="reworked")
        self.assertTrue(SQLiteMemory(path).append("run", "project", row))
        self.assertFalse(SQLiteMemory(path).append("run", "project", row))
        with self.assertRaisesRegex(ValueError, "outcome_changed"):
            SQLiteMemory(path).append("run", "project", dict(row, outcome="accepted"))
        self.assertEqual(SQLiteMemory(path).events("project"), [row])
        self.assertFalse(SQLiteMemory(path).events("other"))

    def test_structure_only_observation_cannot_approve_content(self):
        def limited(node, packet, schema):
            if node["role"] != "quality":
                body = dict(finding="local observation", evidence=["line 1"], limits="")
                return dict(status="returned", text=json.dumps(body))
            scores = [dict(role=role, score=100, issue="none", fix="")
                      for role in packet["branches"]]
            return dict(status="returned", text=json.dumps(dict(scores=scores)), held=["sources"])

        task = dict(text="Review citations", kind="review", domain="research",
                    flags=[], parallel=True, sources={}, checks=["line references"])
        report = graph.execute(task, lambda *args: {"choice": args[-1]}, limited)
        self.assertEqual(report["state"], "needs_lead")
        self.assertEqual(report["diagnosis"]["cause"], "restricted_evidence")
        source = next(n for n in report["records"] if n["role"] == "sources")
        self.assertEqual(source["coverage"], "structure_only")
        self.assertNotIn("score", source)
