import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor

from maf11.journal import Journal


class PersistentChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "задание 1"
        self.job = {"revision": 1}

    def cli(self, *args, code=0, new=False):
        mode = "--journal" if new else "--resume"
        proc = subprocess.run([sys.executable, "-m", "maf11", mode, str(self.folder), *args],
                              capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, code, proc.stdout + proc.stderr)
        return proc.stdout

    def test_resume_across_processes(self):
        first = self.cli("--pause", new=True)
        self.assertIn("PAUSED", first)
        self.assertIn("reused 0  /  started 3", first)
        second = self.cli()
        self.assertIn("reused 3  /  started 2", second)
        self.assertIn("ru  62 rules  [saved]", second)
        self.assertIn("independent review pending", second)
        self.assertIn("reused 5  /  started 0", self.cli())
        self.assertIn("job changed", self.cli("--case", "clean", code=2))

    def test_missing_return_survives_restart(self):
        self.assertIn("NEEDS_LEAD", self.cli("--case", "timeout", code=2, new=True))
        again = self.cli("--case", "timeout", code=2)
        self.assertIn("dispatch unconfirmed", again)
        self.assertNotIn("quality_0", again)

    def test_killed_worker_cannot_be_issued_again(self):
        code = """
import os, sys
from pathlib import Path
from maf11.journal import Journal
def worker(*args):
    print("issued", flush=True)
    os._exit(23)
Journal(Path(sys.argv[1]), {"revision": 1}).wrap(worker)({"key": "inspect"}, {}, {})
"""
        result = subprocess.run([sys.executable, "-c", code, str(self.folder)],
                                capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 23, result.stderr)
        self.assertEqual(result.stdout.strip(), "issued")
        with self.assertRaisesRegex(ValueError, "unconfirmed"):
            Journal(self.folder, self.job, resume=True)

    def test_parallel_claim_and_changed_packet(self):
        first = Journal(self.folder, self.job)
        second = Journal(self.folder, self.job, resume=True)
        entered, release = threading.Event(), threading.Event()
        args = ({"key": "inspect"}, {"file": "a"}, {})
        reply = {"status": "returned", "text": "observed", "held": ["logic"]}

        def worker(*_):
            entered.set()
            self.assertTrue(release.wait(10))
            return reply

        dispatch = second.wrap(self.fail)
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(first.wrap(worker), *args)
            try:
                self.assertTrue(entered.wait(10))
                with self.assertRaisesRegex(ValueError, "unconfirmed"):
                    dispatch(*args)
            finally:
                release.set()
            self.assertEqual(future.result(), reply)
        self.assertEqual(dispatch(*args), reply)
        with self.assertRaisesRegex(ValueError, "changed"):
            dispatch(args[0], {"file": "b"}, {})
        db = sqlite3.connect(first.path)
        try:
            with db:
                db.execute("UPDATE calls SET answer = ?", (b"{}",))
        finally:
            db.close()
        with self.assertRaisesRegex(ValueError, "damaged"):
            dispatch(*args)
        self.assertFalse(second.started)

    def test_existing_unrelated_directory_is_untouched(self):
        self.assertIn("invalid journal directory", self.cli(code=2))
        self.assertFalse(self.folder.exists())
        self.folder.mkdir()
        self.assertIn("use --resume", self.cli(code=2, new=True))
        self.assertIn("invalid journal directory", self.cli(code=2))
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_changed_route_stops_before_new_dispatch_and_cache_is_not_worker_time(self):
        spec = dict(text="Check both counts", kind="review", domain="research",
                    flags=[], parallel=True, checks=["equal"], sources={})

        def choose(*args):
            return {"choice": args[-1]}

        def worker(node, packet, schema):
            if node["role"] == "quality":
                votes = [dict(role=role, score=100, issue="none", fix="") for role in packet["branches"]]
                return {"status": "returned", "text": json.dumps({"scores": votes})}
            return {"status": "returned", "text": '{"finding":"2","evidence":[],"limits":""}'}

        first = Journal(self.folder, self.job)
        self.assertEqual(first.execute(spec, choose, worker)["state"], "ready")
        second = Journal(self.folder, self.job, resume=True)
        replay = second.execute(spec, choose, self.fail)
        self.assertEqual(replay["state"], "ready")
        self.assertIsNone(replay["overlap"])
        self.assertEqual(len(second.reused), len(first.started))
        self.assertTrue(all(r["replayed"] and "started" not in r for r in replay["records"]))
        with self.assertRaisesRegex(ValueError, "routing changed"):
            second.execute(spec, lambda *args: {"choice": "trio"}, self.fail)
        self.assertEqual(second.started, [])
