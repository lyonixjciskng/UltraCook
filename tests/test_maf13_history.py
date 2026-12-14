"""Offline tests of the cross-project routing boundary."""
import unittest
from maf11.storage import Ephemeral
from maf13 import experience

TERMINAL = "f" * 64
ASSIGN = dict(role="logic", stage="dispatch", issue="none")
MODE = dict(role="lead", stage="draft", issue="none")
TEAM = dict(role="lead", stage="plan", issue="none")
SHAPE = ["review", "code", []]


def single(mode="guided", profile="sol_high", **changes):
    row = dict(key="step_0_worker_0" if mode != "freehand" else "step_0_shell_0",
               role="logic", profile=profile, stage="draft", outcome="returned",
               thread="worker", evidence="a" * 64, started_ns=10, ended_ns=30,
               usage_tokens=90, startup_ns=4, retries=0)
    row.update(changes)
    return dict(records=[row], stages=[dict(key="step_0", stage="draft", mode=mode,
                                           state="returned", result={})])


def rating(row, outcome="accepted"):
    return dict(key=row["key"], evidence=row["evidence"], witness="e" * 64, outcome=outcome)


def team(width="pair"):
    roles = ["logic", "test", "structure", "visual"][:{"pair": 2, "trio": 3, "quad": 4}[width]]
    rows = [dict(key=role + "_0", role=role, round=0, profile="sol_high", thread=role,
                 evidence=str(i) * 64, outcome="returned", usage_tokens=50, coverage="content",
                 started_ns=10, ended_ns=40, startup_ns=4)
            for i, role in enumerate(roles)]
    judge = dict(key="quality_0", role="quality", round=0, profile="sol_medium",
                 evidence="d" * 64, thread="judge", outcome="returned",
                 usage_tokens=15, started_ns=50, ended_ns=90, startup_ns=4,
                 output=[dict(role=r, score=90, issue="none") for r in roles])
    sub = dict(formation=width, records=rows + [judge], state="ready", repairs=[],
               edges=[[r["key"], judge["key"], "finding"] for r in rows])
    return dict(records=[dict(r, key="step_0_" + r["key"], stage="draft")
                         for r in sub["records"]], subteams={"step_0": sub},
                stages=[dict(key="step_0", stage="draft", mode="swarm", state="returned")])


