"""Resume graph callbacks from a private, host-owned directory."""
from contextlib import closing, contextmanager
import json
from pathlib import Path
import sqlite3

from .storage import canonical, digest, require


class Journal:
    """One immutable job per directory. An incomplete dispatch needs reconciliation."""

    def __init__(self, directory: Path, job: dict, *, resume=False):
        self.path = directory / "calls.sqlite"
        self.reused = []
        self.started = []
        identity = digest(canonical(job))
        if resume:
            require(directory.is_dir() and not directory.is_symlink() and
                    not directory.is_junction() and self.path.is_file() and
                    not self.path.is_symlink(), "invalid journal directory")
            with self._open() as db:
                require(db.execute("SELECT id FROM job").fetchall() == [(identity,)],
                        "job changed")
                require(db.execute("SELECT 1 FROM calls WHERE answer IS NULL LIMIT 1").fetchone()
                        is None, "dispatch unconfirmed")
        else:
            require(not directory.exists(), "use --resume for an existing journal")
            directory.mkdir(mode=0o700)
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute("CREATE TABLE job(id TEXT NOT NULL)")
                db.execute("INSERT INTO job VALUES(?)", (identity,))
                db.execute("CREATE TABLE decisions(name TEXT PRIMARY KEY, fingerprint TEXT NOT NULL)")
                db.execute("CREATE TABLE calls(name TEXT PRIMARY KEY, request TEXT NOT NULL, "
                           "answer BLOB, checksum TEXT)")

    @contextmanager
    def _open(self):
        # A missing database after a restart must never start a second job.
        with closing(sqlite3.connect(self.path.absolute().as_uri() + "?mode=rw", uri=True)) as db, db:
            yield db

    def execute(self, spec, select, invoke):
        """Use a deterministic selector. Bind the full spec and routing policy in job."""
        from . import graph

        def remember(name, value):
            fingerprint = digest(canonical(value))
            with self._open() as db:
                db.execute("INSERT OR IGNORE INTO decisions VALUES(?, ?)", (name, fingerprint))
                require(db.execute("SELECT fingerprint FROM decisions WHERE name=?", (name,)).fetchone()
                        == (fingerprint,), "spec or routing changed")

        def decide(name, *args):
            vote = select(name, *args)
            remember(name, [args, vote["choice"]])
            return vote

        remember("spec", spec)
        report = graph.execute(spec, decide, self.wrap(invoke))
        if self.reused:
            report["overlap"] = None
            for record in report["records"]:
                if record["key"] in self.reused:
                    record["replayed"] = True
                    for field in ("started", "ended", "started_ns", "ended_ns"):
                        record.pop(field, None)
        return report

    def wrap(self, invoke):
        def dispatch(node, packet, schema):
            name = node["key"]
            request = digest(canonical([node, packet, schema]))
            with self._open() as db:
                inserted = db.execute("INSERT OR IGNORE INTO calls(name, request) VALUES(?, ?)",
                                      (name, request)).rowcount
                if not inserted:
                    original, answer, checksum = db.execute(
                        "SELECT request, answer, checksum FROM calls WHERE name=?", (name,)
                    ).fetchone()
                    require(request == original, "assignment changed")
                    require(answer is not None, "dispatch unconfirmed")
                    require(digest(answer) == checksum, "damaged response")
                    self.reused.append(name)
                    return json.loads(answer)

            # Commit the reservation before calling the worker. On any failure leave it in place.
            self.started.append(name)
            reply = invoke(node, packet, schema)
            if reply.get("status") == "returned":
                data = canonical(reply)
                with self._open() as db:
                    saved = db.execute("UPDATE calls SET answer=?, checksum=? "
                                       "WHERE name=? AND request=? AND answer IS NULL",
                                       (data, digest(data), name, request)).rowcount
                    require(saved == 1, "reservation lost")
            return reply

        return dispatch
