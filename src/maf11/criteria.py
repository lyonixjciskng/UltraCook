"""Read explicit acceptance lists from the user's request, never from worker replies."""
import re


_HEADER = re.compile(
    r"^(?:#{1,6}\s+)?(?:\*\*)?(?:при[её]мка|критери(?:й|и)(?:\s+при[её]мки)?|проверк[аи]|"
    r"acceptance(?:\s+criteri(?:a|on))?|checks?|definition of done)(?:\*\*)?"
    r"[ \t]*(?::(?:\*\*)?[ \t]*(?P<value>.*))?$", re.I)
_ITEM = re.compile(r"^(?:(?:[-+*•]|\d{1,3}[.)])\s+(?:\[[ xX]\]\s+)?|\[[ xX]\]\s+)(.+)$")
_FENCE = re.compile(r"^(`{3,}|~{3,})")


def acceptance_checks(text, checks):
    """Keep host checks in order. Never silently omit or split an oversized new check."""
    if (not isinstance(text, str) or not isinstance(checks, (tuple, list))
            or any(not isinstance(c, str) or not c.strip() for c in checks)):
        raise ValueError("invalid_context")
    result = list(checks)
    extracted = set()
    current = []
    reading = False
    fence = None
    indent = 0

    def flush():
        if current:
            value = " ".join(current)
            current.clear()
            if value and value not in extracted:
                if len(value) > 900 or len(extracted) == 69:
                    raise ValueError("acceptance_limit")
                extracted.add(value)
                if value not in result:
                    result.append(value)

    for raw in text.splitlines():
        line = raw.strip()
        if fence:
            if len(line) >= len(fence) and not line.strip(fence[0]):
                fence = None
            continue
        opening = _FENCE.match(line)
        if opening:
            fence = opening[1]
            continue
        if not line:
            continue
        spaces = len(raw[:len(raw)-len(raw.lstrip())].expandtabs(4))
        heading = _HEADER.fullmatch(line)
        if heading:
            flush()
            reading = True
            if heading["value"]:
                current.append(heading["value"].strip())
                indent = spaces
            continue
        if not reading:
            continue
        item = _ITEM.fullmatch(line)
        if item:
            if not current or spaces <= indent:
                flush()
                indent = spaces
            current.append(item[1].strip())
        elif current and spaces > indent and not line.startswith(("#", ">")):
            current.append(line)
        else:
            flush()
            reading = False
    flush()
    return result
