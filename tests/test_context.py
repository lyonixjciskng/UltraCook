import io
import unittest
from contextlib import redirect_stdout

from maf11 import context as ctx
from maf11.memory import History
from maf11.storage import Ephemeral, canonical


class ContextTest(unittest.TestCase):
    def test_equal_answers_and_smaller_inputs(self):
        full, scoped, learned, thin = ctx.experiment()
        for row in (full, scoped, learned):
            self.assertEqual(row["result"]["added"], ["AIO-507", "AIO-508", "AIO-606", "AIO-607"])
            self.assertEqual(row["result"], full["result"])
            self.assertEqual(row["result"]["count"], 62)
        # Compare actual canonical request bytes, not a token estimate.
        sizes = [sum(len(canonical(p)) for p in row["packets"]) for row in (full, scoped, learned)]
        self.assertGreater(sizes[0], sizes[1])
        self.assertGreater(sizes[1], sizes[2])
        self.assertNotIn("result", thin)
        self.assertEqual(len(thin["packets"]), 1)

    def test_skills_expire_and_the_goal_survives(self):
        row, = ctx.experiment("learned")
        first, second = row["packets"]
        self.assertEqual(set(first["skills"]), {"aiops-verification"})
        self.assertEqual(set(second["skills"]), {"aiops-handover"})
        self.assertNotIn("catalogs", second)
        self.assertNotIn("aiops-verification", str(second))
        for key in ("goal", "rules"):
            self.assertEqual(first[key], second[key])
        self.assertIn("Keep independent review pending.", second["rules"])
        self.assertEqual(set(first["catalogs"]["en"][0]), {"id", "version"})
        self.assertEqual(set(second["evidence"]), {"added", "count", "source"})

    def test_calibration_changes_selection_only_for_the_same_project(self):
        data = ctx.catalogs()
        store = Ephemeral()
        local = History(store, "here", "review", "catalogs")
        other = History(store, "elsewhere", "review", "catalogs")
        self.assertEqual(ctx.choose(local, data), "full")
        ctx.observe(local, data)
        ctx.observe(local, data)
        self.assertEqual(ctx.choose(local, data), "fields")
        self.assertEqual(ctx.choose(other, data), "full")
        self.assertEqual(local.compare("context", ctx.FEATURES, ["fields"])["fields"]["n"], 1)

    def test_invalid_inputs_cannot_reach_handover(self):
        for row in ctx.experiment(mismatch=True):
            self.assertNotIn("result", row)
            self.assertEqual(len(row["packets"]), 1)
        for args in (["--mode", "counts"], ["--mismatch"], ["--mode", "learned", "--mismatch"]):
            with redirect_stdout(io.StringIO()):
                self.assertEqual(ctx.main(args), 2)

    def test_reject_stale_source_or_extra_context_in_evidence(self):
        data = ctx.catalogs()
        record = ctx.experiment("learned")[0]["result"]
        with self.assertRaisesRegex(ValueError, "unexpected"):
            ctx.packet("handover", "learned", "fields", data, dict(record, prompt="old skill"))
        data["en"][0]["title"] = "Changed source"
        with self.assertRaisesRegex(ValueError, "stale"):
            ctx.packet("handover", "learned", "fields", data, record)
        with self.assertRaisesRegex(ValueError, "unavailable"):
            ctx.skill("../other")
