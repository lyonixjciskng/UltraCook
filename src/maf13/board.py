"""Requirement-aware Persistent queue over the existing durable board."""
import json

from maf11.storage import require
from maf12.board import Board as BaseBoard, KEY, fingerprint


class Board(BaseBoard):
    """The host supplies an immutable manifest and independently verified observations."""

    def __init__(self, root, owner, start, observe, *, authorize, requirements):
        require(isinstance(requirements, dict) and requirements and all(
            isinstance(k, str) and KEY.fullmatch(k) and isinstance(v, str) and v.strip()
            for k, v in requirements.items()), "invalid_requirements")
        self.requirements = dict(requirements)
        super().__init__(root, owner, start, observe, authorize=authorize)

    def _identity(self):
        return dict(super()._identity(), requirements_sha256=fingerprint(self.requirements))

    def dispatch(self, key, task, check, *, covers, after=(), outputs=(), profile="default", corrects=None):
        require(isinstance(covers, (list, tuple)) and covers
                and all(isinstance(k, str) and k in self.requirements for k in covers)
                and len(set(covers)) == len(covers), "invalid_coverage")
        require(isinstance(check, str) and check.strip(), "bad_assignment")
        criteria = {k: self.requirements[k] for k in sorted(covers)}
        # The host must authorize the actual criteria, including their text.
        check += "\nRequirements " + json.dumps(criteria, ensure_ascii=False, sort_keys=True)
        return self._dispatch(key, task, check, after, outputs, profile, corrects, criteria)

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
