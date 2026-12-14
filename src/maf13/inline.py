"""Collapse only the local, shared-input part of a short Ultra comparison."""
import re


OPERATIONS = {
    "compare": "Compare the supplied items on the same criteria.",
    "baseline": "Evaluate the first option.",
    "candidate": "Evaluate the other option on the same basis.",
    "calculate": "Compute the requested values from the original inputs.",
    "test": "Check a counterexample or edge case.",
    "reconcile": "Reconcile differences and state limitations.",
    "synthesize": "Give a combined answer.",
}
_ULTRA = re.compile(r"(?i)^\s*[/\$]?(?:ultra[ -]?cook|ультра[ -]?кук)\b")
_SEPARATE = re.compile(
    r"(?i)freehand|поэтапн|последовательно|пошагово|отдельн|сначала|затем|после этого|"
    r"потом|по результат|на основании|используя (?:вывод|итог)|после|следующ(?:ий|его) шаг|"
    r"based on|using (?:the )?(?:output|result)|next action|step.by.step|sequential|separate|\b(?:first|then|after|before|use the result)\b|"
    r"https?://|\b(?:файл\w*|вложени\w*|ссылк\w*|files?|attachments?|upload|write|publish|"
    r"создай|запиши|опубликуй|отправь)\b|[^\s.]+\.[a-zа-я]{1,10}\b|[/\\]\w+[/\\]"
)


def grouped(stages, goal, kind, domain, sources, prior, checks):
    # Keep the caller's verification and independent review, in order.
    if (kind != "review" or domain not in {"analysis", "rows", "arithmetic"}
            or sources or prior is not None or len(goal) > 600 or not _ULTRA.search(goal)
            or _SEPARATE.search(goal) or any(_SEPARATE.search(c) for c in checks)
            or len(set(stages)) != len(stages)
            or stages[-2] != "verify_recompute"
            or stages[-1] not in ("independent", "independent_plus")):
        return stages, ()
    operations = stages[:-2]
    split = operations[:1] == ("partition",) and operations[-1:] == ("join",)
    body = operations[1:-1] if split else operations
    if len(body) < 2 or not set(body) <= OPERATIONS.keys() or "compare" not in body:
        return stages, ()
    steps = ("partition", "compare", "join") if split else ("compare",)
    return steps + stages[-2:], body
