"""In-memory and SQLite stores for assessed outcomes."""
import hashlib
import json
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Protocol


def canonical(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def require(value, code):
    if not value:
        raise ValueError(code)


class Memory(Protocol):
    def events(self, cohort: str) -> list[dict]: ...
    def append(self, identifier: str, cohort: str, entry: dict) -> bool: ...


class Ephemeral:
    def __init__(self):
        self.rows = {}

    def append(self, identifier, cohort, entry):
        prior = self.rows.get(identifier)
        require(not prior or prior == (cohort, entry), "outcome_changed")
        self.rows[identifier] = (cohort, entry)
        return prior is None

    def events(self, cohort):
        return [r for key, r in self.rows.values() if key == cohort][-200:]


class SQLiteMemory:
    def __init__(self, path: Path):
        self.path = path
        require(path.resolve() == path, "unsafe_memory")
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.open() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS observation (id TEXT PRIMARY KEY,cohort TEXT NOT NULL,body TEXT NOT NULL)"
            )
            db.execute("CREATE INDEX IF NOT EXISTS by_cohort ON observation(cohort)")

    @contextmanager
    def open(self):
        with closing(sqlite3.connect(self.path, timeout=0.6)) as connection, connection:
            yield connection

    def append(self, identifier, cohort, entry):
        data = canonical(entry).decode()
        with self.open() as db:
            new = db.execute(
                "INSERT OR IGNORE INTO observation VALUES(?,?,?)", (identifier, cohort, data)
            ).rowcount
            require(
                new
                or db.execute("SELECT cohort,body FROM observation WHERE id=?", (identifier,)).fetchone()
                == (cohort, data),
                "outcome_changed",
            )
        return bool(new)

    def events(self, cohort):
        with self.open() as db:
            rows = db.execute(
                "SELECT body FROM observation WHERE cohort=? ORDER BY rowid DESC LIMIT 200", (cohort,)
            ).fetchall()
        return [json.loads(v) for (v,) in reversed(rows)]
