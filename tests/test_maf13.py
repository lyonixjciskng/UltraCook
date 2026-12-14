"""Black-box checks of the portable API. No real accounts, actors or review credentials."""
import json
from pathlib import Path
import tempfile
import unittest
from uuid import uuid4

from maf11.storage import Ephemeral, digest
from maf12.board import fingerprint
from maf13 import Matrix, Board, compare, prepare, view


class PublicStages(unittest.TestCase):
    def setUp(self):
        self.engine = Matrix(Ephemeral(), "sample", "review", "research")

    def test_exact_budget_and_numbered_pages(self):
        sources = {f"notes{i}.md": "α\t\\\n" * 800 for i in range(3)}
        plan = prepare(sources, [f"check {i}" for i in range(13)])
        first = view(plan, "collect", 0)
        self.assertGreater(first["coverage"]["source_pages"], 1)
        got = {}
        for page in range(first["coverage"]["source_pages"]):
            batch = view(plan, "collect", page)
            body = dict(sources=batch["sources"], checks=batch["checks"], source_coverage=batch["local_index"])
            raw = json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode()
            self.assertLessEqual(len(raw), 16000)
            self.assertEqual(len(raw), batch["coverage"]["bytes"])
            for name, numbered in body["sources"].items():
                got.setdefault(name, []).extend(numbered.splitlines())
        self.assertEqual(len(got), 3)
        for lines in got.values():
            self.assertEqual(lines, [f"{i}: α\t\\" for i in range(1, 801)])

    def test_success_and_unmeasured_cost(self):
        jobs = []
        def worker(job):
            jobs.append(job)
            return dict(finding="blue", checks={f"c{i}": "observed" for i in range(1, 12)})
        result = self.engine.run(["collect", "verify_logic", "independent"], "Label", ["test"] * 11,
                                 worker=worker, sources={str(i): "blue" for i in range(9)}, skill="test_first")
        self.assertEqual(result["state"], "pending_review")
        self.assertEqual(len(result["coverage"]["sources"]), 9)
        self.assertEqual(len(result["coverage"]["checks"]), 11)
        self.assertEqual(result["usage"]["calls"], 2)
        self.assertIsNone(result["usage"]["tokens"])
        self.assertIn("criteria", jobs[0]["procedure"])
        self.assertIn("S9", jobs[0]["sources"])

    def test_oversize_held_and_protected_solo(self):
        def forbidden(*args):
            self.fail("protected work dispatched")
        result = self.engine.run(["collect"], "x", ["count"], protected=True, worker=forbidden, choose=forbidden)
        self.assertEqual(result["state"], "solo")
        def worker(job):
            self.assertFalse(job["sources"])
            return {"finding": "no sources"}
        r = self.engine.run(["collect", "independent"], "x", ["count"], worker=worker,
                            sources={"secret-title": "a" * 12001})
        self.assertEqual(r["state"], "needs_lead")
        self.assertEqual(r["coverage"]["missing_sources"], ["S1"])

    def test_independent_is_a_handoff_and_missing_checks_stop_the_run(self):
        with self.assertRaises(ValueError):
            self.engine.run(["draft"], "x", ["count"], worker=lambda job: {})
        r = self.engine.run(["verify_logic", "independent"], "x", ["count"], worker=lambda j: {"finding": "ok"})
        self.assertEqual(r["state"], "needs_lead")
        self.assertEqual(len(r["stages"]), 1)

    def test_cost_feedback_changes_choice_without_raw_data(self):
        for profile, tokens in [("higher", 250), ("lower", 100)]:
            for i in range(3):
                def worker(job):
                    return {"finding":"private finding", "observation":dict(
                        evidence="a"*64, thread="test-worker", usage_tokens=tokens, startup_ns=13)}
                r = self.engine.run(["draft", "independent"], "private task", ["check"], worker=worker,
                                    profiles=[profile])
                row, = r["records"]
                self.assertEqual(r["usage"]["tokens"], tokens)
                self.engine.book.record(f"{profile}-{i}", r, "b"*64, assessments=[
                    dict(key=row["key"], evidence="a"*64, outcome="accepted", witness="c"*64)])
        choices = []
        def choose(packet):
            choices.append(packet)
            return packet["default"]
        self.engine.run(["draft","independent"], "private task", ["check"],
                        worker=lambda job: {"finding":job["profile"]}, profiles=["higher","lower"], choose=choose)
        vote, = [v for v in choices if v["axis"] == "assignment"]
        self.assertEqual(vote["default"], "lower")
        self.assertEqual(vote["factors"]["lower"]["tokens"], "low")
        self.assertNotIn("private", json.dumps(choices))
        self.assertNotIn("test-worker", json.dumps(choices))

    def test_swarm_returns_only_once_per_call(self):
        def invoke(node, packet, schema):
            if node["role"] == "quality":
                body = dict(scores=[dict(role=r, score=92, issue="none", fix="")
                                    for r in packet["branches"]])
            else:
                body = dict(finding=node["role"], evidence=["sample"], limits="fixture")
            return dict(status="returned", text=json.dumps(body), usage_tokens=7, thread=node["key"],
                        evidence=digest(node["key"].encode()), startup_ns=1)
        def select(name, axis, features, options, default):
            if axis in ("formation","assignment"):
                self.assertEqual(set(features["cost_bands"]), set(options))
            return {"choice":default}
        report = self.engine.run(["compare","independent"], "ultracook Compare labels", ["members"],
                                 worker=self.fail, choose=lambda p: "swarm", invoke=invoke, select=select)
        self.assertEqual(report["state"], "pending_review")
        self.assertTrue(report["subteams"]["step_0"]["ultra"])
        self.assertEqual(report["usage"]["calls"],3)
        self.assertEqual(report["usage"]["tokens"],21)
        self.assertTrue(self.engine.book.record("demo",report,"c"*64))
        self.assertFalse(self.engine.book.record("demo",report,"c"*64))

    def test_guest_visibility_alone_does_not_prove_delivery(self):
        def model(i, prompt, profile):
            return dict(command="read" if i == 0 else "", finding="" if i == 0 else "one",
                        evidence=["fixture"], limits="synthetic", observation={"usage_tokens":7})
        report = self.engine.run(["collect","independent"], "Count", ["one"], worker=self.fail,
                                 choose=lambda p:"freehand", model=model, sources={"one":"text"},
                                 shell=lambda *_:dict(status=0, stdout="1", notes=""))
        self.assertEqual(report["state"],"needs_lead")
        self.assertEqual(report["coverage"]["guest_available"],["S1"])
        self.assertEqual(report["coverage"]["missing_sources"],["S1"])
        self.assertEqual(report["usage"]["calls"],2)

    def test_no_retry_after_failed_dispatch(self):
        calls=[]
        def fail(job):
            calls.append(job["stage"])
            raise TimeoutError("no response")
        r=self.engine.run(["collect","draft","independent"],"test",["count"],worker=fail)
        self.assertEqual(calls,["collect"])
        self.assertEqual(r["state"],"needs_lead")
        self.assertEqual(r["usage"]["returned"],0)

    def test_bad_choice_cannot_assign_work(self):
        with self.assertRaises(ValueError):
            self.engine.run(["draft","independent"],"x",["ok"],worker=lambda j:self.fail(),choose=lambda p:"bogus")

    def test_comparison_requires_matching_measured_trials(self):
        old = dict(cohort="one", trial="sample", quality="accepted", tokens=110, calls=1, repairs=0, timing_ms=1)
        self.assertTrue(compare([old],[dict(old,tokens=50)])["eligible"])
        self.assertFalse(compare([old],[dict(old,tokens=None)])["eligible"])
        self.assertFalse(compare([old],[dict(old,cohort="two",tokens=1)])["eligible"])