class ExperienceTests(unittest.TestCase):
    def setUp(self):
        self.store = Ephemeral()
        self.book = experience.Book(self.store, "workspace-A", SHAPE)

    def profile(self, name="sol_high", features=ASSIGN):
        return self.book.stats("assignment", features, [name])[name]

    def test_terminal_result_alone_cannot_grade_one_worker(self):
        report = single()
        report["assessments"] = [rating(report["records"][0])]
        self.book.record("case", report, TERMINAL, outcome="accepted")
        self.assertEqual(self.profile()["n"], 0)
        self.assertEqual(self.profile()["usage_tokens"], 90)
        self.assertEqual(self.profile()["elapsed_ns"], 24)
        self.assertEqual(self.profile()["startup_ns"], 4)
        self.assertEqual(self.profile()["work_ns"], 20)
        self.assertEqual(self.profile()["band"], "new")

    def test_late_individual_grades_survive_terminal_rejection_and_replay(self):
        for mode in ("guided", "structured", "freehand"):
            report = single(mode)
            self.book.record(mode, report, TERMINAL, outcome="rejected")
            grades = [rating(report["records"][0])]
            self.book.record(mode, report, TERMINAL, grades, outcome="rejected")
            self.assertEqual(self.book.record(mode, report, TERMINAL, grades, outcome="rejected"), 0)
        self.assertEqual(self.profile()["n"], 3)
        self.assertEqual(self.profile()["observations"], 3)
        self.assertEqual(self.profile()["band"], "proven")
        with self.assertRaises(ValueError):
            self.book.record(mode, report, TERMINAL, [rating(report["records"][0], "rejected")])

    def test_freehand_uses_one_grade_and_full_cost(self):
        report = single("freehand", "astra_high")
        step = report["records"][0]
        report["records"].append(dict(step, key="step_0_shell_1", evidence="c"*64,
                                      thread="other", usage_tokens=110, started_ns=40, ended_ns=60))
        self.book.record("one", report, TERMINAL, [rating(report["records"][-1])])
        stats = self.profile("astra_high")
        self.assertEqual((stats["observations"], stats["n"], stats["usage_tokens"]), (1, 1, 200))
        self.assertEqual((stats["elapsed_ns"], stats["retries"]), (54, 0))
        self.assertEqual(self.book.stats("stage_mode", MODE, ["freehand"])["freehand"]["n"], 1)

    def test_wrong_binding_and_self_grading_cannot_poison_profile(self):
        for bad in (dict(evidence="b"*64), dict(key="other"), dict(witness="a"*64),
                    dict(witness=""), dict(outcome="unrated")):
            report = single()
            grade = dict(rating(report["records"][0]), **bad)
            with self.assertRaises(ValueError):
                self.book.record("one", report, TERMINAL, [grade])
        self.assertEqual(self.profile()["n"], 0)

    def test_missing_or_invalid_cost_is_not_free(self):
        for i, value in enumerate((True, -3, 5.2, None, "20")):
            self.book.record(str(i), single(usage_tokens=value, started_ns=40, retries=None),
                             TERMINAL)
        stats = self.profile()
        for key in ("usage_tokens", "elapsed_ns", "work_ns", "retries"):
            self.assertIsNone(stats[key])
        self.book.record("zero", single(usage_tokens=0), TERMINAL)
        self.assertEqual(self.profile()["usage_tokens"], 0)
        self.assertEqual(self.profile()["measured"]["usage_tokens"], 1)

    def test_unverified_numbers_cannot_lower_measured_cost(self):
        self.book.record("normal", single(), TERMINAL)
        for i, bad in enumerate((dict(outcome="unconfirmed"), dict(evidence=""), dict(thread=None))):
            self.book.record(str(i), single(usage_tokens=1, ended_ns=11, **bad), TERMINAL)
        stats = self.profile()
        self.assertEqual((stats["observations"], stats["usage_tokens"], stats["elapsed_ns"]), (4, 90, 24))
        self.assertEqual(stats["measured"]["usage_tokens"], 1)

    def test_projects_domains_stages_and_roles_are_distinct(self):
        report = single()
        self.book.record("one", report, TERMINAL, [rating(report["records"][0])])
        self.assertEqual(self.profile()["n"], 1)
        for project, kind, domain in [("workspace-A", "review", "image"),
                                      ("workspace-A", "artifact", "code"),
                                      ("workspace-B", "review", "code")]:
            book = experience.Book(self.store, project, [kind, domain])
            self.assertEqual(book.stats("assignment", ASSIGN, ["sol_high"])["sol_high"]["n"], 0)
            book.record("one", report, TERMINAL)
        for change in (dict(role="test"), dict(stage="check")):
            self.assertEqual(self.profile(features=dict(ASSIGN, **change))["observations"], 0)
        self.assertEqual(self.book.stats("stage_mode", dict(MODE, stage="test"),
                                         ["guided"])["guided"]["observations"], 0)

    def test_incomplete_project_or_task_family_cannot_pool_unrelated_results(self):
        for project, shape in (("", SHAPE), (None, SHAPE), ("one", ["review"]), ("one", "review")):
            with self.assertRaises(ValueError):
                experience.Book(self.store, project, shape)

    def test_swarm_counts_flat_nodes_once_and_only_grades_target_of_finding(self):
        report = team()
        report["records"][-1]["output"][0].update(score=30, issue="missing")
        self.book.record("case", report, TERMINAL, outcome="accepted")
        self.assertLess(self.profile()["score"], .5)
        self.assertEqual(self.profile()["observations"], 1)
        self.assertGreater(self.profile(features=dict(ASSIGN, role="test"))["score"], .5)
        judge = self.profile("sol_medium", dict(ASSIGN, role="quality", stage="check"))
        self.assertEqual((judge["n"], judge["usage_tokens"]), (0, 15))
        stats = self.book.stats("formation", TEAM, ["pair"])["pair"]
        self.assertEqual((stats["usage_tokens"], stats["elapsed_ns"]), (115, 84))

    def test_swarm_held_unlinked_or_same_actor_not_scored(self):
        for change in ("held", "edge", "identity", "unconfirmed"):
            report = team()
            if change == "held":
                report["records"][-1]["held"] = ["logic"]
            if change == "edge":
                report["subteams"]["step_0"]["edges"].pop(0)
            if change == "identity":
                report["records"][-1]["thread"] = "logic"
            if change == "unconfirmed":
                report["records"][0]["outcome"] = "unconfirmed"
            self.book.record(change, report, TERMINAL, outcome="accepted")
        self.assertEqual(self.profile()["n"], 0)
        self.assertEqual(self.book.stats("formation", TEAM, ["pair"])["pair"]["n"], 0)

    def test_repair_does_not_rewrite_the_original_or_grade_an_unrelated_round(self):
        for tamper in (False, True):
            sub = team()["subteams"]["step_0"]
            original, other, judge = sub["records"]
            judge["output"][0].update(score=40, issue="mismatch")
            repair = dict(original, key="logic_1", round=1, profile="astra_high", thread="fixer",
                          started_ns=100, ended_ns=120, evidence="4"*64)
            reviewer = dict(judge, key="quality_1", round=1, thread="reviewer", evidence="5"*64,
                            started_ns=130, ended_ns=170, output=[dict(role="logic", issue="none", score=95),
                                                                 dict(role="test", issue="none", score=90)])
            sub["records"].extend([repair, reviewer])
            sub["repairs"].append(dict(owner="logic_0", action="replace"))
            sub["edges"].extend([["quality_0", "logic_1", "specific_fix"],
                                 ["logic_0" if tamper else "logic_1", "quality_1", "finding"],
                                 ["test_0", "quality_1", "finding"]])
            self.book.record(str(tamper), sub, TERMINAL, outcome="accepted")
        self.assertEqual(self.profile()["score"], .25)
        revised = self.profile("astra_high", dict(ASSIGN, stage="revise"))
        self.assertEqual((revised["observations"], revised["n"]), (2, 1))
        pair = self.book.stats("formation", TEAM, ["pair"])["pair"]
        self.assertEqual((pair["n"], pair["score"], pair["retries"]), (1, .5, 1))

    def test_only_final_result_may_receive_single_step_grade(self):
        report = single("freehand")
        first = report["records"][0]
        report["records"].append(dict(first, key="step_0_shell_1", evidence="c"*64, thread="other"))
        with self.assertRaises(ValueError):
            self.book.record("one", report, TERMINAL, [rating(first)])
        self.assertEqual(self.profile()["observations"], 0)

    def test_choice_prefers_quality_and_only_breaks_ties_with_comparable_cost(self):
        for profile, grade, tokens in (("sol_high", "accepted", 90),
                                       ("sol_medium", "rejected", 2),
                                       ("astra_high", "accepted", 50),
                                       ("sol_max", "accepted", None)):
            for i in range(3):
                report = single(profile=profile, usage_tokens=tokens)
                self.book.record(profile + str(i), report, TERMINAL, [rating(report["records"][0], grade)])
        def choose(*choices):
            return self.book.recommend("assignment", ASSIGN, list(choices), choices[0])
        self.assertEqual(choose("sol_medium", "sol_high")["default"], "sol_high")
        self.assertEqual(choose("sol_high", "astra_high")["default"], "astra_high")
        self.assertEqual(choose("sol_high", "sol_max")["default"], "sol_high")
        self.assertEqual(choose("sol_medium")["default"], "sol_medium")

    def test_stage_cost_is_one_observation_per_stage_and_retry_cost_breaks_ties(self):
        for i in range(3):
            for mode, retries in (("guided", 1), ("structured", 0)):
                report = single(mode, retries=retries)
                self.book.record(mode + str(i), report, TERMINAL, [rating(report["records"][0])])
        answer = self.book.recommend("stage_mode", MODE, ["guided", "structured"], "guided")
        self.assertEqual(answer["default"], "structured")
        self.assertEqual(answer["samples"], 6)

    def test_shorter_wall_time_breaks_tie_and_unreviewed_work_cannot_win(self):
        for i in range(3):
            for mode, end in (("guided", 60), ("structured", 30), ("freehand", 20)):
                report = single(mode, ended_ns=end)
                labels = [] if mode == "freehand" else [rating(report["records"][0])]
                self.book.record(mode + str(i), report, TERMINAL, labels)
        advice = self.book.recommend("stage_mode", MODE, ["guided", "structured", "freehand"], "guided")
        self.assertEqual(advice["default"], "structured")
        self.assertEqual(advice["ratings"]["freehand"], "new")
        self.assertEqual(advice["factors"]["freehand"]["time"], "low")

    def test_incomplete_freehand_group_cost_cannot_be_used_as_discount(self):
        report = single("freehand", usage_tokens=None)
        first = report["records"][0]
        report["records"].append(dict(first, key="step_0_shell_1", evidence="c"*64, thread="other",
                                      usage_tokens=1))
        self.book.record("uncertain", report, TERMINAL)
        self.assertIsNone(self.profile()["usage_tokens"])
        self.assertEqual(self.profile()["calls"], 2)

    def test_width_moves_with_better_results_then_lower_cost(self):
        for i in range(3):
            for width in ("pair", "trio", "quad"):
                report = team(width)
                if width == "pair":
                    report["records"][-1]["output"][0].update(score=30, issue="missing")
                self.book.record(width + str(i), report, TERMINAL)
        decision = self.book.recommend("formation", TEAM, ["pair", "trio", "quad"], "pair")
        self.assertEqual(decision["default"], "trio")
        self.assertEqual(decision["factors"]["pair"]["tokens"], "low")
        self.assertEqual(decision["factors"]["quad"]["tokens"], "high")
        self.assertEqual(decision["ratings"]["pair"], "weak")

    def test_factors_only_contain_closed_bands_and_never_grant_access(self):
        choices = ["sol_high", "sol_medium"]
        blank = self.book.recommend("assignment", ASSIGN, choices, "sol_high")
        factors = blank["factors"]
        self.assertEqual(factors["sol_medium"], dict(time="unknown", tokens="unknown", retries="unknown"))
        self.assertTrue(experience.validate_factors(factors, choices))
        for altered in ({"time": "45"}, {"tokens": 1}, {"path": "local"}, {"retries": "ok"}):
            with self.assertRaises(ValueError):
                experience.validate_factors(dict(factors, sol_high=dict(factors["sol_high"], **altered)), choices)
        with self.assertRaises(ValueError):
            experience.validate_factors(factors, ["sol_medium"])
        with self.assertRaises(ValueError):
            self.book.recommend("assignment", ASSIGN, choices, "other")
        with self.assertRaises(ValueError):
            self.book.recommend("assignment", ASSIGN, ["go_worker", "sol_high"], "go_worker")


if __name__ == "__main__":
    unittest.main()
