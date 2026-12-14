"""Attached Persistent calls. The host retains execution and approval authority."""
import math
import time

from maf11.storage import require
from .progress import _hint
from .sources import bind_sources


def run_step(board, key, task, check, *, covers, wait=None, select=None,
             allow_recovery=None, **assignment):
    """Reserve and follow one assignment, with optional host-approved read recovery.

    The wait budget covers both attempts. A status lookup or reattachment never
    creates a recovery. Workers and selectors must enforce their own time limits.
    """
    require(wait is None or (type(wait) in (float, int) and math.isfinite(wait)
                             and wait >= 0), "invalid_wait")
    require(allow_recovery is None or callable(allow_recovery), "invalid_recovery_policy")
    require(isinstance(covers, (list, tuple)) and covers and
            all(isinstance(k, str) and k in board.requirements for k in covers),
            "invalid_coverage")
    for text in (task, check, *(board.requirements[k] for k in covers)):
        refs = bind_sources(text, board.owner["workspace"])
        require(not any(refs[k] for k in ("outside", "ambiguous", "excess")),
                "source_scope_needs_lead")
    previous = any(s["key"] == key for s in board.status()["steps"])
    deadline = None if wait is None else time.monotonic() + wait
    board.dispatch(key, task, check, covers=covers, **assignment)
    if wait == 0:
        return board.status(key)

    def follow(step):
        remaining = None if deadline is None else max(0, deadline - time.monotonic())
        return board.follow(step, seconds=remaining)

    result = follow(key)
    if (not previous and allow_recovery is not None and result["state"] == "failed"
            and result.get("recoverable") is True and not result.get("recovery_of")
            and (deadline is None or time.monotonic() < deadline)
            and allow_recovery(key, result["case"], result["recovery_sha256"]) is True):
        # recover() rechecks the interruption proof and assignment under the lock.
        replacement = board.recover(key)
        result = follow(replacement["key"])
        result["recovered_from"] = key
        key = replacement["key"]

    if result["wake"]["reason"] in {"cancelled", "paused", "superseded", "board_unavailable", "finished", "stale"}:
        result["advice"] = _hint("hold")
        return result
    if result["state"] in {"reserved", "running"}:
        result["advice"] = _hint("wait")
        return result
    result["advice"] = board.advise(key, select=select)
    try:
        snapshot = board.status()
    except ValueError as exc:
        if str(exc) != "stale_controller":
            raise
        result["wake"]["reason"] = "superseded"
        result["advice"] = _hint("hold")
        return result
    if snapshot["mode"] != "running":
        result["advice"] = _hint("hold")
    result["remaining"] = snapshot["coverage"]["missing"]
    return result
