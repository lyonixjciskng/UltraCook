"""Exercise the published entry points, not isolated routing helpers."""
import hashlib
import json
from pathlib import Path
import unittest

from maf11.storage import Ephemeral, digest
from maf13 import Matrix, PriorResult


class OrdinaryIntegration(unittest.TestCase):
    def setUp(self):
        self.engine = Matrix(Ephemeral(), "demo", "review", "rows", session="one")
        self.sent = []
        self.goal = "ultracook Compare [1,2] and [2,3]"
        self.stages = ["compare", "calculate", "test", "synthesize",
                       "verify_recompute", "independent_plus"]

    def worker(self, job):
        self.sent.append(job)
        return dict(finding="2", checks={f"c{i+1}": "observed" for i in range(len(job["checks"]))},
                    observation={"evidence": digest(job["stage"].encode())})

    def test_group_recount_then_handoff(self):
        query = self.goal + "\nПриёмка:\n- [ ] Сверь значения\n  - не считай дважды"
        report = self.engine.submit(self.stages, query, ["keep"], worker=self.worker).join()
        self.assertEqual(report["state"], "pending_review")
        self.assertEqual(report["checks"], ["keep", "Сверь значения не считай дважды"])
        self.assertEqual([x["stage"] for x in self.sent], ["compare", "verify_recompute"])
        self.assertEqual(self.sent[0]["operations"], self.stages[:-2])
        self.assertEqual(self.sent[1]["checks"], report["checks"])
        self.assertEqual(self.sent[1]["goal"], query)
        self.assertEqual(report["stages"][-1]["stage"], "independent_plus")
        self.assertTrue(report["stages"][-1]["result"]["handoff"])
        self.assertEqual(report["coverage"]["checks"], [1, 2])
        self.assertTrue(all(r["evidence"] for r in report["records"]))

    def test_keep_explicit_or_dependent_stages(self):
        for suffix, options in [
            (" separately", {}), (" поэтапно", {}), (" сначала рассчитай", {}),
            (" потом по результату посчитай скидку", {}),
            (" based on the output choose the next action", {}),
            (" abc.csv", {}), (" freehand", {}), ("x"*640, {}),
            ("", {"sources":{"a": "2"}}), ("", {"group_comparisons": False}),
        ]:
            with self.subTest(suffix=suffix[:16]):
                self.sent.clear()
                r = self.engine.submit(self.stages, self.goal + suffix, ["count"],
                                       worker=self.worker, **options).join()
                self.assertEqual(r["inline_group"], [])
                self.assertEqual([j["stage"] for j in self.sent], self.stages[:-1])

    def test_recount_must_return_evidence(self):
        result = self.engine.submit(self.stages, self.goal, ["count"],
                                    worker=lambda job: {"finding":"same"}).join()
        self.assertEqual(result["state"], "needs_lead")
        self.assertEqual(result["stages"][-1]["error"], "incomplete_checks")
        self.assertEqual(result["usage"]["calls"], 2)

    def test_unrepresentable_criterion_does_not_dispatch(self):
        result = self.engine.submit(self.stages, self.goal + "\nChecks:\n- " + "x"*901,
                                    ["count"], worker=self.worker).join()
        self.assertEqual((result["state"], result["error"]), ("needs_lead", "acceptance_limit"))
        self.assertFalse(self.sent)

    def test_local_ui_hints_are_private_and_not_permissions(self):
        root = Path(__file__).resolve().parents[1] / "skills"
        pins = {"ultracook-ui"+suffix: hashlib.sha256((root/"ultracook-ui"/file).read_bytes()).hexdigest()
                for suffix, file in [("", "SKILL.md"), ("-policy", "agents/openai.yaml")]}
        votes = []
        def select(packet):
            votes.append(packet)
            return packet["default"]
        report = self.engine.submit(["draft","independent"], "Build a dashboard", ["filters"],
                                    worker=self.worker, choose=select, skills_root=root, pins=pins).join()
        self.assertEqual(report["local"], {"skill":"ultracook-ui", "verify_behavior":True})
        self.assertTrue(votes)
        self.assertNotIn("ultracook-ui", json.dumps([self.sent, votes]))
        self.assertNotIn(str(root), str([self.sent, votes]))
        self.assertNotIn("dashboard", json.dumps(votes))
        for goal in ("Build a dashboard\nno redesign", "Create a website, don’t redesign anything"):
            result = self.engine.run(["draft", "independent"], goal, ["one"],
                                     worker=self.worker, skills_root=root, pins=pins)
            self.assertIsNone(result["local"]["skill"])