class Persistent(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.owner = dict(parent=uuid4().hex,session_id=str(uuid4()),turn_id=str(uuid4()),
                          workspace=str(self.root),revision=1,protected=False,writable=False)
        self.sent, self.records = [], {}
        self.rules = {"a":"Check count","b":"Verify membership"}

    def board(self):
        return Board(self.root,self.owner,self.sent.append,self.records.get,
                     authorize=lambda *_:True,requirements=self.rules)

    def accept(self):
        job=self.sent[-1]
        self.records[job["key"]] = dict(state="accepted",case=uuid4().hex,binding=fingerprint(job),
            result="fixture",sha256=digest(b"fixture"),witness="a"*64,covers=sorted(job["criteria"]))

    def test_coverage_survives_reopen(self):
        self.board().dispatch("one","Count","Check",covers=["a"])
        self.assertEqual(self.sent[0]["criteria"],{"a":self.rules["a"]})
        self.accept()
        self.assertEqual(self.board().status()["coverage"]["missing"],["b"])
        with self.assertRaisesRegex(ValueError,"uncovered"):
            self.board().finish()
        self.board().dispatch("two","Compare","Verify",covers=["b"],after=["one"])
        self.accept()
        self.assertEqual(self.board().finish(),"finished")
        self.records["two"]["result"]="changed"
        with self.assertRaises(ValueError):
            self.board().finish()

    def test_changed_rules_and_relabelled_result_fail(self):
        self.board().dispatch("one","Count","Check",covers=["a"])
        self.accept()
        self.board().status()
        self.rules["a"]="different"
        with self.assertRaises(ValueError):
            self.board()
        self.rules["a"]="Check count"
        self.records["one"]["covers"]=["a","b"]
        with self.assertRaises(ValueError):
            self.board().finish()

    def test_new_revision_requires_new_evidence(self):
        self.board().dispatch("one","Count","Check",covers=["a","b"])
        self.accept()
        self.assertEqual(self.board().finish(),"finished")
        self.owner["revision"] += 1
        self.assertEqual(self.board().status()["coverage"]["missing"],["a","b"])
        with self.assertRaises(ValueError):
            self.board().finish()

    def test_denial_sees_actual_requirements(self):
        seen=[]
        def authorize(task,check,*_):
            seen.append(check)
            return False
        board=Board(self.root,self.owner,self.sent.append,self.records.get,
                    authorize=authorize,requirements=self.rules)
        with self.assertRaises(ValueError):
            board.dispatch("one","Count","Check",covers=["b"])
        self.assertIn(self.rules["b"],seen[0])
        self.assertFalse(self.sent)

    def test_unknown_has_no_credit(self):
        b=self.board()
        with self.assertRaises(ValueError):
            b.dispatch("one","Count","Check",covers=["missing"])
        b.dispatch("one","Count","Check",covers=["a"])
        self.records["one"]=dict(state="unknown",binding=fingerprint(self.sent[-1]))
        self.assertEqual(b.status()["coverage"]["missing"],["a","b"])
        with self.assertRaises(ValueError):
            b.dispatch("next","Another task","Check",covers=["b"])
        self.assertEqual(len(self.sent),1)
