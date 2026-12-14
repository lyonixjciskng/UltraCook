from pathlib import Path
import tempfile
import unittest
from uuid import uuid4

from maf12.board import fingerprint, key_of
from maf13 import Board, run_step
from maf13.recovery import interrupted


class AttachedStep(unittest.TestCase):
    def setUp(self):
        private = tempfile.TemporaryDirectory()
        self.addCleanup(private.cleanup)
        root = Path(private.name).resolve()
        owner = dict(parent=uuid4().hex, session_id=str(uuid4()), turn_id=str(uuid4()),
                     workspace=str(root), revision=1, protected=False, writable=False)
        self.events = {}
        self.starts = []
        self.board = Board(root, owner, self.start, self.events.get,
                           authorize=lambda *args: True, requirements={"read": "Compare IDs"})

    def start(self, spec):
        self.starts.append(spec)
        case = uuid4().hex
        if len(self.starts) == 1:
            self.events[spec["key"]] = interrupted(
                spec, case, stopped=True, read_only=True, external_effects=0,
                evidence_sha256=key_of("verified interruption"))
        else:
            self.events[spec["key"]] = dict(state="accepted", case=case, binding=fingerprint(spec),
                                             covers=["read"], result="match", sha256=key_of("match"),
                                             witness=key_of("checked"))

    def send(self, **kw):
        return run_step(self.board, "ids", "Compare the catalogs", "Read both",
                        covers=["read"], **kw)

    def test_only_new_attached_call_can_recover_with_approval(self):
        def approve(key, case, witness):
            return (key == "ids" and case == self.events[key]["case"]
                    and witness == key_of("verified interruption"))
        reply = self.send(allow_recovery=approve)
        self.assertEqual(reply["recovered_from"], "ids")
        self.assertEqual(reply["advice"]["choice"], "conclude")
        self.assertEqual(reply["remaining"], [])
        self.assertEqual(len(self.starts), 2)
        self.assertEqual(self.board.finish(), "finished")

    def test_reattaching_does_not_authorize_another_worker(self):
        self.assertEqual(self.send(wait=0)["state"], "failed")
        self.send(allow_recovery=lambda *_: self.fail("unexpected recovery"))
        self.assertEqual(len(self.starts), 1)

    def test_validate_before_launch(self):
        with self.assertRaisesRegex(ValueError, "invalid_wait"):
            self.send(wait=-1)
        with self.assertRaisesRegex(ValueError, "source_scope"):
            run_step(self.board, "x", "Read ../outside.csv", "Check", covers=["read"])
        self.board.requirements["read"] = "Read ../outside.csv"
        with self.assertRaisesRegex(ValueError, "source_scope"):
            self.send()
        self.assertFalse(self.starts)

    def test_revision_changed_by_host_during_advice(self):
        def supersede(*_):
            Board(self.board.root, dict(self.board.owner, revision=2), self.start, self.events.get,
                  authorize=lambda *_: True, requirements=self.board.requirements)
            return {"choice": "conclude"}

        result = self.send(allow_recovery=lambda *_: True, select=supersede)
        self.assertEqual(result["wake"]["reason"], "superseded")
        self.assertEqual(result["advice"]["choice"], "hold")
        self.assertNotIn("remaining", result)

    def test_deadline_is_not_a_completion_or_a_retry(self):
        self.board.start = self.starts.append
        observed = self.send(wait=0.01)
        self.assertEqual(observed["wake"]["reason"], "deadline")
        self.assertEqual(observed["advice"]["choice"], "wait")
        self.assertEqual(len(self.starts), 1)
        with self.assertRaises(ValueError):
            self.board.finish()