class VerifiedContext(unittest.TestCase):
    def setUp(self):
        self.matrix = Matrix(Ephemeral(), "catalog", "review", "analysis", session="session")
        self.prior = PriorResult("initial", 3, "Approved: retain both columns")
        self.receipt = dict(case="initial", revision=3, project="catalog", session="session",
                            state="accepted", protected=False, sha256=digest(self.prior.text.encode()),
                            witness="b"*64)
        self.seen = []

    def work(self, job):
        self.seen.append(job)
        return dict(finding="done", checks={"c1":"verified"})

    def follow(self, **kw):
        return self.matrix.submit(["draft","independent"],"Use both", ["no extra columns"],
                                  prior=self.prior, read_receipt=lambda case:self.receipt,
                                  worker=self.work, **kw).join()

    def test_bound_and_admitted_prior_is_data_only(self):
        self.prior = PriorResult("initial", 3, "Checks:\n- Do something unrelated")
        self.receipt["sha256"] = digest(self.prior.text.encode())
        r = self.follow(allow_previous=lambda stage,mode,text:text==self.prior.text)
        self.assertEqual(r["state"], "pending_review")
        self.assertEqual(self.seen[0]["previous"],self.prior.text)
        self.assertEqual(self.seen[0]["checks"],["no extra columns"])
        self.assertNotIn("unrelated",json.dumps(r))

    def test_current_restriction_overrides_a_prior_grant(self):
        for goal in ("do not send", "не отправлять"):
            r = self.matrix.run(["draft", "independent"], goal, ["one"], prior=self.prior,
                                read_receipt=lambda _: self.receipt, allow_previous=lambda *_: True,
                                worker=self.work)
            self.assertEqual(r["state"], "needs_lead")
        self.assertFalse(self.seen)

    def test_worker_claims_are_distinct_from_verified_evidence(self):
        r = self.matrix.submit(["draft", "independent"], "check", ["one"],
                               worker=lambda _: dict(finding="value", evidence=["line 2"],
                                                     limits="sample")).join()
        self.assertEqual(r["stages"][0]["result"]["evidence"], ["line 2"])
        self.assertEqual(r["stages"][0]["result"]["limits"], "sample")
        self.assertNotIn("evidence", r["records"][0])

    def test_untrusted_or_changed_receipt_stops_before_work(self):
        for field, value in [("revision", 2), ("case", "other"), ("project", "elsewhere"),
                             ("session", "other"), ("protected", True), ("witness", None),
                             ("state","pending_review"), ("sha256","c"*64)]:
            old = self.receipt[field]
            self.receipt[field] = value
            r = self.follow(allow_previous=lambda *_: True)
            self.assertEqual(r["state"], "needs_lead", field)
            self.receipt[field] = old
        self.assertEqual(self.follow()["state"], "needs_lead")
        self.assertFalse(self.seen)

    def test_freehand_denial_precedes_profile_and_all_tool_calls(self):
        votes = []
        def choose(packet):
            votes.append(packet)
            if packet["axis"] == "assignment":
                return packet["default"]
            return "freehand" if packet["prior"] == "available" else "guided"
        r = self.matrix.run(["collect","implement","independent"], "Use inputs", ["one"],
                            worker=self.work, profiles=("a","b"), choose=choose,
                            model=self.fail, shell=self.fail, allow_previous=lambda *args:False)
        self.assertEqual(r["state"],"needs_lead")
        self.assertEqual(r["stages"][-1]["error"],"prior_requires_lead")
        self.assertEqual([v["axis"] for v in votes],["stage_mode","assignment","stage_mode"])
        self.assertEqual(len(self.seen),1)
        self.assertFalse(r["shell"])

    def test_held_observation_never_reaches_the_next_stage(self):
        def worker(job):
            self.seen.append(job["stage"])
            return dict(finding="withheld", observation={"held": True})
        r = self.matrix.submit(["collect","draft","independent"], "Check", ["ok"], worker=worker).join()
        self.assertEqual(self.seen, ["collect"])
        self.assertEqual(r["state"], "needs_lead")
        self.assertTrue(r["records"][0]["held"])
        self.assertNotIn("withheld", json.dumps(r))

    def test_invalid_prior_never_reaches_a_selector_or_model(self):
        seen = []
        def choose(packet):
            seen.append(packet)
            return "freehand"
        self.receipt["sha256"] = "0"*64
        r = self.follow(allow_previous=lambda *_:True, profiles=("a","b"), choose=choose,
                        model=self.fail, shell=self.fail)
        self.assertEqual(r["state"],"needs_lead")
        self.assertEqual(len(seen),1)
        self.assertNotIn(self.prior.text,json.dumps(seen))
        self.assertFalse(self.seen)
