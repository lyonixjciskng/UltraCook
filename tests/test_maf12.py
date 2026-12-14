"""Cross-platform acceptance cases for the public MAF 12 host boundary."""
from importlib.util import find_spec
from pathlib import Path
import tempfile
import unittest
from uuid import uuid4

from maf11.storage import Ephemeral, SQLiteMemory


class Stages(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(find_spec("maf12"), "No public stage engine")
        from maf12 import Matrix
        self.matrix = Matrix

    def test_scoped_history_and_dynamic_handover(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp).resolve() / "mode.db"
            host = self.matrix(SQLiteMemory(db), "one", "review", "code")
            for _ in range(3):
                host.book.record(uuid4().hex, "collect", "guided", "rejected", "a" * 64)
                case = uuid4().hex
                for _ in range(2):
                    host.book.record(case, "collect", "structured", "accepted", "b" * 64)
            other = self.matrix(SQLiteMemory(db), "two", "review", "code")
            self.assertEqual(other.book.stats("collect", ["structured"])["structured"]["n"], 0)
            self.assertEqual(host.book.stats("collect", ["structured"])["structured"]["n"], 3)
            observations = []
            def worker(job):
                observations.append((job["stage"], job["mode"], job["previous"]))
                return dict(finding="checked", checks={"c1": "inspected"})
            result = host.run(["collect", "answer"], "check", ["read"], worker=worker)
            self.assertEqual(observations[0][:2], ("collect", "structured"))
            self.assertEqual(observations[1][1], "guided")
            self.assertEqual(observations[1][2]["finding"], "checked")
            self.assertEqual(result["state"], "pending_review")

    def test_private_input_and_illegal_route_make_no_calls(self):
        host = self.matrix(Ephemeral(), "one", "review", "code")
        result = host.run(["collect"], "private", ["read"], worker=self.fail,
                          choose=self.fail, protected=True)
        self.assertEqual(result["state"], "solo")
        with self.assertRaisesRegex(ValueError, "mode_not_admitted"):
            host.run(["collect"], "check", ["read"], worker=self.fail, choose=lambda _: "freehand")

    def test_incomplete_check_blocks_later_stage(self):
        host = self.matrix(Ephemeral(), "one", "review", "code")
        seen = []
        def worker(job):
            seen.append(job["stage"])
            return dict(finding="ok", checks={"c1": "one"})
        result = host.run(["collect", "answer"], "verify", ["one", "two"],
                          worker=worker, choose=lambda _: "structured")
        self.assertEqual(seen, ["collect"])
        self.assertEqual(result["state"], "needs_lead")

    def test_freehand_preserves_command_observation_on_lost_response(self):
        host = self.matrix(Ephemeral(), "one", "review", "code")
        events = []
        def model(i, prompt):
            if i:
                self.assertIn("retained", prompt)
                raise TimeoutError("response lost")
            return {"command": "wc -l source0"}
        def shell(command, files):
            events.append(command)
            return dict(status=0, stdout="3", notes="retained")
        result = host.run(["collect", "answer"], "review", ["read"], worker=self.fail,
                          choose=lambda _: "freehand", model=model, shell=shell, sources={"a":"1\n2\n3\n"})
        self.assertEqual(result["state"], "needs_lead")
        self.assertEqual(events, ["wc -l source0"])
        self.assertEqual(result["shell"][0]["trace"][0]["output_bytes"], 1)

    def test_selector_receives_only_stage_and_bands(self):
        host = self.matrix(Ephemeral(), "sensitive-project", "review", "code")
        def select(packet):
            self.assertEqual(set(packet), {"stage","options","ratings","prior"})
            self.assertNotIn("sensitive", str(packet))
            return "guided"
        result = host.run(["collect", "independent"], "sensitive goal", ["read"],
                          worker=lambda _: dict(finding="checked"), choose=select)
        self.assertEqual(result["stages"][-1]["result"]["handoff"], True)
        self.assertEqual(result["state"], "pending_review")

    def test_guest_requires_a_trusted_pin_before_it_can_run(self):
        from maf12.guest import shell
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                shell(Path(tmp), "true", {"notes": ""}, manifest_sha256="0"*64)

    def test_persistent_reopen_does_not_repeat_an_unknown_operation(self):
        from maf12.board import Board
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp).resolve()
            owner = dict(parent=uuid4().hex, session_id=str(uuid4()), turn_id=str(uuid4()),
                         workspace=tmp, revision=1, protected=False, writable=False)
            sent=[]
            def run(row):
                sent.append(row["key"])
                raise TimeoutError("lost reply")
            def reopen():
                return Board(path, owner, run, lambda _: None, authorize=lambda task, check, outputs, profile: True)
            with self.assertRaises(TimeoutError):
                reopen().dispatch("audit", "inspect report", "read source")
            self.assertEqual(reopen().dispatch("audit", "inspect report", "read source")["state"], "unknown")
            with self.assertRaises(ValueError):
                reopen().dispatch("second", "try again", "inspect")
            with self.assertRaises(ValueError):
                reopen().finish()
            self.assertEqual(sent, ["audit"])

    def test_board_checks_policy_before_launch(self):
        from maf12.board import Board
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            owner = dict(parent=uuid4().hex, session_id=str(uuid4()), turn_id=str(uuid4()),
                         workspace=str(root), revision=1, protected=False, writable=True)
            board=Board(root,owner,self.fail,lambda _:None,authorize=lambda *_:False)
            with self.assertRaises(ValueError):
                board.dispatch("check","read","file")
            board = Board(root,owner,self.fail,lambda _:None,authorize=lambda *_:True)
            with self.assertRaisesRegex(ValueError, "invalid_output"):
                board.dispatch("write","save","inspect",outputs=["../escape"])
            self.assertEqual(board.status()["steps"],[])

    def test_verification_requires_per_criterion_observations(self):
        host = self.matrix(Ephemeral(), "one", "review", "code")
        result = host.run(["verify_logic","independent"], "check", ["one", "two"],
                          worker=lambda _: dict(finding="looks fine"), choose=lambda _: "guided")
        self.assertEqual(result["state"], "needs_lead")
        self.assertEqual(len(result["stages"]), 1)

    def test_only_bound_outcome_can_reconcile_a_timeout(self):
        from maf12.board import Board, fingerprint
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            owner = dict(parent=uuid4().hex, session_id=str(uuid4()), turn_id=str(uuid4()),
                         workspace=str(root), revision=1, protected=False, writable=False)
            sent, events = [], {}
            def submit(job):
                sent.append(job)
                if job["key"] == "first":
                    raise TimeoutError("response unknown")
            def reopen():
                return Board(root, owner, submit, events.get, authorize=lambda *_: True)
            with self.assertRaises(TimeoutError):
                reopen().dispatch("first", "Read the table", "Match totals")
            events["first"] = dict(state="failed", case=uuid4().hex, binding="0"*64)
            self.assertEqual(reopen().status("first")["state"], "unknown")
            events["first"]["binding"] = fingerprint(sent[0])
            self.assertEqual(reopen().status("first")["state"], "failed")
            reopen().dispatch("correction", "Recheck the header", "Verify totals", corrects="first")
            self.assertEqual(len(sent), 2)

    def test_persistent_result_rechecked_before_dependency_and_finish(self):
        from maf12.board import Board, fingerprint
        from maf11.storage import digest
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            owner = dict(parent=uuid4().hex, session_id=str(uuid4()), turn_id=str(uuid4()),
                         workspace=str(root), revision=1, protected=False, writable=False)
            sent, events = [], {}
            def submit(job):
                sent.append(job)
                events[job["key"]] = dict(state="accepted", case=uuid4().hex, binding=fingerprint(job),
                    result="source", sha256=digest(b"source"), witness="a"*64)
            def reopen():
                return Board(root, owner, submit, events.get, authorize=lambda *_: True)
            first = reopen().dispatch("research", "Read", "Check file")
            self.assertEqual(first["state"], "reserved")
            self.assertEqual(reopen().status("research")["result"], "source")
            reopen().dispatch("test", "Check", "Compare first result", after=["research"])
            self.assertEqual(sent[1]["inputs"][0]["result"], "source")
            self.assertEqual(reopen().finish(),"finished")
            events["research"]["result"] = "changed"
            with self.assertRaisesRegex(ValueError, "unverified_result"):
                reopen().finish()

    def test_swarm_receives_and_reviews_two_independent_roles(self):
        host = self.matrix(Ephemeral(), "one", "review", "research")
        import json
        def invoke(node, packet, schema):
            if node["role"] == "quality":
                result = dict(scores=[dict(role=r, score=100, issue="none", fix="")
                                      for r in packet["branches"]])
            else:
                result = dict(finding=node["role"], evidence=["sample"], limits="fixture")
            return dict(status="returned", text=json.dumps(result))
        result = host.run(["compare"], "check", ["read"], worker=self.fail,
                          choose=lambda _: "swarm", invoke=invoke, select=lambda *args: {"choice":args[-1]})
        self.assertEqual(result["state"],"pending_review")
        self.assertEqual(len(result["stages"][0]["result"]["team"]["branches"]),2)

    def test_shell_timeout_never_reaches_a_second_stage(self):
        import subprocess
        host = self.matrix(Ephemeral(), "one", "review", "code")
        def stop(*args):
            raise subprocess.TimeoutExpired("guest", 5)
        outcome = host.run(["collect", "answer"], "check", ["read"], worker=self.fail,
                           choose=lambda _: "freehand", model=lambda *_: {"command":"true"}, shell=stop)
        self.assertEqual(outcome["state"],"needs_lead")
        self.assertEqual(outcome["stages"][0]["state"],"unconfirmed")
        self.assertEqual(len(outcome["stages"]),1)
