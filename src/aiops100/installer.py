"""Install bundled text with preflight, explicit replacement and local backups."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from .validation import COMMON, LANGUAGES, RESOURCES, read_json, safe_path

BEGIN = b"<!-- AIOPS-100 BEGIN -->"
END = b"<!-- AIOPS-100 END -->"


@dataclass(frozen=True)
class Change:
    path: Path
    relative: Path
    action: str
    old: bytes | None
    new: bytes


def bundle_files(lang: str, global_only: bool = False) -> dict[Path, bytes]:
    if lang not in LANGUAGES:
        raise ValueError(f"unsupported language: {lang}")
    base = RESOURCES / lang
    files = {Path("AGENTS.md"): (base / ("global.md" if global_only else "project.md")).read_bytes()}
    if global_only:
        return files
    for directory in (".aiops", ".agents"):
        for p in sorted((base / directory).rglob("*")):
            if p.is_file() and p.suffix in (".md", ".json"):
                files[p.relative_to(base)] = p.read_bytes()
    files[Path(".aiops/catalog.json")] = (COMMON / "catalog.json").read_bytes()
    for p in sorted(COMMON.glob("*.schema.json")):
        files[Path(".aiops/schemas") / p.name] = p.read_bytes()
    return files


def _merge(old: bytes | None, new: bytes) -> bytes:
    # Validate UTF-8 but preserve every byte outside the managed block.
    old = old or b""
    old.decode("utf-8")
    block = BEGIN + b"\n\n" + new.rstrip(b"\r\n") + b"\n\n" + END
    starts, ends = old.count(BEGIN), old.count(END)
    if starts == ends == 0:
        if not old:
            return block + b"\n"
        separator = b"\n" if old.endswith(b"\n") else b"\n\n"
        return old + separator + block + b"\n"
    if starts != 1 or ends != 1 or old.index(BEGIN) > old.index(END):
        raise ValueError("malformed or duplicate AIOPS managed block in AGENTS.md")
    start, end = old.index(BEGIN), old.index(END) + len(END)
    return old[:start] + block + old[end:]


def plan_install(root: Path, lang: str, *, global_only: bool = False, replace: bool = False, merge: bool = False) -> list[Change]:
    if replace and merge:
        raise ValueError("--replace and --merge are mutually exclusive")
    if root.is_symlink() or (hasattr(root, "is_junction") and root.is_junction()):
        raise ValueError(f"refusing symlink/junction target: {root}")
    if root.exists() and not root.is_dir():
        raise ValueError(f"target is not a directory: {root}")
    override = safe_path(root, "AGENTS.override.md")
    if override.exists():
        raise ValueError(f"AGENTS.override.md takes precedence; reconcile manually: {override}")
    if not global_only:
        # Never write an incomplete or structurally invalid bundle.
        from .validation import validate_project
        errors = validate_project(RESOURCES / lang, bundled=True)
        if errors:
            raise ValueError("invalid bundled resources: " + "; ".join(errors))
    changes: list[Change] = []
    conflicts: list[str] = []
    for rel, new in sorted(bundle_files(lang, global_only).items(), key=lambda item: item[0].as_posix()):
        path = safe_path(root, rel)
        for parent in path.parents:
            if parent == root.parent:
                break
            if parent.exists() and not parent.is_dir():
                raise ValueError(f"parent is not a directory: {parent}")
        if path.exists() and not path.is_file():
            raise ValueError(f"destination is not a regular file: {path}")
        old = path.read_bytes() if path.exists() else None
        if merge and rel == Path("AGENTS.md"):
            new = _merge(old, new)
        if old == new:
            action = "KEEP"
        elif old is None:
            action = "CREATE"
        elif replace or (merge and rel == Path("AGENTS.md")):
            action = "REPLACE" if replace else "MERGE"
        else:
            conflicts.append(rel.as_posix())
            action = "CONFLICT"
        changes.append(Change(path, rel, action, old, new))
    if conflicts:
        raise ValueError("existing different files; no changes made. Use --merge for AGENTS.md only, or review --replace:\n  " + "\n  ".join(conflicts))
    return changes


def _atomic_replace(path: Path, data: bytes) -> None:
    # Same directory, so os.replace is atomic per file on supported filesystems.
    fd, temp_name = tempfile.mkstemp(prefix=".aiops-tmp-", dir=path.parent)
    tmp = Path(temp_name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        if path.exists():
            shutil.copymode(path, tmp)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def apply_install(root: Path, changes: list[Change], *, record_rollback: bool = False) -> tuple[int, Path | None]:
    todo = [c for c in changes if c.action != "KEEP"]
    if not todo:
        return 0, None
    # Check for drift before any writes. This is not a lock against hostile concurrent changes.
    for c in todo:
        path = safe_path(root, c.relative)
        current = path.read_bytes() if path.exists() else None
        if current != c.old:
            raise ValueError(f"destination changed after planning: {c.relative}")
    replaced = [c for c in todo if c.old is not None]
    backup = None
    if replaced or record_rollback:
        tag = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:8]
        backup = safe_path(root, Path(".aiops-backups") / tag)
        backup.mkdir(parents=True, exist_ok=False)
        for c in replaced:
            p = safe_path(backup, c.relative)
            p.parent.mkdir(parents=True, exist_ok=True)
            with p.open("xb") as f:
                f.write(c.old)  # type: ignore[arg-type]
        manifest = {"schema": "aiops-install-recovery/1", "target": str(root.resolve()),
                    "files": [{"path": c.relative.as_posix(), "before": _hash(c.old), "after": _hash(c.new)} for c in todo]}
        with (backup / ".rollback.json").open("xb") as file:
            file.write(json.dumps(manifest, sort_keys=True).encode("utf-8"))
            file.flush()
            os.fsync(file.fileno())
    done = 0
    try:
        for c in todo:
            path = safe_path(root, c.relative)
            current = path.read_bytes() if path.exists() else None
            if current != c.old:
                raise ValueError(f"destination changed during installation: {c.relative}")
            path.parent.mkdir(parents=True, exist_ok=True)
            if c.old is None:
                # Exclusive create: never overwrite a newly created file.
                with path.open("xb") as f:
                    f.write(c.new)
            else:
                _atomic_replace(path, c.new)
            done += 1
    except (OSError, ValueError) as exc:
        raise ValueError(f"installation interrupted after {done}/{len(todo)} file writes; inspect target. Backup: {backup or 'none'}. Cause: {exc}") from exc
    return done, backup


def _hash(value: bytes | None) -> str | None:
    return None if value is None else hashlib.sha256(value).hexdigest()


@dataclass(frozen=True)
class Restore:
    relative: Path
    current: bytes | None
    original: bytes | None


def plan_rollback(root: Path, backup: Path) -> list[Restore]:
    if not re.fullmatch(r"[0-9]{8}T[0-9]{6}Z-[a-f0-9]{8}", backup.name):
        raise ValueError("use the exact backup name printed by init")
    allowed = safe_path(root, Path(".aiops-backups") / backup.name)
    if backup != allowed:
        raise ValueError("backup not scoped to this project")
    row = read_json(safe_path(backup, ".rollback.json"))
    if not isinstance(row, dict) or set(row) != {"schema", "target", "files"} or row["schema"] != "aiops-install-recovery/1" or row["target"] != str(root.resolve()):
        raise ValueError("rollback manifest does not bind this project")
    paths = {p.as_posix() for lang in LANGUAGES for p in bundle_files(lang)}
    seen = set()
    restore = []
    if not isinstance(row["files"], list) or not 1 <= len(row["files"]) <= len(paths):
        raise ValueError("invalid number of rollback files")
    for item in row["files"]:
        if (not isinstance(item, dict) or set(item) != {"path", "before", "after"} or
                item["path"] not in paths or item["path"] in seen or
                not isinstance(item["after"], str) or not re.fullmatch(r"[a-f0-9]{64}", item["after"]) or
                (item["before"] is not None and
                 (not isinstance(item["before"], str) or not re.fullmatch(r"[a-f0-9]{64}", item["before"])))):
            raise ValueError("invalid, duplicate or unowned rollback record")
        seen.add(item["path"])
        relative = Path(item["path"])
        dest = safe_path(root, relative)
        original = None if item["before"] is None else safe_path(backup, relative).read_bytes()
        if _hash(original) != item["before"]:
            raise ValueError(f"rollback backup bytes changed: {relative}")
        current = dest.read_bytes() if dest.exists() else None
        if _hash(current) not in (item["after"], item["before"]):
            raise ValueError(f"refusing rollback; intervening change: {relative}")
        if current != original:
            restore.append(Restore(relative, current, original))
    return restore


def apply_rollback(root: Path, restore: list[Restore]) -> int:
    def current(path: Path) -> bytes | None:
        return path.read_bytes() if path.exists() else None
    for row in restore:
        if current(safe_path(root, row.relative)) != row.current:
            raise ValueError(f"destination changed after rollback planning: {row.relative}")
    for row in restore:
        path = safe_path(root, row.relative)
        if current(path) != row.current:
            raise ValueError(f"destination changed during rollback: {row.relative}")
        if row.original is None:
            path.unlink()
        else:
            _atomic_replace(path, row.original)
    return len(restore)
