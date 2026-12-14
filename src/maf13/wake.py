"""Wait for a Persistent step. A filesystem notification is never a receipt."""
from contextlib import nullcontext
import ctypes
from ctypes import wintypes as win
import math
import os
import time

from maf11.storage import require
from maf12.board import KEY


_STALE = 150
_INTERVAL = 0.25


class Changes:
    """Arm before the first status read and rearm before inspecting a change."""

    def __init__(self, path):
        self.path = path
        self.api = ctypes.WinDLL("kernel32", use_last_error=True)
        for name, result, args in (
            ("FindFirstChangeNotificationW", win.HANDLE, [win.LPCWSTR, win.BOOL, win.DWORD]),
            ("WaitForSingleObject", win.DWORD, [win.HANDLE, win.DWORD]),
            ("FindNextChangeNotification", win.BOOL, [win.HANDLE]),
            ("FindCloseChangeNotification", win.BOOL, [win.HANDLE]),
        ):
            fn = getattr(self.api, name)
            fn.argtypes = args
            fn.restype = result

    def __enter__(self):
        # File names, directory names and last-write times, including subdirectories.
        handle = self.api.FindFirstChangeNotificationW(str(self.path), True, 1 | 2 | 16)
        if not handle or handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        self.handle = handle
        return self

    def wait(self, seconds):
        code = self.api.WaitForSingleObject(self.handle, max(1, math.ceil(seconds * 1000)))
        if code == 258:  # WAIT_TIMEOUT
            return False
        if code != 0 or not self.api.FindNextChangeNotification(self.handle):
            raise ctypes.WinError(ctypes.get_last_error())
        return True

    def __exit__(self, *args):
        self.api.FindCloseChangeNotification(self.handle)


def _identity(path):
    try:
        info = path.stat()
    except FileNotFoundError:
        return None
    return info.st_ino, info.st_mtime_ns, info.st_size


def follow(board, key, seconds=None):
    """Wait for one active step, without launching or recovering any work.

    Hosts may atomically publish <key>/heartbeat.json and <key>/outcome.json
    inside the private board root. These files signal activity only. The
    ordinary observation callback must still verify the result.
    """
    require(isinstance(key, str) and KEY.fullmatch(key), "invalid_step")
    require(seconds is None or (type(seconds) in (float, int) and
            math.isfinite(seconds) and seconds >= 0), "invalid_wait")
    folder = board.root / key
    start = time.monotonic()
    deadline = start + seconds if seconds is not None else math.inf
    started_at = time.time()
    notices = 0
    row = None
    previous = None
    sample_at = start
    subscribed = Changes(board.root) if os.name == "nt" else nullcontext()

    def done(reason):
        wake = dict(reason=reason, elapsed_ms=round((time.monotonic() - start) * 1000),
                    notifications=notices, mode="directory_event" if watcher else "poll")
        return dict(row or {"key": key, "state": "unknown"}, wake=wake)

    with subscribed as watcher:
        while True:
            # Snapshot notification identities *before* invoking the observer:
            # if it races a publication the next iteration will see a change.
            marker = (_identity(board.file), _identity(folder / "outcome.json"))
            if marker[0] is None:
                return done("board_unavailable")
            beat = _identity(folder / "heartbeat.json")
            last_active = beat[1] / 1e9 if beat else (row or {}).get("reserved_at", started_at)
            remaining = _STALE - max(0, time.time() - last_active)
            now = time.monotonic()
            if (marker != previous or now >= deadline or remaining <= 0 or
                    (not beat and now >= sample_at)):
                previous = marker
                try:
                    state = board._load()
                    if state["revision"] != board.owner["revision"]:
                        return done("superseded")
                    if state["mode"] != "running":
                        return done(state["mode"])
                    first = row is None
                    row = board.status(key)
                except ValueError as exc:
                    if str(exc) != "stale_controller":
                        raise
                    return done("superseded")
                if row["revision"] != board.owner["revision"]:
                    return done("superseded")
                if row["state"] not in ("running", "reserved"):
                    return done("already_terminal" if first else "outcome")
                if now >= deadline:
                    return done("deadline")
                if remaining <= 0:
                    return done("stale")
                sample_at = time.monotonic() + _INTERVAL
                if first:  # Recompute the watchdog from the actual reservation.
                    continue
            delay = min(remaining, deadline - time.monotonic())
            if not beat:
                delay = min(delay, sample_at - time.monotonic())
            if delay <= 0:
                continue
            if watcher:
                if watcher.wait(delay):
                    notices += 1
            else:
                time.sleep(min(delay, _INTERVAL))
