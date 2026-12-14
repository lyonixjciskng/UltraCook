"""A decision belongs to one stage, one project and one task family."""
from collections import Counter
import hashlib
import json
import re
from subprocess import TimeoutExpired

STEPS = frozenset("""partition draft extract answer baseline candidate reconcile reproduce
implement test prepare build reopen collect compare calculate patch render synthesize join
verify_logic verify_recompute verify_execution verify_inspect verify_grounding independent independent_plus""".split())
LABELS = {
    "freehand": "Minimal independent investigator. One isolated Linux shell, editable working notes and usage meter. Good for code, data and evidence exploration.",
    "guided": "One specialist with a relevant method and selected evidence. Good for direct text and concise synthesis.",
    "structured": "Explicit checklist and evidence fields, or mandatory host verification. Prefer for rigid formats and constrained stages.",
    "swarm": "Parallel independent specialists, branch review and targeted repair. Use for genuinely independent lines of work.",
}
GUIDE = ("Choose the execution mode for this exact step from the available options. "
         "Favor proven outcomes for the same kind of step. Avoid weak modes. "
         "Use freehand when exploring local data or code benefits from shell access, guided for simple text, "
         "structured for precision, swarm for independent branches. Prior is the result of the preceding step.")


def key(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def worker_checks(goal, checks, restricted):
    """The host keeps the full original contract. Only admitted checks reach a worker."""
    scoped=[]
    for check in reversed(checks):
        if not restricted(goal+" "+json.dumps([check,*scoped],ensure_ascii=False)):
            scoped.insert(0,check)
    return scoped


class Book:
    def __init__(self, store, scope, shape):
        self.store, self.scope, self.shape = store, scope, list(shape)

    def family(self, stage):
        return key(["maf12/modes/1", self.scope, *self.shape[:2], stage])

    def stats(self, stage, options):
        events = self.store.events(self.family(stage))
        scores = {}
        for mode in options:
            data = Counter(e["outcome"] for e in events if e["mode"] == mode)
            n = sum(data.values())
            score = (1 + data["accepted"] + .5 * data["reworked"]) / (2 + n)
            band = ("new" if not n else "limited" if n < 3 else "proven" if score >= .7
                    else "weak" if score < .42 else "mixed")
            scores[mode] = dict(n=n, score=score, band=band)
        return scores

    def default(self, stage, options, fallback):
        stats = self.stats(stage, options)
        best = max(options, key=lambda mode: stats[mode]["score"])
        if stats[best]["band"] == "proven" or stats[fallback]["band"] == "weak":
            return best
        return fallback

    def record(self, case, stage, mode, outcome, witness):
        if not case or not re.fullmatch(r"[a-f0-9]{64}", witness):
            raise ValueError("invalid_assessment")
        if mode not in LABELS or stage not in STEPS or outcome not in ("accepted","reworked","rejected"):
            raise ValueError("unassessed_mode")
        family = self.family(stage)
        return self.store.append(key([family,case]), family,
                                 dict(mode=mode, outcome=outcome, witness=witness))


def offers(stage, *, private, parallel, shell):
    if stage not in STEPS:
        raise ValueError("unknown_stage")
    if private or stage.startswith("independent") or stage in ("partition","join"):
        return ["structured"]
    result = ["guided","structured"]
    if shell and not stage.startswith("verify_") and stage not in ("answer","synthesize","reconcile","render"):
        result.append("freehand")
    if parallel and not stage.startswith("verify_"):
        result.append("swarm")
    return result


def run(stages, choose, execute):
    if not stages or len(set(stages)) != len(stages) or not set(stages) <= STEPS:
        raise ValueError("invalid_sequence")
    rows = []
    previous = None
    for index, stage in enumerate(stages):
        name = f"step_{index}"
        vote = choose(name, stage, previous)
        mode = vote["choice"]
        if mode not in LABELS or mode not in vote.get("options", LABELS):
            raise ValueError("mode_not_admitted")
        row = dict(key=name, stage=stage, mode=mode, vote=vote, state="reserved")
        rows.append(row)
        try:
            result = execute(name, stage, mode, previous)
            row.update(state="returned", result=result)
            previous = result
            if result.get("gap"):
                break
        except (ValueError, KeyError, TypeError, OSError, RuntimeError, TimeoutExpired) as error:
            code=str(error)
            reason=code if len(code)<70 and code.isascii() and code.isidentifier() and isinstance(error,ValueError) else type(error).__name__
            row.update(state="unconfirmed", error=reason)
            break
    return rows
