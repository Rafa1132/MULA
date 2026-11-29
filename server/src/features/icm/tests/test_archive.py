"""Workspace zips: export and import round-trip; every unsafe upload is refused and leaves nothing behind."""

import io
import stat
import tempfile
import unittest
import zipfile
from pathlib import Path

from src.features.icm import archive, install
from src.features.icm.files import CopyError, copy_folder
from src.features.icm.tests.support import make_workspace


def zip_of(entries: dict[str, bytes], links: tuple[str, ...] = ()) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as handle:
        for name, data in entries.items():
            handle.writestr(name, data)
        for name in links:
            info = zipfile.ZipInfo(name)
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            handle.writestr(info, "/etc/passwd")
    return buffer.getvalue()


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def fresh(self) -> Path:
        return Path(tempfile.mkdtemp(dir=self.root))

    def refused(self, data: bytes, words: str):
        destination = self.fresh()
        with self.assertRaises(archive.ArchiveError) as caught:
            archive.unpack(data, destination)
        self.assertIn(words, caught.exception.message)
        return destination

    def test_export_then_import_round_trips(self):
        agent = make_workspace(self.root / "source")
        data = archive.export_workspace(agent)
        names = zipfile.ZipFile(io.BytesIO(data)).namelist()
        self.assertTrue(all(name.startswith("weekly-sales-report/") for name in names))
        folder = archive.unpack(data, self.fresh())
        self.assertEqual(folder.name, "weekly-sales-report")
        for relative in ("SKILL.md", "stages/02-analyse/references/rules.md", "setup/questionnaire.md"):
            self.assertEqual((folder / relative).read_bytes(), (agent / relative).read_bytes())

    def test_the_shipped_builder_exports_and_imports(self):
        folder = archive.unpack(archive.export_workspace(install.HARNESS_SOURCE), self.fresh())
        self.assertTrue((folder / "SKILL.md").is_file())

    def test_unsafe_paths_are_refused(self):
        for name in ("../evil.md", "a/../../evil.md", "/abs/evil.md", "a\\b.md", "C:/x.md"):
            with self.subTest(name=name):
                self.refused(zip_of({name: b"x"}), "isn't a safe path")

    def test_symbolic_links_are_refused(self):
        self.refused(zip_of({"agent/SKILL.md": b"x"}, links=("agent/link.md",)), "symbolic link")

    def test_only_text_files(self):
        for name in ("agent/run.sh", "agent/tool.py", "agent/app.exe", "agent/image.png"):
            with self.subTest(name=name):
                self.refused(zip_of({"agent/SKILL.md": b"x", name: b"x"}), "isn't a text file")

    def test_exactly_one_top_level_folder(self):
        self.refused(zip_of({"one/SKILL.md": b"x", "two/SKILL.md": b"x"}), "exactly one folder")
        self.refused(zip_of({"SKILL.md": b"x"}), "inside one folder")
        self.refused(zip_of({"Bad Name/SKILL.md": b"x"}), "valid workspace name")

    def test_size_and_count_limits(self):
        self.refused(b"x" * (archive.MAX_ZIP_BYTES + 1), "too big")
        many = {f"agent/f{index}.md": b"x" for index in range(archive.MAX_ENTRIES + 1)}
        self.refused(zip_of(many), "too many files")

    def test_a_zip_bomb_stops_at_the_unpacked_limit(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as handle:
            handle.writestr("agent/big.md", b"0" * (archive.MAX_UNPACKED_BYTES + 10))
        self.assertLess(len(buffer.getvalue()), archive.MAX_ZIP_BYTES)
        self.refused(buffer.getvalue(), "too big unpacked")

    def test_not_a_zip(self):
        self.refused(b"hello", "isn't a readable .zip")
        self.refused(zip_of({}), "empty")

    def test_mac_finder_extras_are_skipped(self):
        data = zip_of({"agent/SKILL.md": b"x", "__MACOSX/agent/._SKILL.md": b"x", "agent/.DS_Store": b"x"})
        folder = archive.unpack(data, self.fresh())
        self.assertEqual(sorted(path.name for path in folder.iterdir()), ["SKILL.md"])


class CopyTests(unittest.TestCase):
    def test_copy_never_overwrites_and_leaves_nothing_on_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            agent = make_workspace(root / "source")
            with self.assertRaises(CopyError, msg="the project folder must exist"):
                copy_folder(agent, root / "project", Path(".claude/skills/weekly-sales-report"))
            (root / "project").mkdir()
            copy_folder(agent, root / "project", Path(".claude/skills/weekly-sales-report"))
            with self.assertRaises(CopyError):
                copy_folder(agent, root / "project", Path(".claude/skills/weekly-sales-report"))
            leftovers = [path.name for path in (root / "project/.claude/skills").iterdir()]
            self.assertEqual(leftovers, ["weekly-sales-report"])

    def test_copy_refuses_to_write_through_a_link(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            agent = make_workspace(root / "source")
            (root / "project").mkdir()
            (root / "elsewhere").mkdir()
            (root / "project" / ".claude").symlink_to(root / "elsewhere")
            with self.assertRaises(CopyError):
                copy_folder(agent, root / "project", Path(".claude/skills/weekly-sales-report"))
            self.assertEqual(list((root / "elsewhere").iterdir()), [])
