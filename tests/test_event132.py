"""Use real reservations and trusted local callbacks to test the waiting lead."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from uuid import uuid4

from maf12.board import fingerprint, key_of
from maf13 import Board
from maf13.recovery import interrupted
from maf13.safe_io import atomic


class EventBoard(unittest.TestCase):
    def setUp(self):
        private = tempfile.TemporaryDirectory()
        self.addCleanup(private.cleanup)
        self.root = Path(private.name).resolve()
        self.folder = self.root / "one"
        self.folder.mkdir()
        self.owner = dict(parent=uuid4().hex, session_id=str(uuid4()), turn_id=str(uuid4()),
                          workspace=str(self.root), revision=1, protected=False, writable=False)
        self.reports = {}
        self.sent = []
        self.board = self.open()

    def open(self):
        return Board(self.root, self.owner, self.sent.append, self.reports.get,
                     authorize=lambda *_: True, requirements={"a": "Count", "b": "Compare"})

    def begin(self, covers=("a", "b")):
        self.board.dispatch("one", "Confidential text", "Private check", covers=covers)

    def accept(self, **flags):
        spec = self.sent[0]
        self.reports["one"] = dict(state="accepted", case=uuid4().hex, binding=fingerprint(spec),
                                   result="private", sha256=key_of("private"), witness="a"*64,
                                   covers=sorted(spec["criteria"]), review_flags=flags)

    def test_completion_before_follow(self):
        self.begin()
        self.accept()
        row = self.board.follow("one", seconds=0)
        self.assertEqual(row["wake"]["reason"], "already_terminal")
        self.assertEqual(row["result"], "private")

    def test_notification_before_wait_is_not_lost(self):
        self.begin()
        atomic(self.folder / "heartbeat.json", {})
        original = self.board.status
        reads = []

        def finish_after_read(key):
            row = original(key)
            reads.append(key)
            if len(reads) == 1:
                self.accept()
                atomic(self.folder / "outcome.json", {})
            return row

        with patch.object(self.board, "status", finish_after_read):
            row = self.board.follow("one", seconds=3)
        self.assertEqual((row["state"], row["wake"]["reason"]), ("accepted", "outcome"))
        self.assertEqual(reads, ["one", "one"])

    def test_event_verifies_host_observation(self):
        self.begin()
        atomic(self.folder / "heartbeat.json", {})
        observed = threading.Event()

        def observe(key):
            observed.set()
            return self.reports.get(key)

        self.board.observe = observe
        with ThreadPoolExecutor(1) as pool:
            waiting = pool.submit(self.board.follow, "one", 4)
            self.assertTrue(observed.wait(2))
            self.accept()
            atomic(self.folder / "outcome.json", {"result": "untrusted"})
            row = waiting.result(timeout=5)
        self.assertEqual(row["result"], "private")
        self.assertEqual(row["wake"]["mode"], "directory_event" if os.name == "nt" else "poll")
        self.assertEqual(len(self.sent), 1)

    def test_unverified_marker_and_wrong_binding_do_not_finish(self):
        self.begin()
        self.accept()
        self.reports["one"]["binding"] = "b"*64
        atomic(self.folder / "outcome.json", {"state": "accepted"})
        row = self.board.follow("one", seconds=0.03)
        self.assertEqual(row["state"], "reserved")
        self.assertEqual(row["wake"]["reason"], "deadline")
        self.assertEqual(self.board.advise("one")["choice"], "wait")
        self.assertEqual(len(self.sent), 1)

    def test_in_memory_observer_without_markers(self):
        self.begin()
        original = self.board.status
        reads = []

        def finish_after_read(key):
            row = original(key)
            reads.append(key)
            if len(reads) == 1:
                self.accept()
            return row

        with patch.object(self.board, "status", finish_after_read), \
                patch("maf13.wake.Changes", return_value=nullcontext()):
            row = self.board.follow("one", seconds=3)
        self.assertEqual((row["state"], row["wake"]["mode"]), ("accepted", "poll"))
        self.assertEqual(row["wake"]["reason"], "outcome")

    def test_stale_worker_and_controls_stop_waiting(self):
        self.begin()
        heartbeat = self.folder / "heartbeat.json"
        atomic(heartbeat, {})
        os.utime(heartbeat, (1, 1))
        self.assertEqual(self.board.follow("one")["wake"]["reason"], "stale")
        self.board.control("pause")
        self.assertEqual(self.board.follow("one")["wake"]["reason"], "paused")
        self.assertEqual(self.board.advise("one")["choice"], "hold")
        self.board.control("cancel")
        self.assertEqual(self.board.follow("one")["wake"]["reason"], "cancelled")
        self.assertEqual(len(self.sent), 1)

    def test_superseded_revision(self):
        self.begin()
        self.owner["revision"] += 1
        next_board = self.open()
        for board in (self.board, next_board):
            self.assertEqual(board.follow("one", 0)["wake"]["reason"], "superseded")
            self.assertEqual(board.advise("one")["choice"], "hold")

    def test_interruption_advice_does_not_dispatch(self):
        self.begin()
        self.reports["one"] = interrupted(self.sent[0], uuid4().hex, stopped=True,
                                          read_only=True, external_effects=0,
                                          evidence_sha256="b" * 64)
        self.assertEqual(self.board.follow("one", 0)["state"], "failed")
        self.assertEqual(self.board.advise("one")["choice"], "recover")
        self.assertEqual(len(self.sent), 1)

    def test_unknown_stays_local(self):
        self.begin()
        self.reports["one"] = dict(state="unknown", binding=fingerprint(self.sent[0]))
        self.assertEqual(self.board.follow("one", 0)["state"], "unknown")
        self.assertEqual(self.board.advise("one", lambda *_: self.fail())["choice"], "hold")
        self.assertEqual(len(self.sent), 1)

    def test_one_advisory_call_across_concurrent_waiters_and_reopen(self):
        self.begin()
        self.accept()
        calls = []

        def select(*args):
            calls.append(args)
            return {"choice": "inspect", "next": "untrusted"}

        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(lambda _: self.board.advise("one", select), range(4)))
        self.assertEqual(self.open().advise("one", select), results[0])
        self.assertTrue(all(result == results[0] for result in results))
        self.assertEqual(results[0]["choice"], "inspect")
        self.assertNotIn("untrusted", str(results))
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][:2], ("continuation", "continuation"))
        self.assertEqual(calls[0][-1], "conclude")
        for secret in ("Confidential", "Private", "private", self.owner["parent"],
                       self.reports["one"]["case"], self.reports["one"]["witness"]):
            self.assertNotIn(secret, str(calls))
        self.assertEqual(self.board.status()["mode"], "running")

    def test_missing_coverage_cannot_conclude(self):
        self.begin(("a",))
        self.accept()
        result = self.board.advise("one", lambda *_: {"choice": "conclude"})
        self.assertEqual((result["choice"], result["origin"]), ("advance", "fallback_local"))
        self.assertEqual(self.open().advise("one"), result)

    def test_partial_review_and_selector_interruption(self):
        self.begin()
        self.accept(partial=True)

        def unavailable(*_):
            raise TimeoutError()

        result = self.board.advise("one", unavailable)
        self.assertEqual((result["choice"], result["origin"]), ("inspect", "fallback_local"))
        self.assertEqual(self.open().advise("one"), result)

    def test_pause_inside_selector_discards_pending_advice(self):
        self.begin()
        self.accept()

        def pause(*_):
            self.board.control("pause")
            return {"choice": "conclude"}

        self.assertEqual(self.board.advise("one", pause)["choice"], "hold")
