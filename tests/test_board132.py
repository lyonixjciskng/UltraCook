import errno
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from maf12.board import fingerprint, key_of
from maf13 import Board, safe_io
from maf13.recovery import interrupted


class PersistentRecovery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.owner = dict(parent=uuid4().hex, session_id=str(uuid4()), turn_id=str(uuid4()),
                          workspace=str(self.root), revision=1, protected=False, writable=True)
        self.events = {}
        self.launched = []
        self.allow = True
        self.board = self.open()

    def open(self):
        return Board(self.root, self.owner, self.launched.append, self.events.get,
                     authorize=lambda *_: self.allow, requirements={"a": "Count", "b": "Read IDs"})

    def start(self, **kw):
        self.board.dispatch("count", "Read the catalog", "Compare counts", covers=["a"], **kw)
        return self.launched[0]

    def stop(self, spec, effects=0, stopped=True, read_only=True):
        self.events[spec["key"]] = interrupted(
            spec, "a" * 32, stopped=stopped, read_only=read_only,
            external_effects=effects, evidence_sha256="b" * 64)

    def accept(self, spec):
        self.events[spec["key"]] = dict(state="accepted", case="a" * 32,
            binding=fingerprint(spec), result="verified", sha256=key_of("verified"),
            covers=sorted(spec["criteria"]), witness="c" * 64)

    def test_one_reauthorized_recovery_survives_reopen(self):
        original = self.start()
        self.stop(original)
        self.allow = False
        with self.assertRaisesRegex(ValueError, "assignment_not_authorized"):
            self.open().recover("count")
        self.assertEqual(len(self.launched), 1)
        self.allow = True
        retry = self.open().recover("count")
        self.assertEqual(retry["recovery_of"], "count")
        self.assertEqual(retry["key"], self.open().recover("count")["key"])
        self.assertEqual(len(self.launched), 2)
        for field in ("criteria", "task", "check", "profile", "inputs"):
            self.assertEqual(original[field], self.launched[1][field])
        self.assertNotIn("assignments", self.board.status())
        self.accept(self.launched[1])
        self.board.dispatch("ids", "Read IDs", "Check membership", covers=["b"],
                            after=[retry["key"]])
        self.accept(self.launched[-1])
        self.assertEqual(self.open().finish(), "finished")

    def test_second_interruption_cannot_create_a_retry_chain(self):
        self.stop(self.start())
        key = self.board.recover("count")["key"]
        self.stop(self.launched[-1])
        with self.assertRaises(ValueError):
            self.board.recover(key)
        with self.assertRaises(ValueError):
            self.board.dispatch("again", "Try once more", "Check", covers=["a"], corrects=key)
        self.assertEqual(len(self.launched), 2)

    def test_unknown_does_not_authorize_recovery(self):
        job = self.start()
        for effects in (None, False, 1, "0"):
            self.stop(job, effects)
            self.assertEqual(self.board.status("count")["state"], "unknown")
            with self.assertRaises(ValueError):
                self.board.recover("count")
        self.stop(job, read_only=False)
        with self.assertRaises(ValueError):
            self.board.recover("count")
        self.events["count"].update(state="failed")
        self.assertEqual(self.board.status("count")["state"], "unknown")
        self.assertEqual(len(self.launched), 1)

    def test_output_work_cannot_recover(self):
        self.stop(self.start(outputs=["review.md"]))
        with self.assertRaises(ValueError):
            self.board.recover("count")

    def test_only_disjoint_read_after_confirmed_stop_then_late_answer(self):
        first = self.start()
        self.stop(first, stopped=False)
        def branch(**kwargs):
            return self.board.dispatch("ids", "Read IDs", "Compare", **kwargs)
        with self.assertRaises(ValueError):
            branch(covers=["b"], independent=True)
        self.stop(first, None)
        for opts in (dict(covers=["b"]), dict(covers=["a"], independent=True),
                     dict(covers=["b"], independent=True, outputs=["file"]),
                     dict(covers=["b"], independent=True, after=["count"])):
            with self.assertRaises(ValueError):
                branch(**opts)
        branch(covers=["b"], independent=True)
        self.assertTrue(self.launched[-1]["independent"])
        self.accept(self.launched[-1])
        with self.assertRaisesRegex(ValueError, "unfinished"):
            self.board.finish()
        self.accept(first)
        self.assertNotIn("quiescent", self.board.status("count"))
        self.assertEqual(self.board.finish(), "finished")

    def test_recovery_rechecks_receipt_and_private_assignment(self):
        self.stop(self.start())
        self.board.status()
        self.events["count"]["recovery_sha256"] = "d" * 64
        with self.assertRaisesRegex(ValueError, "changed_stop_proof"):
            self.board.recover("count")
        self.events["count"]["recovery_sha256"] = "b" * 64
        self.events["count"]["external_effects"] = 1
        with self.assertRaisesRegex(ValueError, "unmeasured_effects"):
            self.board.recover("count")
        del self.events["count"]["external_effects"]
        state = safe_io.read(self.board.file)
        state["assignments"]["count"]["task"] = "Different task"
        safe_io.atomic(self.board.file, state)
        with self.assertRaisesRegex(ValueError, "changed_recovery_scope"):
            self.board.recover("count")
        self.assertEqual(len(self.launched), 1)

    def test_independent_recovery_rechecks_old_stop_and_preserves_boundary(self):
        first = self.start()
        self.stop(first, None)
        self.board.dispatch("ids", "Read IDs", "Compare", covers=["b"], independent=True)
        self.stop(self.launched[-1])
        self.stop(first, stopped=False)
        with self.assertRaises(ValueError):
            self.board.recover("ids")
        self.assertEqual(len(self.launched), 2)
        self.stop(first, None)
        retry = self.board.recover("ids")
        self.assertTrue(retry["independent"])
        self.assertTrue(self.launched[-1]["independent"])
        self.assertFalse(self.launched[-1]["outputs"])
        self.assertEqual(retry["covers"], ["b"])
        self.accept(self.launched[-1])
        with self.assertRaisesRegex(ValueError, "unfinished"):
            self.board.finish()

    def test_recovery_revalidates_inputs_before_launch(self):
        self.accept(self.start())
        self.board.dispatch("ids", "Read IDs", "Compare", covers=["b"], after=["count"])
        self.stop(self.launched[-1])
        self.events["count"].update(result="changed", sha256=key_of("changed"))
        with self.assertRaisesRegex(ValueError, "unverified_result"):
            self.board.recover("ids")
        self.assertEqual(len(self.launched), 2)

    def test_unchanged_status_never_replaces_board(self):
        self.stop(self.start(), None)
        self.board.status()
        with patch.object(self.board, "_write", side_effect=AssertionError("unexpected write")):
            self.assertEqual(self.board.status("count")["state"], "unknown")

    def test_access_retry_does_not_replay_start(self):
        real_replace = safe_io.os.replace
        def flaky(src, dest):
            if replace.call_count == 1:
                raise PermissionError(errno.EACCES, "busy")
            real_replace(src, dest)
        with patch.object(safe_io.os, "replace", side_effect=flaky) as replace:
            self.start()
        self.assertEqual(replace.call_count, 2)
        self.assertEqual(len(self.launched), 1)

    def test_failed_publication_keeps_previous_bytes_and_private_diagnostic(self):
        before = self.board.file.read_bytes()
        failure = PermissionError(errno.EACCES, "private error", "private/path")
        with patch.object(safe_io, "_DELAYS", ()), patch.object(safe_io.os, "replace", side_effect=failure):
            with self.assertRaises(PermissionError) as caught:
                self.start()
        diagnostic = safe_io.diagnostic(caught.exception, "worker")
        self.assertEqual((diagnostic["stage"], diagnostic["file"]), ("replace", "board"))
        self.assertNotIn("private", str(diagnostic))
        self.assertFalse(self.launched)
        self.assertEqual(self.board.file.read_bytes(), before)
