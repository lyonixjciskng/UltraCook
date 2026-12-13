"""Structural validation; deliberately not a claim of agent compliance."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

RESOURCES = Path(__file__).resolve().parent / "resources"
COMMON = RESOURCES / "common"
LANGUAGES = ("en", "ru")
KINDS = {"SOP": "sop", "QRH": "qrh", "CHK": "checklists"}
HEADINGS = {
    "SOP": ("Applicability", "Objective", "Preconditions", "Procedure", "Decision gates", "Recovery", "Exit criteria", "Evidence"),
    "QRH": ("Applicability", "Immediate actions", "Procedure", "Exit criteria", "Evidence"),
    "CHK": ("Applicability", "Mode", "Checks", "Exit criteria"),
}


def read_json(path: Path) -> Any:
    def no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        obj = {}
        for key, val in pairs:
            if key in obj:
                raise ValueError(f"duplicate JSON key: {key}")
            obj[key] = val
        return obj

    def reject_constant(value: str) -> Any:
        raise ValueError(f"invalid JSON constant: {value}")

    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=no_duplicates, parse_constant=reject_constant)


def _versioned_schema(name: str, *, legacy=False) -> dict:
    schema = read_json(COMMON / f"{name}.schema.json")
    if legacy and name == "report":
        schema["allOf"][0]["then"]["properties"]["checks"].pop("contains")
    if legacy and name == "catalog":
        schema["properties"]["version"] = {"const": "1.0.0"}
    return schema


def schema_errors(value: Any, name: str, label: str, *, legacy=False) -> list[str]:
    schema = _versioned_schema(name, legacy=legacy)
    Draft202012Validator.check_schema(schema)
    errors = []
    for error in Draft202012Validator(schema).iter_errors(value):
        loc = "/".join(str(x) for x in error.absolute_path)
        errors.append(f"{label}{'/' + loc if loc else ''}: {error.message}")
    return sorted(errors)


def load_catalog() -> dict:
    return read_json(COMMON / "catalog.json")


def rule_errors(value: Any, valid_qrh: set[str] | None = None) -> list[str]:
    if isinstance(value, dict):
        value = [value]
    if not isinstance(value, list) or not value:
        return ["rules: expected an instruction object or a nonempty array"]
    if valid_qrh is None:
        valid_qrh = {m["id"] for m in load_catalog()["modules"] if m["kind"] == "QRH"}
    errors: list[str] = []
    seen: set[str] = set()
    for i, item in enumerate(value):
        problems = schema_errors(item, "instruction", f"rules[{i}]")
        errors.extend(problems)
        if problems:
            continue
        ident = item["id"]
        if ident in seen:
            errors.append(f"duplicate rule ID: {ident}")
        seen.add(ident)
        for ref in item.get("recovery", []):
            if ref not in valid_qrh:
                errors.append(f"{ident}: unknown recovery reference {ref}")
        for key in ("title", "trigger", "action", "verify", "on_failure"):
            if not item[key].strip():
                errors.append(f"{ident}: blank {key}")
    return errors


def report_errors(value: Any, *, legacy_shape=False) -> list[str]:
    errors = schema_errors(value, "report", "report", legacy=legacy_shape)
    if errors:
        return errors
    for key in ("criteria", "checks"):
        field = "criterion" if key == "criteria" else "name"
        seen: set[str] = set()
        for item in value[key]:
            label = item[field].strip()
            if not label or not item["evidence"].strip():
                errors.append(f"{key}: blank name or evidence")
            if label in seen:
                errors.append(f"{key}: duplicate entry {label!r}")
            seen.add(label)
    return errors


def safe_path(root: Path, relative: str | Path) -> Path:
    """Reject traversal and symlinks inside the supplied target root."""
    rel = Path(relative)
    if rel.is_absolute() or rel.anchor or not rel.parts or any(part in ("..", ".") for part in rel.parts):
        raise ValueError(f"unsafe relative path: {relative}")
    path = root
    if root.is_symlink():
        raise ValueError(f"symlink root is not supported: {root}")
    for part in rel.parts:
        path = path / part
        if path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction()):
            raise ValueError(f"symlink/junction is not supported: {path}")
    return path


def _read_text(root: Path, rel: str) -> str:
    p = safe_path(root, rel)
    if not p.is_file():
        raise ValueError(f"missing file: {rel}")
    return p.read_text(encoding="utf-8")


def _read_json(root: Path, rel: str) -> Any:
    p = safe_path(root, rel)
    if not p.is_file():
        raise ValueError(f"missing file: {rel}")
    return read_json(p)


def validate_project(root: Path, *, bundled: bool = False) -> list[str]:
    errors: list[str] = []
    try:
        if not root.is_dir():
            return [f"not a directory: {root}"]
        agent_rel = "project.md" if bundled else "AGENTS.md"
        agent = _read_text(root, agent_rel)
        for marker in ("AIOPS-100", ".aiops/INDEX.md", "CHK-001"):
            if marker not in agent:
                errors.append(f"AGENTS.md: missing required routing marker {marker}")
        if not bundled and (root / "AGENTS.override.md").exists():
            errors.append("AGENTS.override.md overrides the installed AGENTS.md; reconcile manually")
        index = _read_text(root, ".aiops/INDEX.md")
        for rel in (".aiops/POLICY.md", ".aiops/STANDARD.md", ".aiops/templates/checkpoint.md", ".aiops/templates/handover.md", ".aiops/templates/lesson.md", ".aiops/templates/instruction.md", ".aiops/templates/sop.md", ".aiops/templates/qrh.md", ".aiops/templates/checklist.md", ".aiops/templates/skill.md"):
            if not _read_text(root, rel).strip():
                errors.append(f"empty file: {rel}")
        catalog = load_catalog() if bundled else _read_json(root, ".aiops/catalog.json")
        if not bundled:
            for filename in ("instruction.schema.json", "catalog.schema.json", "report.schema.json"):
                installed = _read_json(root, f".aiops/schemas/{filename}")
                schema_name = filename.removesuffix(".schema.json")
                expected = _versioned_schema(schema_name, legacy=catalog.get("version") == "1.0.0")
                if installed != expected:
                    errors.append(f"installed schema differs from this CLI version: {filename}")
        problems = schema_errors(catalog, "catalog", "catalog")
        if problems:
            return errors + problems
        if (bundled or catalog["version"] == load_catalog()["version"]) and catalog["version"] != "1.0.0":
            expected = read_json(COMMON / "closeout.schema.json")
            Draft202012Validator.check_schema(expected)
            if not bundled and _read_json(root, ".aiops/schemas/closeout.schema.json") != expected:
                errors.append("installed schema differs from this CLI version: closeout.schema.json")
        modules = catalog["modules"]
        ids = {m["id"] for m in modules}
        paths = {m["path"] for m in modules}
        if len(ids) != len(modules):
            errors.append("duplicate module IDs")
        if len(paths) != len(modules):
            errors.append("duplicate module paths")
        required = {m["id"] for m in load_catalog()["modules"]}
        if not required <= ids:
            errors.append(f"missing core modules: {', '.join(sorted(required - ids))}")
        qrhs = {m["id"] for m in modules if m["kind"] == "QRH" and m["status"] == "ACTIVE"}
        for m in modules:
            ident, kind, rel = m["id"], m["kind"], m["path"]
            if not ident.startswith(kind + "-") or not rel.startswith(KINDS[kind] + "/" + ident + "-"):
                errors.append(f"{ident}: kind/path mismatch: {rel}")
            if m["status"] == "ACTIVE" and not set(m["recovery"]) <= qrhs:
                errors.append(f"{ident}: recovery references inactive or missing QRH")
            try:
                body = _read_text(root, f".aiops/{rel}")
                if not body.startswith(f"# {ident} "):
                    errors.append(f"{ident}: missing or wrong title ID")
                if f"Version: {m['version']}" not in body or f"Status: {m['status']}" not in body:
                    errors.append(f"{ident}: metadata differs from catalog")
                for heading in HEADINGS[kind]:
                    match = re.search(rf"^## {re.escape(heading)}\s*\n(.*?)(?=^## |\Z)", body, re.M | re.S)
                    if not match or not match.group(1).strip():
                        errors.append(f"{ident}: missing or empty section {heading}")
                for ref in set(re.findall(r"\b(?:SOP|QRH|CHK)-\d{3}\b", body)) - ids:
                    errors.append(f"{ident}: missing referenced module {ref}")
                if f"]({rel})" not in index:
                    errors.append(f"{ident}: missing index link")
            except (OSError, ValueError) as exc:
                errors.append(f"{ident}: {exc}")
        for ref in set(re.findall(r"\b(?:SOP|QRH|CHK)-\d{3}\b", agent)) - ids:
            errors.append(f"AGENTS.md: missing referenced module {ref}")
        rules = _read_json(root, ".aiops/rules.json")
        errors.extend(rule_errors(rules, qrhs))
        if not isinstance(rules, list):
            errors.append("project rules.json must be an array")
        else:
            present = {r.get("id") for r in rules if isinstance(r, dict)}
            baseline = {r["id"] for r in read_json(RESOURCES / "en/.aiops/rules.json")
                        if catalog["version"] != "1.0.0" or r["version"] == "1.0.0"}
            if not baseline <= present:
                errors.append(f"missing core rule IDs: {', '.join(sorted(baseline - present))}")
        errors.extend(report_errors(_read_json(root, ".aiops/templates/report.example.json"),
                                    legacy_shape=catalog["version"] == "1.0.0"))
        for slug in ("feature", "bugfix", "verification", "release", "handover"):
            body = _read_text(root, f".agents/skills/aiops-{slug}/SKILL.md")
            match = re.match(r"^---\nname: ([a-z0-9-]+)\ndescription: ([^\n]+)\n---\n", body)
            if not match or match.group(1) != f"aiops-{slug}" or not match.group(2).strip():
                errors.append(f"skill aiops-{slug}: invalid required front matter")
            for ref in re.findall(r"`(\.aiops/[^`]+\.md)`", body):
                if not safe_path(root, ref).is_file():
                    errors.append(f"skill aiops-{slug}: missing reference {ref}")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        errors.append(str(exc))
    return errors


def validate_bundle() -> list[str]:
    errors: list[str] = []
    for lang in LANGUAGES:
        errors.extend(f"{lang}: {e}" for e in validate_project(RESOURCES / lang, bundled=True))
        try:
            if not _read_text(RESOURCES / lang, "global.md").strip():
                errors.append(f"{lang}: empty global template")
        except (OSError, ValueError) as exc:
            errors.append(f"{lang}: {exc}")
    if errors:
        return errors
    # IDs and structural metadata must match across locales; this is not semantic translation validation.
    def signature(lang: str) -> list[tuple]:
        return sorted((r["id"], r["version"], r["status"], tuple(r["scope"]), r["requirement"], tuple(r.get("recovery", []))) for r in read_json(RESOURCES / lang / ".aiops/rules.json"))
    if signature("en") != signature("ru"):
        errors.append("EN/RU normative metadata mismatch")
    en = {p.relative_to(RESOURCES / "en").as_posix() for p in (RESOURCES / "en").rglob("*") if p.is_file() and p.suffix in (".md", ".json")}
    ru = {p.relative_to(RESOURCES / "ru").as_posix() for p in (RESOURCES / "ru").rglob("*") if p.is_file() and p.suffix in (".md", ".json")}
    if en != ru:
        errors.append(f"EN/RU file inventory mismatch: {sorted(en ^ ru)}")
    return errors
