"""Exercise the public installer in temporary projects, with no Codex account."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "install_skill.py"
SOURCE = ROOT / "skills" / "ultracook"


class SkillSetup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.project = self.root / "sample project"
        self.project.mkdir()
        self.dest = self.project / ".agents" / "skills" / "ultracook"

    def invoke(self, *args, expected=0):
        result = subprocess.run(
            [sys.executable, "-I", "-B", str(SCRIPT), "--project", str(self.project), *args],
            cwd=self.root, capture_output=True, timeout=15,
        )
        self.assertEqual(result.returncode, expected, result.stderr)
        if expected == 2:
            self.assertIn(b"Ultra Cook setup stopped", result.stderr)
        return result.stdout

    def test_preview_then_apply_and_reopen(self):
        self.assertIn(b"preview", self.invoke())
        self.assertEqual(list(self.project.iterdir()), [])
        self.assertIn(b"installed", self.invoke("--apply"))
        paths = {p.relative_to(self.dest).as_posix() for p in self.dest.rglob("*") if p.is_file()}
        self.assertEqual(paths, {"SKILL.md", "agents/openai.yaml"})
        for name in paths:
            self.assertEqual((self.dest / name).read_bytes(), (SOURCE / name).read_bytes())
        stamp = (self.dest / "SKILL.md").stat().st_mtime_ns
        self.assertIn(b"already installed", self.invoke("--apply"))
        self.assertEqual((self.dest / "SKILL.md").stat().st_mtime_ns, stamp)

    def test_custom_skill_is_preserved(self):
        self.dest.mkdir(parents=True)
        existing = self.dest / "SKILL.md"
        existing.write_bytes(b"personal copy")
        self.invoke(expected=2)
        self.invoke("--apply", expected=2)
        self.assertEqual(existing.read_bytes(), b"personal copy")
        self.assertEqual(list(self.dest.iterdir()), [existing])

    def test_unrelated_files_survive_and_extra_content_blocks_replacement(self):
        rules = self.project / "AGENTS.md"
        rules.write_bytes(b"project rules")
        self.invoke("--apply")
        notes = self.dest / "notes.md"
        notes.write_bytes(b"local changes")
        self.invoke("--apply", expected=2)
        self.assertEqual(notes.read_bytes(), b"local changes")
        self.assertEqual(rules.read_bytes(), b"project rules")

    def test_missing_project_is_not_created(self):
        self.project.rmdir()
        self.invoke("--apply", expected=2)
        self.assertFalse(self.project.exists())

    def test_redirected_parent_is_rejected(self):
        real = self.root / "outside"
        real.mkdir()
        link = self.project / ".agents"
        if os.name == "nt":
            # Directory junctions exercise Windows redirects without symlink privileges.
            import _winapi
            _winapi.CreateJunction(str(real), str(link))
        else:
            link.symlink_to(real, target_is_directory=True)
        self.invoke("--apply", expected=2)
        self.assertEqual(list(real.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
