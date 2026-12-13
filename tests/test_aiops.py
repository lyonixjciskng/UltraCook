from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from aiops100.installer import BEGIN, END, apply_install, bundle_files, plan_install
from aiops100.validation import RESOURCES, load_catalog, read_json, report_errors, rule_errors, validate_bundle, validate_project


class BundleTests(unittest.TestCase):
    def test_bundle_valid(self):
        self.assertEqual(validate_bundle(), [])

    def test_expected_inventory(self):
        modules = load_catalog()["modules"]
        for kind, count in (("SOP", 10), ("QRH", 13), ("CHK", 5)):
            self.assertEqual(len([m for m in modules if m["kind"] == kind]), count)
        for lang in ("en", "ru"):
            rules = read_json(RESOURCES / lang / ".aiops/rules.json")
            self.assertEqual(len([r for r in rules if r["version"] == "1.0.0"]), 58)
            self.assertEqual({r["id"] for r in rules if r["version"] == "1.1.0"},
                             {"AIO-507", "AIO-508", "AIO-606", "AIO-607"})
            self.assertEqual(len(list((RESOURCES / lang / ".agents/skills").glob("*/SKILL.md"))), 5)

    def test_rule_rejects_missing_action(self):
        r = read_json(RESOURCES / "en/.aiops/rules.json")[0]
        del r["action"]
        self.assertTrue(rule_errors(r))

    def test_rule_duplicate(self):
        r = read_json(RESOURCES / "en/.aiops/rules.json")[0]
        self.assertTrue(any("duplicate" in e for e in rule_errors([r, r])))

    def test_unknown_recovery(self):
        r = read_json(RESOURCES / "en/.aiops/rules.json")[0]
        r["recovery"] = ["QRH-999"]
        self.assertTrue(any("unknown recovery" in e for e in rule_errors(r)))

    def test_blank_rule(self):
        r = read_json(RESOURCES / "en/.aiops/rules.json")[0]
        r["action"] = "  "
        self.assertTrue(rule_errors(r))

    def test_exception_schema(self):
        r = read_json(RESOURCES / "en/.aiops/rules.json")[0]
        r["exception"] = {"condition": "Example"}
        self.assertTrue(rule_errors(r))
        r["exception"] = dict(condition="Tool unavailable", authority="Owner", allowed_deviation="Defer", expires="When available", report="Report NOT RUN")
        self.assertEqual(rule_errors(r), [])

    def test_complete_requires_verified_criteria(self):
        report = read_json(RESOURCES / "en/.aiops/templates/report.example.json")
        self.assertEqual(report_errors(report), [])
        report["status"] = "COMPLETE"
        self.assertTrue(report_errors(report))
        report["criteria"][0]["result"] = "PASS"
        self.assertTrue(report_errors(report))
        report["checks"][0]["result"] = "PASS"
        self.assertEqual(report_errors(report), [])
        report["criteria"][0]["result"] = "N/A"
        self.assertTrue(report_errors(report))

    def test_json_duplicate_keys(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "bad.json"
            p.write_text('{"a":1,"a":2}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate"):
                read_json(p)


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "project"

    def install(self, lang="en", **kwargs):
        changes = plan_install(self.root, lang, **kwargs)
        return apply_install(self.root, changes)

    def test_plan_is_nonmutating(self):
        changes = plan_install(self.root, "ru")
        self.assertTrue(changes)
        self.assertFalse(self.root.exists())

    def test_fresh_install_both_languages(self):
        for lang in ("en", "ru"):
            self.root = Path(self.temp.name) / lang
            n, backup = self.install(lang)
            self.assertEqual(n, len(bundle_files(lang)))
            self.assertIsNone(backup)
            self.assertEqual(validate_project(self.root), [])

    def test_idempotent(self):
        self.install()
        n, backup = self.install()
        self.assertEqual(n, 0)
        self.assertIsNone(backup)

    def test_conflict_does_not_write_anything(self):
        self.root.mkdir()
        (self.root / "AGENTS.md").write_bytes(b"original")
        with self.assertRaisesRegex(ValueError, "existing different files"):
            self.install()
        self.assertEqual(list(self.root.iterdir()), [self.root / "AGENTS.md"])
        self.assertEqual((self.root / "AGENTS.md").read_bytes(), b"original")

    def test_merge_and_backup(self):
        self.root.mkdir()
        old = b"# My rules\r\nMUST keep them.\r\n"
        p = self.root / "AGENTS.md"
        p.write_bytes(old)
        _, backup = self.install(merge=True)
        self.assertIsNotNone(backup)
        self.assertEqual((backup / "AGENTS.md").read_bytes(), old)
        new = p.read_bytes()
        self.assertTrue(new.startswith(old))
        self.assertEqual(new.count(BEGIN), 1)
        self.assertEqual(new.count(END), 1)
        self.assertEqual(self.install(merge=True)[0], 0)
        self.assertEqual(validate_project(self.root), [])

    def test_merge_refuses_other_conflicts(self):
        self.install()
        p = self.root / ".aiops/POLICY.md"
        p.write_text("custom", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "existing different files"):
            self.install(merge=True)
        self.assertEqual(p.read_text(), "custom")

    def test_replace_backs_up_and_preserves_unrelated_files(self):
        self.install()
        p = self.root / "AGENTS.md"
        p.write_bytes(b"old custom")
        unrelated = self.root / "user-code.py"
        unrelated.write_bytes(b"print(1)")
        _, backup = self.install(replace=True)
        self.assertEqual((backup / "AGENTS.md").read_bytes(), b"old custom")
        self.assertEqual(unrelated.read_bytes(), b"print(1)")
        self.assertEqual(validate_project(self.root), [])

    def test_override_refused(self):
        self.root.mkdir()
        (self.root / "AGENTS.override.md").write_text("override")
        with self.assertRaisesRegex(ValueError, "takes precedence"):
            self.install(merge=True)

    def test_malformed_merge_refused(self):
        self.root.mkdir()
        (self.root / "AGENTS.md").write_bytes(BEGIN)
        with self.assertRaisesRegex(ValueError, "malformed"):
            self.install(merge=True)

    def test_symlink_refused(self):
        self.root.mkdir()
        outside = Path(self.temp.name) / "outside"
        outside.mkdir()
        try:
            (self.root / ".aiops").symlink_to(outside, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlink creation unavailable on this host")
        with self.assertRaisesRegex(ValueError, "symlink"):
            self.install(replace=True)
        self.assertEqual(list(outside.iterdir()), [])

    def test_preflight_drift_refused(self):
        plan = plan_install(self.root, "en")
        self.root.mkdir()
        (self.root / "AGENTS.md").write_bytes(b"concurrent change")
        with self.assertRaisesRegex(ValueError, "changed after planning"):
            apply_install(self.root, plan)
        self.assertEqual((self.root / "AGENTS.md").read_bytes(), b"concurrent change")
        self.assertFalse((self.root / ".aiops").exists())

    def test_global_only(self):
        count, backup = self.install("ru", global_only=True)
        self.assertEqual(count, 1)
        self.assertTrue((self.root / "AGENTS.md").exists())
        self.assertFalse((self.root / ".aiops").exists())
        self.assertIsNone(backup)

    def test_corrupt_module(self):
        self.install()
        p = self.root / ".aiops/qrh/QRH-001-test-failure.md"
        p.write_text("# QRH-001 — incomplete\n", encoding="utf-8")
        self.assertTrue(any("missing or empty section" in e for e in validate_project(self.root)))

    def test_empty_agents_invalid(self):
        self.install()
        (self.root / "AGENTS.md").write_text("", encoding="utf-8")
        self.assertTrue(any("routing marker" in e for e in validate_project(self.root)))

    def test_missing_core_rule(self):
        self.install()
        p = self.root / ".aiops/rules.json"
        rules = read_json(p)[1:]
        p.write_text(json.dumps(rules), encoding="utf-8")
        self.assertTrue(any("missing core rule" in e for e in validate_project(self.root)))

    def test_missing_skill_ref(self):
        self.install()
        p = self.root / ".agents/skills/aiops-feature/SKILL.md"
        p.write_text(p.read_text(encoding="utf-8") + "\n`.aiops/missing.md`\n", encoding="utf-8")
        self.assertTrue(any("missing reference" in e for e in validate_project(self.root)))


class CLITests(unittest.TestCase):
    def cli(self, *args):
        return subprocess.run([sys.executable, "-m", "aiops100", *map(str, args)], capture_output=True, text=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})

    def test_cli_smoke(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t) / "project"
            p = self.cli("init", root, "--lang", "ru", "--dry-run")
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertFalse(root.exists())
            p = self.cli("init", root, "--lang", "ru")
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertEqual(self.cli("validate", root).returncode, 0)
            self.assertEqual(self.cli("validate-rule", root / ".aiops/rules.json").returncode, 0)
            self.assertEqual(self.cli("validate-report", root / ".aiops/templates/report.example.json").returncode, 0)
            codex = Path(t) / "codex"
            self.assertEqual(self.cli("install-global", "--home", codex, "--lang", "en").returncode, 0)
            self.assertTrue((codex / "AGENTS.md").exists())

    def test_list_and_show(self):
        p = self.cli("list", "--kind", "QRH")
        self.assertEqual(p.returncode, 0)
        self.assertEqual(len(p.stdout.splitlines()), 13)
        p = self.cli("show", "QRH-011", "--lang", "ru")
        self.assertEqual(p.returncode, 0)
        self.assertIn("Неопределённый", p.stdout)
        self.assertNotEqual(self.cli("show", "QRH-999").returncode, 0)

    def test_cli_bad_json_nonzero(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "bad.json"
            p.write_text("bad", encoding="utf-8")
            self.assertNotEqual(self.cli("validate-rule", p).returncode, 0)


if __name__ == "__main__":
    unittest.main()
