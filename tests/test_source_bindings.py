"""Source candidates must retain the user's folder even when a namesake exists."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from maf13.sources import bind_sources


class SourceBindings(unittest.TestCase):
    def setUp(self):
        area = TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.root = Path(area.name).resolve()
        (self.root / "plan.md").write_text("unrelated", encoding="utf-8")

    def test_explicit_folder_and_missing_namesake(self):
        result = bind_sources("Read folder drawings (plan.md, details/door.svg). Open notes.txt.", self.root)
        self.assertEqual(result, dict(names=["drawings/plan.md", "drawings/details/door.svg", "notes.txt"],
                                      outside=0, ambiguous=0, excess=0))

    def test_follows_one_parent_only(self):
        same = bind_sources("Read a/x.csv and a/y.csv, in the same folder plan.md.", self.root)
        self.assertEqual(same["names"], ["a/x.csv", "a/y.csv", "a/plan.md"])
        mixed = bind_sources("Проверь a/x.csv и b/y.csv, там же plan.md и fig.svg. Прочитай out.md.", self.root)
        self.assertEqual(mixed["ambiguous"], 2)
        self.assertEqual(mixed["names"], ["a/x.csv", "b/y.csv", "out.md"])
        self.assertEqual(bind_sources("Там же plan.md.", self.root)["ambiguous"], 1)

    def test_external_group_does_not_fall_back_to_root(self):
        for folder in ("../lab", "private/lab", "Z:/other", "/external", "~/notes",
                       "//server/share", "file:///external", ".cache/other"):
            with self.subTest(folder=folder):
                result = bind_sources(f"Read {folder}/a.csv, там же plan.md. Open ok.md.", self.root)
                self.assertEqual(result["names"], ["ok.md"])
                self.assertEqual(result["outside"], 2)
                result = bind_sources(f"Read {folder} (plan.md, more/map.svg).", self.root)
                self.assertEqual(result["names"], [])
                self.assertEqual(result["outside"], 2)

    def test_markdown_references_decode_once_and_ignore_labels(self):
        text = ("[plan.md](data%2Ftable%20A.csv#L5), там же notes.md. "
                "Read [plan.md](https://example.org/doc.txt), [doc](data%252Fplan.md), "
                "[map](<maps/New map.svg>) and src/code.py:4.")
        result = bind_sources(text, self.root)
        self.assertEqual(result["names"], ["data/table A.csv", "data/notes.md", "maps/New map.svg", "src/code.py"])
        self.assertEqual(result["outside"], 1)

    def test_external_link_cannot_borrow_the_last_local_folder(self):
        text = "Read a/data.txt and [map](https://example.org/map.svg), in the same folder plan.md."
        result = bind_sources(text, self.root)
        self.assertEqual(result["names"], ["a/data.txt"])
        self.assertEqual(result["ambiguous"], 1)

    def test_absolute_local_path_and_quoted_names(self):
        text = f"Проверь «{self.root}/Мои файлы/данные.csv». В той же папке «План 1.md» и папка/счёт.csv."
        result = bind_sources(text, self.root)
        self.assertEqual(result["names"], ["Мои файлы/данные.csv", "Мои файлы/План 1.md", "Мои файлы/папка/счёт.csv"])

    def test_bound_after_deduplication(self):
        text = "folder sheets (a.csv, a.csv), " + ", ".join(f"{n}.txt" for n in range(18))
        result = bind_sources(text, self.root)
        self.assertEqual(len(result["names"]), 16)
        self.assertEqual(result["names"][:2], ["sheets/a.csv", "0.txt"])
        self.assertEqual(result["excess"], 3)
        with self.assertRaisesRegex(ValueError, "invalid_source_root"):
            bind_sources(text, Path("relative"))
