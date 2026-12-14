"""Requirement-aware Persistent queue over the existing durable board."""
import json
import time
from copy import deepcopy

from maf11.storage import require
from maf12.board import Board as BaseBoard, KEY, TERMINAL, fingerprint
from . import recovery, safe_io


class Board(BaseBoard):
    """The host supplies an immutable manifest and independently verified observations."""

    _lock = staticmethod(safe_io.task_lock)
    _write = staticmethod(safe_io.atomic)
    _read = staticmethod(safe_io.read)
    _merge_observation = staticmethod(recovery.reconcile)

    def __init__(self, root, owner, start, observe, *, authorize, requirements):
        require(isinstance(requirements, dict) and requirements and all(
            isinstance(k, str) and KEY.fullmatch(k) and isinstance(v, str) and v.strip()
            for k, v in requirements.items()), "invalid_requirements")
        self.requirements = dict(requirements)
        super().__init__(root, owner, start, observe, authorize=authorize)

    def _identity(self):
        return dict(super()._identity(), requirements_sha256=fingerprint(self.requirements))

    def dispatch(self, key, task, check, *, covers, after=(), outputs=(), profile="default",
                 corrects=None, independent=False):
        require(isinstance(covers, (list, tuple)) and covers
                and all(isinstance(k, str) and k in self.requirements for k in covers)
                and len(set(covers)) == len(covers), "invalid_coverage")
        require(isinstance(check, str) and check.strip(), "bad_assignment")
        if independent:
            require(independent is True and not outputs and not after and not corrects,
                    "independent_read_only")
        criteria = {k: self.requirements[k] for k in sorted(covers)}
        # The host must authorize the actual criteria, including their text.
        check += "\nRequirements " + json.dumps(criteria, ensure_ascii=False, sort_keys=True)
        return self._dispatch(key, task, check, after, outputs, profile, corrects, criteria,
                              independent=independent)

    def follow(self, key, seconds=None):
        from .wake import follow
        return follow(self, key, seconds)

    def advise(self, key, select=None):
        from .progress import advise
        return advise(self, key, select)

    def _reserve(self, state, row, spec):
        row["reserved_at"] = time.time()
        if spec.get("recovery_of"):
            saved = state["assignments"][spec["recovery_of"]]
            require(saved["inputs"] == spec["inputs"], "changed_recovery_inputs")
        for field in ("recovery_of", "independent"):
            if field in spec:
                row[field] = spec[field]
        # A private copy is committed with the reservation, before start() can run.
        # Neither status() nor the selector gets the full saved assignment.
        if not spec["outputs"] and not spec.get("recovery_of"):
            state.setdefault("assignments", {})[row["key"]] = deepcopy(spec)
        super()._reserve(state, row, spec)

    def _recovery_spec(self, state, row):
        require(row["state"] == "failed" and row.get("error") == "interrupted_readonly"
                and not row["outputs"] and row["revision"] == state["revision"]
                and not row.get("recovery_of"), "not_recoverable")
        recovery.confirm(row, self.observe(row["key"]), "recoverable")
        spec = state.get("assignments", {}).get(row["key"])
        require(spec and fingerprint(spec) == row["binding"] and not spec["outputs"]
                and spec["revision"] == state["revision"]
                and all(spec[k] == v for k, v in self.binding.items()), "changed_recovery_scope")
        return spec

    def recover(self, key):
        """One reauthorized read after a verified interruption, with a new identity."""
        require(isinstance(key, str) and KEY.fullmatch(key), "bad_recovery_key")
        with self._lock(self.lock):
            state = self._current()
            require(state["mode"] == "running", "controller_inactive")
            rows = {r["key"]: r for r in state["steps"]}
            prior = rows.get(key)
            require(prior and prior["revision"] == state["revision"]
                    and not prior.get("recovery_of"), "recovery_limit")
            existing = next((r for r in rows.values() if r.get("recovery_of") == key), None)
            if existing:
                return self._detail(existing)
            spec = self._recovery_spec(state, prior)
            newkey = "recover_" + prior["binding"][:24]
        # The saved check already contains the original, authorized requirements.
        # Admission revalidates the evidence after reacquiring the board lock.
        return self._dispatch(newkey, spec["task"], spec["check"], spec["after"], (),
                              spec["profile"], key, spec["criteria"], recovery_of=key,
                              independent=spec.get("independent", False))

    def _admit(self, state, rows, idea, spec):
        target = rows.get(spec["corrects"])
        if spec.get("recovery_of"):
            require(target and spec["key"] == "recover_" + target["binding"][:24],
                    "changed_recovery")
            saved = self._recovery_spec(state, target)
            require(all(saved.get(k) == spec.get(k) for k in
                        ("task", "check", "profile", "after", "outputs", "criteria", "independent")),
                    "changed_operation")
        else:
            require(not any(s["idea"] == idea for s in rows.values()), "duplicate_step")
            if target:
                require("recoverable" not in target and not target.get("recovery_of"),
                        "unsafe_correction")
        for old in rows.values():
            require(old["state"] in TERMINAL, "pending_or_unknown")
            if old["state"] == "unknown":
                require(spec.get("independent") and not old["outputs"]
                        and not set(old["covers"]).intersection(spec["criteria"]), "pending_or_unknown")
                recovery.confirm(old, self.observe(old["key"]), "quiescent")

    def _validate_detail(self, row, result):
        super()._validate_detail(row, result)
        require(bool(row.get("covers")) and row["covers"] == result.get("covers")
                and all(k in self.requirements for k in row["covers"]), "unverified_coverage")

    def _coverage(self, state, *, reopen):
        assigned = {k: [] for k in self.requirements}
        accepted = {k: [] for k in self.requirements}
        for row in state["steps"]:
            if row["revision"] != state["revision"]:
                continue
            if row["state"] == "accepted" and reopen:
                self._detail(row)
            for k in row["covers"]:
                require(k in assigned, "changed_requirements")
                assigned[k].append(row["key"])
                if row["state"] == "accepted":
                    accepted[k].append(row["key"])
        return dict(assigned=assigned, accepted=accepted,
                    missing=sorted(k for k in accepted if not accepted[k]))

    def status(self, key=None):
        state = super().status(key)
        if key is None:
            state["coverage"] = self._coverage(state, reopen=True)
        return state

    def _validate_finish(self, state):
        super()._validate_finish(state)
        require(not self._coverage(state, reopen=False)["missing"], "uncovered_requirements")
