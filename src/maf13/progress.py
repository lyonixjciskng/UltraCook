"""One advisory checkpoint per reviewed step. The lead retains control."""
import sqlite3

from maf11.storage import require
from maf12.board import fingerprint, resolved
from .safe_io import atomic, read, task_lock


_HELP = {
    "advance": "Address the next uncovered requirement.",
    "inspect": "Cross-check the outstanding uncertainty against the original evidence.",
    "improve": "Correct the verified defect within the original scope.",
    "conclude": "Check the full result and request independent acceptance.",
    "hold": "Resolve the blocked or uncertain state before proceeding.",
    "recover": "Confirm the interrupted read before requesting a single recovery.",
    "wait": "Wait for the existing step without dispatching it again.",
}


def _hint(choice, origin="policy"):
    return dict(choice=choice, origin=origin, next=_HELP[choice])


def _plan(board, key):
    try:
        state = board.status()  # Revalidates current coverage, including review evidence.
    except ValueError as exc:
        if str(exc) != "stale_controller":
            raise
        return "hold"
    steps = state["steps"]
    row = next((s for s in steps if s["key"] == key), None)
    require(row is not None, "unknown_step")
    if state["mode"] != "running" or row["revision"] != state["revision"]:
        return "hold"
    if row["state"] in ("reserved", "running"):
        return "wait"
    if row["state"] != "accepted":
        recover = (row["state"] == "failed" and row.get("recoverable") is True
                   and not row.get("recovery_of") and not row["outputs"]
                   and not any(s.get("corrects") == key for s in steps))
        return "recover" if recover else "hold"
    if row != steps[-1] or not resolved(steps) or not row.get("witness") or not row.get("case"):
        return "hold"

    flags = row.get("review_flags", {})
    if not isinstance(flags, dict):
        return "hold"
    missing = state["coverage"]["missing"]
    if missing:
        choices = ["advance", "inspect"]
    elif flags.get("partial"):
        choices = ["inspect", "improve"]
    else:
        choices = ["conclude", "inspect"]
        if flags.get("repairs"):
            choices.append("improve")
    issue = "missing" if missing or flags.get("partial") else "mismatch" if flags.get("repairs") else "none"
    features = dict(kind="review", domain="analysis", stage="check", role="lead", size=1,
                    issue=issue, flags=["validate"] + (["multiple"] if len(missing) > 1 else [])
                    + (["structured"] if flags.get("partial") else []))
    decision = fingerprint([row["witness"], row["case"], row["revision"], row["binding"],
                            row["sha256"], features, choices])
    return decision, features, choices


def _decide(folder, features, choices, select):
    require(folder.resolve() == folder, "unsafe_advice")
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    default = choices[0]
    saved = folder / "advice.json"
    reservation = folder / "reserved.json"
    # This is a private decision lock. The board remains available while selecting.
    with task_lock(folder / "advice.lock"):
        if saved.exists():
            record = read(saved)
            require(record["choice"] in choices and
                    record["origin"] in ("selector", "policy", "fallback_local"), "advice_drift")
            return _hint(record["choice"], record["origin"])
        if reservation.exists():
            return _hint(default, "reserved")
        atomic(reservation, {"reserved": True})
        proposal = _hint(default)
        if select is not None:
            try:
                categories = dict(features, flags=features["flags"].copy())
                vote = select("continuation", "continuation", categories, choices.copy(), default)
                choice = vote["choice"]
                require(type(choice) is str and choice in choices, "unavailable_advice")
                proposal = _hint(choice, "selector")
            except Exception:
                # The host bounds the callback's runtime. Errors use the local policy.
                proposal = _hint(default, "fallback_local")
        atomic(saved, proposal)
        return proposal


def advise(board, key, select=None):
    """Offer one next step. A host-provided selector sees categories only."""
    plan = _plan(board, key)
    if isinstance(plan, str):
        return _hint(plan)
    decision, features, choices = plan
    try:
        result = _decide(board.root / ".continuation" / decision, features, choices, select)
    except (OSError, sqlite3.Error, ValueError, TypeError, KeyError):
        result = _hint(choices[0], "fallback_local")
    # The leader may have paused or dispatched another step during selection.
    if _plan(board, key) != plan:
        return _hint("hold")
    return result
