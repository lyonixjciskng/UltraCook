"""Lead-only practice hints. Never create a goal or send a skill to a selector."""
from hashlib import sha256
from pathlib import Path
import re

from maf11.criteria import acceptance_checks

__all__ = ["acceptance_checks", "guidance"]

_REQUEST = re.compile(
    r"^(?:сделай|создай|собери|разработай|сверстай|реализуй|переделай|"
    r"build|create|design|redesign|implement)\b", re.I)
_UI = re.compile(
    r"\b(?:сайт|лендинг|дашборд|интерфейс|(?:веб[- ]?)?приложение|страницу|"
    r"website|dashboard|landing page|web app|ui)\b", re.I)
_REDESIGN = re.compile(
    r"^(?:(?:сделай|подготовь|реализуй|проведи) (?:полный )?редизайн|"
    r"redesign|обнови дизайн|переделай дизайн)\b", re.I)
_EXCLUDE = re.compile(
    r"\b(?:промпт\w*|промт\w*|тз|техзадани\w*|план|аудит\w*|оцени|объясни|сравни|"
    r"только текст|вместо дизайна|без редизайна|не меняй дизайн|не трогай дизайн|"
    r"review|audit|explain|prompt|copy only|no redesign|plan|specification)\b", re.I)
_EXACT = re.compile(
    r"\b(?:не\s+(?:создавай|делай|переделывай|реализуй)|не нужен редизайн|не надо|"
    r"(?:do not|don't) (?:redesign|build|create)|just fix|точечно|исправь|поправь|"
    r"измени только|только кнопку|поменяй|исправить)\b", re.I)
_GOAL = re.compile(
    r"^(?:(?:(?:примени|используй|use)\s+)?\$define-goal\b|(?:помоги\s+)?"
    r"(?:сформулируй|сформулировать|уточни|определи|поставь|задать|создай)\s+"
    r"(?:измеримую\s+)?цель\b|(?:help me )?(?:set|define|refine|create) "
    r"(?:a |the )?(?:measurable )?goal\b)", re.I)
_BEHAVIOR = re.compile(
    r"\b(?:cli|api|интерфейс\w*|команд\w*|экспорт\w*|форм[аеуы]|кнопк\w*|"
    r"фильтр\w*|dashboard|ui|export|form|filter|button)\b", re.I)


def _request(line):
    if _GOAL.search(line):
        if not re.search(r"(?i)\$define-goal\s+(?:help|справка)\b|"
                         r"(?:не используй|do not use|don't use).*\$define-goal\b", line):
            return "define-goal"
    elif not _EXCLUDE.search(line) and not _EXACT.search(line) and not line.endswith("?"):
        if _REDESIGN.search(line) or (_REQUEST.search(line) and _UI.search(line[:100])):
            return "ultracook-ui"
    return None


def _available(name, skills_root, pins):
    """Require both bytestrings to match independently trusted, host-supplied pins."""
    if not name or not skills_root or not pins:
        return False
    try:
        root = Path(skills_root) / name
        if not root.is_absolute():
            return False
        for suffix, key in (("SKILL.md", name), ("agents/openai.yaml", name + "-policy")):
            path = root / suffix
            if path.resolve(strict=True) != path or not path.is_file() or path.stat().st_size > 16384:
                return False
            content = path.read_bytes()
            if not content.strip() or sha256(content).hexdigest() != pins[key]:
                return False
        # A pinned skill can still opt out of implicit suggestions.
        return not re.search(rb"(?i)allow_implicit_invocation['\"]?\s*:\s*['\"]?false\b", content)
    except (OSError, KeyError, TypeError, ValueError, RuntimeError):
        return False


def guidance(text, kind, skills_root=None, pins=None):
    """Return local hints only. Host permission and explicit goal creation remain separate."""
    text = text.replace("’", "'")
    lines = text.strip().splitlines()
    line = re.sub(r"(?i)^[/\$]?ultracook\b[\s,.:!]*", "", lines[0]) if lines else ""
    line = re.sub(r"(?i)^(?:пожалуйста|please),?\s+", "", line)
    if line.startswith((">", '"', "«", "`", "~~~")):
        line = ""
    candidate = _request(line)
    if candidate == "ultracook-ui" and (_EXACT.search(text) or re.search(
            r"(?i)\b(?:без редизайна|не меняй дизайн|не трогай дизайн|no redesign|copy only)\b", text)):
        candidate = None
    if candidate and re.search(r"(?i)(?:не используй|do not use|don't use)[^\n]*" +
                               re.escape(candidate) + r"\b", text):
        candidate = None
    skill = candidate if _available(candidate, skills_root, pins) else None
    verify = (skill == "ultracook-ui" or
              (kind == "implementation" and candidate != "define-goal" and not _EXCLUDE.search(line)
               and (_BEHAVIOR.search(line) or _UI.search(line))))
    return {"skill": skill, "verify_behavior": bool(verify)}
