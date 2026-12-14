"""Bounded retries for Persistent metadata. Never replay a protected body or dispatch."""
from contextlib import ExitStack, contextmanager
import errno
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
import time

from maf11.storage import require
from maf12 import board as base


_DELAYS = (.015, .03, .06, .12, .24, .48, .64)
_KINDS = {"board.lock":"lock", **{k+".json": k for k in (
    "board", "binding", "heartbeat", "assignment", "started", "claimed", "opened",
    "outcome", "interrupt", "active", "terminal", "release", "policy", "review", "contract")}}


def _access(exc):
    return isinstance(exc, OSError) and (isinstance(exc, PermissionError)
        or exc.errno in (errno.EACCES, errno.EPERM) or getattr(exc, "winerror", None) in (5, 32, 33))


def _mark(exc, path, stage):
    if _access(exc) and not hasattr(exc, "_persistent_io"):
        kind = _KINDS.get(Path(path).name.lower(), "other") if isinstance(path, (str, Path)) else "other"
        exc._persistent_io = (stage, kind)


def diagnostic(exc, stage):
    """Only fixed labels and numeric OS codes may enter the public response."""
    if not _access(exc):
        return {}
    _mark(exc, getattr(exc, "filename2", None) or exc.filename, stage)
    where, kind = exc._persistent_io
    def number(x):
        return x if type(x) is int and 0 <= x < 65536 else None
    return dict(stage=where if where in ("read","pin","lock","prepare","replace","cleanup","cli","worker") else "access",
                file=kind if kind in _KINDS.values() else "other",
                errno=number(exc.errno), winerror=number(getattr(exc, "winerror", None)))


def _retry(path, stage, operation):
    deadline = time.monotonic() + 1.7
    for delay in (*_DELAYS, None):
        try:
            return operation()
        except OSError as exc:
            if not _access(exc):
                raise
            _mark(exc, path, stage)
            if delay is None or time.monotonic() + delay > deadline:
                raise
            time.sleep(delay)


def read(path):
    return _retry(path, "read", lambda: base.read(path))


@contextmanager
def task_lock(path):
    with ExitStack() as stack:
        _retry(path, "lock", lambda: stack.enter_context(base.task_lock(path)))
        yield


def atomic(path, row):
    """Flush one private copy, retry publishing those bytes, leave old data on failure."""
    require(path.resolve() == path, "unsafe_queue")
    data = json.dumps(row, ensure_ascii=False, allow_nan=False).encode()
    tmp = None
    try:
        with _retry(path, "prepare", lambda: NamedTemporaryFile(dir=path.parent, delete=False)) as stream:
            tmp = Path(stream.name)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())

        def publish():
            require(path.resolve() == path and tmp.resolve() == tmp, "unsafe_queue")
            os.replace(tmp, path)
        _retry(path, "replace", publish)
    except BaseException as failure:
        _mark(failure, path, "prepare")
        if tmp is not None:
            try:
                _retry(path, "cleanup", lambda: tmp.unlink(missing_ok=True))
            except OSError as cleanup:
                raise failure from cleanup
        raise


def heartbeat(folder, previous):
    now = time.monotonic()
    if previous is None or now - previous >= 15:
        atomic(folder / "heartbeat.json", dict(at=time.time()))
        return time.monotonic()
    return previous
