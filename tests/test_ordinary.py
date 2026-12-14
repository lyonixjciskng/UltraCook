"""Ordinary Ultra is an attached operation, including after a caller timeout."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from threading import Event
import unittest
from unittest.mock import Mock, patch

from maf11.storage import Ephemeral, canonical, digest
from maf13 import Matrix, ordinary


class OrdinaryDelivery(unittest.TestCase):
    def setUp(self):
        self.matrix = Matrix(Ephemeral(), "sample", "review", "analysis")
        self.started, self.release = Event(), Event()
        self.addCleanup(self.release.set)
        self.calls = []

    def worker(self, job):
        self.calls.append(job["stage"])
        self.started.set()
        if not self.release.wait(5):
            raise TimeoutError
        return dict(finding="verified", checks={"c1": "matched"},
                    observation=dict(thread="internal-worker", evidence="a" * 64))

    def start(self):
        handle = self.matrix.submit(["verify_logic", "independent"],
                                    "Check counts", ["Equal"], worker=self.worker)
        self.assertTrue(self.started.wait(2))
        return handle

    def test_lead_can_work_then_join_once(self):
        with patch.object(self.matrix, "run", wraps=self.matrix.run) as run:
            handle = self.start()
            self.assertEqual(self.calls, ["verify_logic"])
            self.release.set()  # The worker cannot finish before this lead action.
            report = handle.join(timeout=3)
            self.assertEqual(report["state"], "pending_review")
            self.assertTrue(report["stages"][-1]["result"]["handoff"])
            self.assertEqual(report["stages"][0]["result"]["checks"], {"c1": "matched"})
            self.assertEqual(report["records"][0]["evidence"], "a" * 64)
            self.assertNotIn("internal-worker", json.dumps(report))
            self.assertNotIn("selections", report)
            self.assertNotIn("vote", report["stages"][0])
            report["coverage"]["checks"].clear()
            report["stages"][0]["result"].clear()
            full = handle.join(full=True)
            self.assertEqual(full["coverage"]["checks"], [1])
            self.assertEqual(full["stages"][0]["result"]["finding"], "verified")
            self.assertEqual(full["records"][0]["thread"], "internal-worker")
            self.assertIn("selections", full)
            delivery = full.pop("delivery")
            self.assertEqual(delivery["sha256"], digest(canonical([delivery["id"], full])))
            self.assertEqual(delivery["transport"], "ready")
            full["stages"].clear()
            self.assertEqual(len(handle.join()["stages"]), 2)
            run.assert_called_once()

    def test_join_event_and_fallback(self):
        handle = self.start()
        with ThreadPoolExecutor(1) as pool:
            # Use an event gate instead of assuming a particular scheduling delay.
            armed = Event()
            wait = handle._ready.wait
            windows = ordinary._wait_windows

            def signal_then_wait(*args):
                armed.set()
                return (windows if os.name == "nt" else wait)(*args)

            target, name = (ordinary, "_wait_windows") if os.name == "nt" else (handle._ready, "wait")
            with patch.object(target, name, signal_then_wait):
                future = pool.submit(handle.join, 3)
                self.assertTrue(armed.wait(2))
                self.release.set()
                report = future.result(timeout=4)
        self.assertEqual(report["state"], "pending_review")
        self.assertIn(report["delivery"]["transport"], {"thread_event", "event"})

    def test_native_error_falls_back_and_deadline_does_not_repeat(self):
        handle = self.start()
        with patch.object(ordinary, "_wait_windows", side_effect=OSError):
            pending = handle.join(timeout=0.03)
        self.assertEqual(pending["state"], "pending")
        self.assertEqual(pending["delivery"]["transport"], "event")
        self.assertEqual(handle.join(timeout=0)["state"], "pending")
        self.release.set()
        final = handle.join(timeout=2)
        self.assertEqual(final["state"], "pending_review")
        self.assertEqual(final["delivery"]["id"], pending["delivery"]["id"])
        self.assertEqual(self.calls, ["verify_logic"])

    def test_expired_without_reply_then_late_answer(self):
        with patch.object(ordinary, "LIFETIME", 0):
            handle = self.start()
        self.assertEqual(handle.join()["state"], "unconfirmed")
        self.assertEqual(handle.join()["delivery"]["reason"], "stale")
        self.release.set()
        self.assertTrue(handle._ready.wait(2))
        self.assertEqual(handle.join()["state"], "pending_review")
        self.assertEqual(self.calls, ["verify_logic"])

    def test_mutated_or_crossed_publication_fails_closed(self):
        self.release.set()
        first, second = self.start(), self.start()
        first.join()
        second.join()
        second._sealed = first._sealed
        with self.assertRaisesRegex(ValueError, "report_mismatch"):
            second.join()
        first._sealed[1]["coverage"].clear()
        with self.assertRaisesRegex(ValueError, "report_mismatch"):
            first.join(full=True)

    def test_unconfirmed_callback_stays_unconfirmed(self):
        worker = Mock(side_effect=TimeoutError("private diagnostic"))
        handle = self.matrix.submit(["compare", "draft", "independent"],
                                    "Estimate", ["check"], worker=worker)
        for _ in range(2):
            report = handle.join()
            self.assertEqual(report["state"], "needs_lead")
            self.assertEqual(report["records"][0]["outcome"], "unconfirmed")
            self.assertEqual(report["coverage"]["missing_checks"], [1])
            self.assertNotIn("private diagnostic", json.dumps(report))
        worker.assert_called_once()

    def test_compact_handoff_retains_held_branch_and_missing_source(self):
        def invoke(node, packet, schema):
            held = []
            if node["role"] == "quality":
                held.append(next(iter(packet["branches"])))
                body = dict(scores=[dict(role=r, score=92, issue="none", fix="")
                                    for r in packet["branches"]])
            else:
                body = dict(finding=node["role"], evidence=["line 3"], limits="fixture")
            return dict(status="returned", text=json.dumps(body), held=held,
                        thread="private-thread", evidence=digest(node["key"].encode()))

        handle = self.matrix.submit(
            ["compare", "independent"], "ultracook Compare labels", ["members"],
            worker=self.fail, sources={"hidden-title": "x" * 12001},
            choose=lambda _: "swarm", invoke=invoke,
            select=lambda name, axis, features, options, default: {"choice": default})
        report = handle.join(timeout=3)
        team = report["subteams"]["step_0"]
        held, = team["escalated"]
        self.assertEqual(report["state"], "needs_lead")
        self.assertEqual(report["coverage"]["missing_sources"], ["S1"])
        self.assertEqual(team["branches"][held]["evidence"], ["line 3"])
        self.assertTrue(any(r.get("coverage") == "structure_only" for r in report["records"]))
        self.assertNotIn("private-thread", json.dumps(report))
        self.assertNotIn("hidden-title", json.dumps(report))
        self.assertLess(len(canonical(report)), len(canonical(handle.join(full=True))))

    def test_selector_exception_does_not_leak_or_resubmit(self):
        choose = Mock(side_effect=TimeoutError("private diagnostic"))
        handle = self.matrix.submit(["collect", "independent"], "Test", ["check"],
                                    worker=self.fail, choose=choose)
        for _ in range(2):
            report = handle.join()
            self.assertEqual(report["state"], "unconfirmed")
            self.assertNotIn("private diagnostic", json.dumps(report))
        choose.assert_called_once()

    def test_protected_never_starts_a_worker_or_thread(self):
        worker = Mock()
        with patch.object(ordinary, "Thread", side_effect=AssertionError):
            handle = self.matrix.submit(["collect", "independent"], "Local", ["check"],
                                        worker=worker, protected=True)
        self.assertEqual(handle.join()["state"], "solo")
        worker.assert_not_called()

    def test_assignment_inputs_frozen_before_dispatch(self):
        observed = []
        entered = Event()

        def delayed(*args, **kwargs):
            entered.set()
            self.release.wait(3)
            return self.matrix.run(*args, **kwargs)

        checks, sources = ["read"], {"data": "original"}
        handle = ordinary.submit(Mock(run=delayed), ["collect", "independent"], "Observe",
                                 checks, sources=sources,
                                 worker=lambda job: observed.append(job) or {"finding": "done"})
        self.assertTrue(entered.wait(2))
        checks.clear()
        sources["data"] = "changed"
        self.release.set()
        self.assertEqual(handle.join()["state"], "pending_review")
        self.assertEqual(observed[0]["checks"], ["read"])
        self.assertEqual(observed[0]["sources"], {"S1": "1: original"})
