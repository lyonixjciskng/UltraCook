"""Bind source mentions to their stated folders without touching the filesystem."""
from pathlib import PurePath, PureWindowsPath
import re
from urllib.parse import unquote


_TYPES = frozenset("""
    py rs js ts jsx tsx go ps1 css sql c cpp cs php sh kt vue java
    md txt csv json html htm xml svg tsv yml yaml toml ini srt ics rtf vtt obj drawio
    pdf xlsx xlsm docx pptx odt ods epub fb2 jpg jpeg png webp gif heic tiff psd
    mp3 wav flac aac ogg m4a mp4 mov m4v webm mkv avi stl step 3mf blend glb fbx
    dxf scad stp gcode 7z zip
""".split())
_SUFFIX = r"\.(?:" + "|".join(sorted(_TYPES)) + r")(?![\w/\\]|\.\w)"
_START = r"(?<![\w./:\\-])"
_REFERENCE = re.compile(
    r"\[[^\]\r\n]*\]\((?:<(?P<angle>[^>\r\n]+)>|(?P<link>[^\s<>()]+))\)"
    r"|(?P<url>(?:https?://|www\.)[^\s<>]+)"
    r"|[\x60«\x22“<](?P<quoted>[^\r\n\x60»\x22”<>]{1,1024})[\x60»\x22”>]"
    r"|(?P<path>" + _START + r"(?:file:/{2,3}(?:[a-z]:/)?|[a-z]:[\\/]|[\\/]{1,2}|~[\\/]|[\w.+%&-]+[\\/])"
    r"[^,\r\n;()<>«»\x22\x60|:*?]{0,1024}?(?:" + _SUFFIX + r"|(?=[ \t]*\()))"
    r"|(?:\b(?:в +)?(?:папк[аеу]|каталог[ае]?|директори[яи]|folder|directory) +)"
    r"(?P<folder>[\w .+%№-]{1,240}?)(?=[ \t]*\()"
    r"|(?P<file>" + _START + r"[\w+%.-]+" + _SUFFIX + r")",
    re.I,
)
_SAME = re.compile(r"\b(?:там\s+же|в\s+(?:э?той\s+же\s+папке|э?том\s+же\s+каталоге)|"
                   r"in\s+the\s+same\s+(?:folder|directory))\b", re.I)
_BREAK = re.compile(
    r"[.!?;]\s|\n\s*\n|\b(?:прочитай|открой|изучи|по файлу|из файла|в файле|по данным|посчитай|"
    r"суммируй|проверь|создай|сохрани|сделай|запиши|добавь|исправь|обнови|измени|переименуй|внеси|"
    r"подготовь|сгенерируй|напиши|подправь|собери|выгрузи|выведи|поправь|перенеси|экспортируй|"
    r"сконвертируй|оформи|заполни|отредактируй|вставь|собрать|создать|нужен|нужна|создайте|"
    r"сохраните|запишите|перепиши|доработай|read|open|from|sum|review|verify|create|generate|save|"
    r"write|update|edit|fix|change|make|export|convert)\b", re.I,
)
_PRIVATE = re.compile(
    r"(?:^|[/._-])(?:env|cred(?:entials)?|secret\w*|private|passw\w*|auth|tokens?|cookies?|"
    r"keyring|keys?|id_rsa|wallet|seed|config|settings|sessions?|logs?|transcripts?|vault|backups?|"
    r"парол\w*|секрет\w*|токен\w*|personal|passport|restricted|confidential|приватн\w*|паспорт\w*)(?:$|[/._-])",
    re.I,
)


def _relative(root, path):
    if path.anchor and not path.is_absolute():
        return None
    if path.is_absolute():
        if not path.is_relative_to(root):
            return None
        path = path.relative_to(root)
    name = path.as_posix()
    if (len(name) > 240 or len(path.parts) > 12 or _PRIVATE.search(name)
            or re.search(r"[\x00-\x1f<>|?*:\x22]|%[\da-fA-F]{2}", name)):
        return None
    if any(part.startswith(".") or part.endswith((" ", ".")) or PureWindowsPath(part).is_reserved()
           or part.lower() in {"~", "node_modules", "appdata", "__pycache__", "target", "venv"}
           for part in path.parts):
        return None
    return name


def bind_sources(text: str, root) -> dict:
    """Return up to 16 local names and gap counts, in mention order.

    The host supplies an absolute workspace and authorizes actual reads separately.
    Names are lexical candidates, including missing files. Never look for a substitute.
    """
    root = PurePath(root)
    if not root.is_absolute() or ".." in root.parts:
        raise ValueError("invalid_source_root")
    names = {}
    parents = set()
    group = None
    last = outside = ambiguous = 0
    for token in _REFERENCE.finditer(text):
        raw = token[token.lastgroup]
        remote = token.lastgroup == "url" or ("://" in raw and not raw.lower().startswith("file://"))
        value = unquote(raw).split("#", 1)[0].replace("\\", "/")
        path = PurePath(re.sub(r":\d+(?::\d+)?$", "", value))
        folder = path.suffix.lower()[1:] not in _TYPES
        if folder and not remote and not re.match(r"[ \t]*\(", text[token.end():]):
            continue
        gap = text[last:token.start()]
        last = token.end()
        if group and group[0] == "folder" and ")" in gap:
            group = None
        if _SAME.search(gap):
            # Keep rejected parents too. Dropping them could silently select a local file.
            base = next(iter(parents)) if len(parents) == 1 else None
            group = ("same", base)
        elif _BREAK.search(gap):
            if group and group[0] == "same":
                group = None
            parents.clear()
        if remote:
            # A following "same folder" cannot safely reuse a previous local base.
            parents.add(None)
            continue
        if folder:
            group = ("folder", path)
            parents = {path}
            continue
        if group and not path.anchor:
            base = group[1]
            if base is None:
                ambiguous += 1
                continue
            path = base / path
        elif not group:
            parents.add(path.parent)
        name = _relative(root, path)
        if name is None:
            outside += 1
        else:
            names.setdefault(name.casefold(), name)
    return dict(names=list(names.values())[:16], outside=outside, ambiguous=ambiguous,
                excess=max(0, len(names) - 16))
