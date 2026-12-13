"""Command-line entrypoint."""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from . import __version__
from .installer import apply_install, plan_install, apply_rollback, plan_rollback
from .closeout import RECOVERY, audit_closeout, reconcile
from .validation import RESOURCES, load_catalog, read_json, report_errors, rule_errors, validate_bundle, validate_project


def _install_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--lang", choices=("en", "ru"), default="en", help="instruction language")
    modes = p.add_mutually_exclusive_group()
    modes.add_argument("--replace", action="store_true", help="replace differing managed files, backing up originals")
    modes.add_argument("--merge", action="store_true", help="preserve existing AGENTS.md with a managed block; refuse other conflicts")
    p.add_argument("--dry-run", action="store_true", help="print the plan without writing")


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="aiops", description="AIOPS-100 instruction installer and structural validator")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init", aliases=["install"], help="install a project-local bundle")
    init.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    _install_options(init)
    init.add_argument("--record-rollback", action="store_true", help="keep a project-local recovery manifest even when creating files")
    glob = sub.add_parser("install-global", help="install a global AGENTS.md only")
    glob.add_argument("--home", type=Path, default=Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex"))
    _install_options(glob)
    val = sub.add_parser("validate", help="validate an installed project structure")
    val.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    sub.add_parser("validate-bundle", help="validate both shipped language bundles")
    for name, helptext in (("validate-rule", "validate one rule or an array of rules"), ("validate-report", "validate a JSON task evidence report")):
        command = sub.add_parser(name, help=helptext)
        command.add_argument("path", type=Path)
        if name == "validate-report":
            command.add_argument("--legacy-shape", action="store_true", help="read historical v1 shape only, never acceptance")
    close = sub.add_parser("verify-closeout", help="verify pinned current result and independent review, without executing anything")
    close.add_argument("path", type=Path)
    for name in ("contract", "review", "root"):
        close.add_argument("--" + name, type=Path, required=True)
    for name in ("contract-sha256", "review-sha256"):
        close.add_argument("--" + name, required=True)
    recovery = sub.add_parser("recovery", help="print the safe disposition for a known event; does not execute it")
    recovery.add_argument("event", choices=tuple(RECOVERY))
    rollback = sub.add_parser("rollback", help="restore managed project files from a known journal")
    rollback.add_argument("path", type=Path)
    rollback.add_argument("--backup", required=True, help="directory name printed by init")
    mode = rollback.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    li = sub.add_parser("list", help="list bundled module IDs and paths")
    li.add_argument("--kind", choices=("SOP", "QRH", "CHK"))
    show = sub.add_parser("show", help="print a bundled procedure or checklist")
    show.add_argument("id")
    show.add_argument("--lang", choices=("en", "ru"), default="en")
    return p


def _report(errors: list[str]) -> int:
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print("PASS: structural validation (not proof of agent compliance or evidence truth).")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    cmd = args.command
    try:
        if cmd in ("init", "install", "install-global"):
            global_only = cmd == "install-global"
            root = (args.home if global_only else args.path).expanduser().absolute()
            changes = plan_install(root, args.lang, global_only=global_only, replace=args.replace, merge=args.merge)
            print(f"Target: {root} | Language: {args.lang}")
            for c in changes:
                if c.action != "KEEP" or args.dry_run:
                    print(f"{c.action:7} {c.relative.as_posix()}")
            if args.dry_run:
                print("Dry run: no files written.")
                return 0
            count, backup = apply_install(root, changes, record_rollback=getattr(args, "record_rollback", False))
            print(f"Wrote {count} file(s); kept {len(changes)-count} identical file(s).")
            if backup:
                print(f"Backup: {backup}")
            if not global_only:
                return _report(validate_project(root))
            print("Global AGENTS.md installed. Start a new Codex session to load instructions.")
            return 0
        if cmd == "validate":
            return _report(validate_project(args.path.expanduser().absolute()))
        if cmd == "validate-bundle":
            return _report(validate_bundle())
        if cmd == "validate-rule":
            return _report(rule_errors(read_json(args.path)))
        if cmd == "validate-report":
            result = _report(report_errors(read_json(args.path), legacy_shape=args.legacy_shape))
            if result == 0:
                print("Historical shape only; not acceptance." if args.legacy_shape else
                      "For current acceptance, verify-closeout requires a pinned contract and independent review.")
            return result
        if cmd == "recovery":
            print(reconcile(args.event))
            return 0
        if cmd == "verify-closeout":
            errors = audit_closeout(args.root, args.contract, args.contract_sha256, args.path, args.review, args.review_sha256)
            if errors:
                return _report(errors)
            print("PASS: current task, evidence and independent review pins bind (not an identity or truth attestation).")
            return 0
        if cmd == "rollback":
            root = args.path.expanduser().absolute()
            if not args.backup or Path(args.backup).name != args.backup:
                raise ValueError("use the printed backup directory name, not a path")
            plan = plan_rollback(root, root / ".aiops-backups" / args.backup)
            for row in plan:
                print(f"{'REMOVE' if row.original is None else 'RESTORE'} {row.relative.as_posix()}")
            if args.dry_run:
                print("Dry run: no files written.")
            else:
                print(f"Restored {apply_rollback(root, plan)} managed file(s).")
            return 0
        modules = load_catalog()["modules"]
        if cmd == "list":
            for m in modules:
                if not args.kind or m["kind"] == args.kind:
                    print(f"{m['id']}\t{m['status']}\t{m['path']}")
            return 0
        if cmd == "show":
            m = next((m for m in modules if m["id"] == args.id.upper()), None)
            if not m:
                print(f"ERROR: unknown module {args.id}", file=sys.stderr)
                return 1
            print((RESOURCES / args.lang / ".aiops" / m["path"]).read_text(encoding="utf-8"), end="")
            return 0
    except (OSError, ValueError, UnicodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 2
