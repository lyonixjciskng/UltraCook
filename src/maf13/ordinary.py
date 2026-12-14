"""A single in-process Ultra dispatch. The host owns worker access and deadlines."""
from copy import deepcopy
from math import ceil, isfinite
import os
from threading import Event, Thread
from time import monotonic
from uuid import uuid4

from maf11.storage import canonical, digest, require


LIFETIME = 420


def _wait_windows(thread, ready, deadline):
    """Wait on this call's native thread completion event, without polling."""
    import ctypes
    from ctypes import wintypes as win

    api = ctypes.WinDLL("kernel32", use_last_error=True)
    api.OpenThread.argtypes = (win.DWORD, win.BOOL, win.DWORD)
    api.OpenThread.restype = win.HANDLE
    api.WaitForSingleObject.argtypes = (win.HANDLE, win.DWORD)
    api.WaitForSingleObject.restype = win.DWORD
    api.CloseHandle.argtypes = (win.HANDLE,)
    api.CloseHandle.restype = win.BOOL
    handle = api.OpenThread(0x00100000, False, thread.native_id)  # SYNCHRONIZE only
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        # Completion may have raced OpenThread, including reuse of a thread ID.
        delay = deadline - monotonic()
        if not ready.is_set() and delay > 0:
            code = api.WaitForSingleObject(handle, ceil(delay * 1000))
            if code not in (0, 258):  # signaled or timed out
                raise ctypes.WinError(ctypes.get_last_error())
    finally:
        api.CloseHandle(handle)


def _keep(row, fields):
    return {k: row[k] for k in fields if k in row and row[k] is not None}


def _brief(report):
    """Retain decisions needed for review without duplicating votes or shell logs."""
    brief = _keep(report, ("state", "error", "coverage", "checks", "repairs", "usage",
                           "evidence", "local", "inline_group"))
    brief["stages"] = [_keep(row, ("key", "stage", "mode", "state", "result", "error"))
                       for row in report.get("stages", [])]
    brief["records"] = [_keep(row, ("key", "stage", "role", "profile", "skill", "tool",
                                    "outcome", "error", "held", "issue", "score", "inputs",
                                    "coverage", "evidence"))
                        for row in report.get("records", [])]
    if "subteams" in report:
        brief["subteams"] = {
            key: _keep(team, ("state", "next", "branches", "escalated", "diagnosis"))
            for key, team in report["subteams"].items()
        }
    return brief


class _Handle:
    def __init__(self):
        self._id = uuid4().hex
        self._expires = monotonic() + LIFETIME
        self._ready = Event()
        self._sealed = None

    def _execute(self, run, args, options):
        try:
            report = deepcopy(run(*args, **options))
            require(report["state"] in ("solo", "needs_lead", "pending_review"),
                    "invalid_handoff")
            self._sealed = (digest(canonical([self._id, report])), report)
        except Exception as exc:
            # Never include callback text or retry a call with unknown effects.
            report = dict(state="unconfirmed", error=type(exc).__name__)
            self._sealed = (digest(canonical([self._id, report])), report)
        finally:
            self._ready.set()

    def join(self, timeout=None, *, full=False):
        """Return a fresh copy. A timeout neither cancels work nor dispatches it."""
        require(timeout is None or (type(timeout) in (int, float)
                and isfinite(timeout) and timeout >= 0), "invalid_timeout")
        started = monotonic()
        stop = self._expires if timeout is None else min(self._expires, started + timeout)
        transport = "ready"
        if not self._ready.is_set() and started < stop:
            transport = "event"
            if os.name == "nt":
                try:
                    _wait_windows(self._thread, self._ready, stop)
                    transport = "thread_event"
                except OSError:
                    pass
            if not self._ready.is_set() and monotonic() < stop:
                # The portable event also covers a failed native wait. Always
                # use the original budget, even for a second join on this handle.
                self._ready.wait(max(0, stop - monotonic()))
        delivery = dict(id=self._id, transport=transport,
                        elapsed_ms=round((monotonic() - started) * 1000))
        if not self._ready.is_set():
            expired = monotonic() >= self._expires
            delivery["reason"] = "stale" if expired else "deadline"
            return dict(state="unconfirmed" if expired else "pending", delivery=delivery)
        # An event is only a wake-up. Check the original operation and exact
        # snapshot even for results that were ready before the first join.
        require(self._sealed is not None, "missing_report")
        pin, saved = self._sealed
        report = deepcopy(saved)
        require(digest(canonical([self._id, report])) == pin, "report_mismatch")
        delivery.update(reason="sealed", sha256=pin)
        return dict(report if full else _brief(report), delivery=delivery)


def submit(matrix, stages, goal, checks, **options):
    """Start Matrix.run once. Keep the handle alive until the host saves its report."""
    handle = _Handle()
    if options.get("protected"):
        # Matrix.run handles this locally, before inspecting any private input.
        handle._execute(matrix.run, (stages, goal, checks), options)
        return handle
    args = (tuple(stages), goal, deepcopy(checks))
    frozen = {k: v if callable(v) else deepcopy(v) for k, v in options.items()}
    handle._thread = Thread(target=handle._execute, args=(matrix.run, args, frozen), daemon=True)
    handle._thread.start()
    return handle
