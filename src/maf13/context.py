"""Bounded views over immutable, host-approved UTF-8 strings. No file or network access."""
from dataclasses import dataclass
import hashlib
import json
import re

LIMIT = 16_000
ANCHOR = re.compile(r"^\s*\*{0,2}[A-Z]{1,6}:\d+")


@dataclass(frozen=True, repr=False)
class _Plan:
    sources: tuple
    checks: tuple


def prepare(sources, checks):
    """Only call with data the host has authorized for this worker pool."""
    if (not isinstance(sources, dict) or not isinstance(checks, (list, tuple)) or not checks
            or any(not isinstance(v, str) or not v.strip() for v in checks)
            or any(not isinstance(k, str) or not k or not isinstance(v, str) for k,v in sources.items())):
        raise ValueError("invalid_context")
    return _Plan(tuple(sources.items()), tuple(checks))


def _read(plan):
    manifest, readable = [], []
    for n,(name,text) in enumerate(plan.sources,1):
        data = text.encode("utf-8")
        entry = dict(id=f"S{n}", bytes=len(data), sha256=hashlib.sha256(data).hexdigest(),
                     status="deferred", shown=[], omitted=[])
        manifest.append(entry)
        if len(data) > 12000 or not text.strip():
            entry["status"] = "oversize" if len(data) > 12000 else "empty"
            continue
        lines = text.splitlines()
        entry.update(lines=len(lines), omitted=[[1, len(lines)]])
        marks = [i for i,line in enumerate(lines,1) if ANCHOR.match(line)]
        numbered = [f"{i}: {line}" for i,line in enumerate(lines,1)]
        readable.append((name, entry, numbered, marks))
    return manifest, readable


# Role takes precedence over stage. Preserve scope order on ties.
_FOCUS = {
    "test": r"test|spec|check|assert|провер|тест|ошиб|гранич",
    "implementation": r"implement|patch|code|реализ|правк|код|\.(" + "|".join(("py","rs","go","js","ts","java","cpp","c","h")) + r")$",
    "logic": r"\.([ct]sv|sql|json)$|data|sum|total|итог|сумм|вычисл|данн",
    "sources": r"\.(md|txt|xml)$|source|evidence|ref|источ|цитат|факт",
    "visual": r"\.(css|svg|html|vue|tsx)$|design|layout|image|дизайн|вид|макет",
    "structure": r"\.(md|txt)$|draft|outline|структур|текст|формат",
}
_STAGE = {"extract": "sources", "collect": "sources", "verify_grounding": "sources",
          "implement": "implementation", "patch": "implementation", "build": "implementation",
          "calculate": "logic", "compare": "logic", "verify_recompute": "logic", "verify_logic": "logic",
          "reproduce": "test", "verify_execution": "test", "verify_inspect": "test", "quality": "test",
          "render": "visual", "prepare": "structure", "draft": "structure", "synthesize": "structure"}


def _rank(text, role, stage):
    return tuple(not re.search(_FOCUS[key], text, re.I) for value in (role, stage)
                 if (key := _STAGE.get(value, value)) in _FOCUS)


def _size(value):
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode())


def _packet(sources, indexes, checks):
    return dict(sources=sources, source_coverage=indexes, checks=checks)


def _index(entry, marks, start, end):
    return dict(id=entry["id"], lines=entry["lines"], bytes=entry["bytes"], shown=[[start + 1, end]],
                marked=[n for n in marks if start < n <= end][:60])


def _check_budget(files):
    # Leave room for a numbered 12k line. With smaller files use all spare space.
    budget = LIMIT - _size(_packet({}, [], [])) + 2
    for i, (_, entry, lines, marks) in enumerate(files):
        budget -= (_size(entry["id"]) + 1 + _size("\n".join(lines))
                   + _size(_index(entry, marks, 0, len(lines))) + (2 if i else 0))
        if budget <= 3700:
            return 3700
    return budget


def _check_pages(checks, budget, role, stage):
    pages = [[]]
    blocked = []
    used = 2
    for n in sorted(range(1, len(checks) + 1), key=lambda i: _rank(checks[i - 1], role, stage)):
        text = checks[n - 1]
        size = _size(text)
        if size + 2 > budget or not text.strip():
            blocked.append(n)
            continue
        if used + size + bool(pages[-1]) > budget:
            pages.append([])
            used = 2
        used += size + bool(pages[-1])
        pages[-1].append(n)
    return pages, sorted(blocked)


def _source_pages(files, checks):
    """Fit whole numbered lines. Measure actual compact UTF-8 JSON, including indexes."""
    pages = []
    sources, indexes = {}, []
    for _, entry, lines, marks in files:
        key = entry["id"]
        start = 0
        while start < len(lines):
            def window(end):
                index = _index(entry, marks, start, end)
                return {**sources, key: "\n".join(lines[start:end])}, [*indexes, index]

            end, high = start, len(lines)
            while end < high:
                middle = (end + high + 1) // 2
                if _size(_packet(*window(middle), checks)) <= LIMIT:
                    end = middle
                else:
                    high = middle - 1
            if end > start:
                sources, indexes = window(end)
                start = end
            elif not sources:
                # Even alone the escaped line exceeds the window. Keep its number for the host.
                entry.setdefault("oversize_lines", []).append(start + 1)
                start += 1
            if start < len(lines) and sources:
                pages.append((sources, indexes))
                sources, indexes = {}, []
    if sources or not pages:
        pages.append((sources, indexes))
    return pages


def view(plan, stage, index, role="lead"):
    """Only sources, checks and local_index are worker candidates. Coverage describes selection, not delivery."""
    if type(index) is not int or index < 0:
        raise ValueError("invalid_context_index")
    manifest, files = _read(plan)
    files.sort(key=lambda item: _rank(item[0], role, stage))
    check_pages, blocked = _check_pages(plan.checks, _check_budget(files), role, stage)
    numbers = sorted(check_pages[index % len(check_pages)])
    checks = [plan.checks[n - 1] for n in numbers]
    # A shorter criteria page must not move the next file boundary past unread lines.
    widest = max(([plan.checks[n - 1] for n in page] for page in check_pages), key=_size)
    pages = _source_pages(files, widest)
    sources, indexes = pages[index % len(pages)]
    for item in indexes:
        entry = manifest[int(item["id"][1:]) - 1]
        low, high = item["shown"][0]
        gaps = [[a, b] for a, b in ((1, low - 1), (high + 1, entry["lines"])) if a <= b]
        entry.update(status="partial" if gaps else "full", shown=[[low, high]], omitted=gaps)
    omitted = [i for i in range(1, len(plan.checks) + 1) if i not in numbers]
    coverage = dict(sources=manifest, checks=numbers, omitted_checks=omitted, blocked_checks=blocked,
                    source_pages=len(pages), check_pages=len(check_pages), bytes=_size(_packet(sources, indexes, checks)),
                    needs_lead=bool(omitted or any(entry["status"] != "full" for entry in manifest)))
    return dict(sources=sources, checks=checks, local_index=indexes, coverage=coverage)
