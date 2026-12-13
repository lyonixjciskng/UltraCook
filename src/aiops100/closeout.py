"""Read-only validation of an explicitly pinned task and review, not a workflow runtime."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path, PurePosixPath
from typing import Any

from jsonschema import Draft202012Validator

from .validation import COMMON, read_json, report_errors, safe_path

SHA = re.compile(r"[a-f0-9]{64}\Z")
RECOVERY = {
    "keep": "PRESERVE",
    "replay": "RETURN_ORIGINAL",
    "unknown": "OBSERVE_ONLY",
    "missing_tool": "BLOCKED",
    "review_failed": "REVISE_SAME_TASK",
}
JSON_LIMIT = 1024 * 1024


def reconcile(event: str) -> str:
    """A rule lookup only. Never infers authority, starts work or clears unknown state."""
    if event not in RECOVERY:
        raise ValueError(f"unknown recovery event: {event}")
    return RECOVERY[event]


def _need(condition: bool, code: str) -> None:
    if not condition:
        raise ValueError(code)


def hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _json_bytes(path: Path) -> tuple[Any, str]:
    with path.open("rb") as stream:
        raw = stream.read(JSON_LIMIT + 1)
    _need(0 < len(raw) <= JSON_LIMIT, "evidence JSON size outside allowed range")
    def unique(pairs):
        values = {}
        for k, v in pairs:
            _need(k not in values, f"duplicate JSON key: {k}")
            values[k] = v
        return values
    def invalid(constant):
        raise ValueError(f"invalid JSON constant: {constant}")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=invalid), hashlib.sha256(raw).hexdigest()


def _checked(value: Any, schema: dict, kind: str) -> None:
    validator = Draft202012Validator({"$defs": schema["$defs"], "$ref": f"#/$defs/{kind}"})
    error = next(validator.iter_errors(value), None)
    if error is not None:
        location = "/".join(str(p) for p in error.absolute_path)
        # Report key/location, not potentially sensitive field text.
        raise ValueError(f"{kind} schema mismatch at {location or '<root>'}: {error.validator}")


def _paths(root: Path, values: list[str]) -> dict[str, Path]:
    allowed: dict[str, Path] = {}
    seen: set[str] = set()
    for value in values:
        parts = value.split("/")
        _need(all(part not in ("", ".", "..") and not part.endswith((".", " ")) and
                  not re.search(r'[\\:*?"<>|\x00-\x1f]', part) and
                  not re.fullmatch(r"(?i)(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?", part)
                  for part in parts), "invalid artifact path")
        posix = PurePosixPath(value)
        _need(not posix.is_absolute() and value.casefold() not in seen, "artifact alias or absolute path")
        seen.add(value.casefold())
        allowed[value] = safe_path(root, Path(*posix.parts))
    return allowed


def audit_closeout(root: Path, contract: Path, contract_pin: str, closeout: Path,
                   receipt: Path, receipt_pin: str) -> list[str]:
    """Pins must come from the trusted owner/host. SHA-256 by itself authenticates nobody."""
    try:
        _need(root.is_dir(), "artifact root not a directory")
        _need(bool(SHA.fullmatch(contract_pin) and SHA.fullmatch(receipt_pin)), "expected trusted SHA-256 pins")
        c, cpin = _json_bytes(contract)
        r, rpin = _json_bytes(receipt)
        f, fpin = _json_bytes(closeout)
        _need(cpin == contract_pin, "task contract pin mismatch")
        _need(rpin == receipt_pin, "independent receipt pin mismatch")
        schema = read_json(COMMON / "closeout.schema.json")
        for value, name in ((c, "contract"), (f, "closeout"), (r, "receipt")):
            _checked(value, schema, name)
        report = f["report"]
        violations = report_errors(report)
        if violations:
            return violations
        _need(report["status"] == "COMPLETE" and r["decision"] == "PASS", "independent completion not observed")
        _need(report["task_id"] == c["task_id"] == r["task_id"], "wrong task ID")
        _need(f["revision"] == c["revision"] == r["revision"], "stale or different revision")
        _need(f["contract_sha256"] == r["contract_sha256"] == cpin, "different task contract")
        _need(r["closeout_sha256"] == fpin, "review did not inspect this exact closeout")
        _need(f["executor"] == c["executor"] and r["reviewer"].casefold() != c["executor"].casefold(),
              "executor or independent reviewer mismatch")
        for key, name in (("criteria", "criterion"), ("checks", "name")):
            items = report[key]
            _need({i[name] for i in items} == set(c[key]), f"{key} differ from approved scope")
            _need(all(i["result"] == "PASS" for i in items), f"required {key} did not pass")
        paths = _paths(root, c["artifacts"])
        supplied = {x["path"]: x["sha256"] for x in f["artifacts"]}
        _need(len(supplied) == len(f["artifacts"]) and supplied.keys() == paths.keys(),
              "missing, duplicated or undeclared artifact")
        for rel, path in paths.items():
            _need(path.is_file() and path.stat().st_size > 0, f"artifact missing or empty: {rel}")
            _need(hash_file(path) == supplied[rel], f"artifact bytes changed: {rel}")
    except (OSError, ValueError, TypeError, KeyError) as error:
        return [str(error)]
    return []
