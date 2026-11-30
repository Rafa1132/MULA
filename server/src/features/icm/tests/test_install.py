"""The ICM template in a project folder: owner files written once and never over existing ones; the
harness kept current; the old Agent Builder removed only when untouched; never fatal."""

import shutil
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from src.features.icm import install, workspaces


class TemplateTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def test_an_empty_folder_gets_the_whole_template(self):
        self.assertTrue(install.ensure_project_template(self.folder))
        self.assertEqual((self.folder / "CLAUDE.md").read_text(), "@AGENTS.md\n")
        self.assertEqual((self.folder / "AGENTS.md").read_bytes(), (install.PROJECT_FILES / "AGENTS.md").read_bytes())
        self.assertEqual(install.file_hashes(self.folder / install.HARNESS), install.file_hashes(install.HARNESS_SOURCE))
        self.assertTrue((self.folder / install.MARKER).is_file())
        self.assertEqual(workspaces.list_workspaces(self.folder), [], "the harness is never a workspace")
        self.assertFalse(install.ensure_project_template(self.folder), "nothing to do the second time")

    def test_a_template_deleted_on_purpose_stays_deleted(self):
        install.ensure_project_template(self.folder)
        (self.folder / "AGENTS.md").unlink()
        (self.folder / "CLAUDE.md").unlink()
        install.ensure_project_template(self.folder)
        self.assertFalse((self.folder / "AGENTS.md").exists())

    def test_an_existing_file_means_nothing_is_written(self):
        (self.folder / "CLAUDE.md").write_text("my own instructions\n")
        self.assertFalse(install.ensure_project_template(self.folder))
        self.assertEqual((self.folder / "CLAUDE.md").read_text(), "my own instructions\n")
        self.assertFalse((self.folder / "AGENTS.md").exists())
        self.assertFalse((self.folder / ".mula").exists())
        with self.assertRaises(install.TemplateClash) as caught:
            install.install_template(self.folder)
        self.assertEqual(caught.exception.clashes, ["CLAUDE.md"])

    def test_a_failed_write_is_logged_not_raised(self):
        with patch.object(install, "write_new", side_effect=OSError("disk full")):
            with self.assertLogs(install.log, "WARNING"):
                self.assertFalse(install.ensure_project_template(self.folder))


class HarnessTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        install.ensure_project_template(self.folder)
        self.harness = self.folder / install.HARNESS

    def test_a_changed_or_missing_harness_is_replaced_with_mula_s_copy(self):
        (self.harness / "SKILL.md").write_text("edited\n")
        (self.harness / "extra.md").write_text("stray\n")
        self.assertTrue(install.ensure_project_template(self.folder))
        self.assertEqual(install.file_hashes(self.harness), install.file_hashes(install.HARNESS_SOURCE))
        shutil.rmtree(self.harness)
        self.assertTrue(install.keep_current(self.folder))
        self.assertTrue((self.harness / "SKILL.md").is_file())
        leftovers = [path.name for path in (self.folder / ".mula").iterdir() if path.name != "harness"]
        self.assertEqual(leftovers, [])

    def test_a_linked_harness_is_left_alone_and_logged(self):
        shutil.rmtree(self.harness)
        outside = self.folder / "elsewhere"
        outside.mkdir()
        self.harness.symlink_to(outside)
        with self.assertLogs(install.log, "WARNING"):
            self.assertFalse(install.keep_current(self.folder))
        self.assertEqual(list(outside.iterdir()), [])

    def test_the_harness_stages(self):
        self.assertEqual(workspaces.harness_stages(self.folder),
                         ["01-discovery", "02-mapping", "03-scaffolding", "04-questionnaire-design", "05-validation"])


class LegacyBuilderTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.builder = self.folder / install.LEGACY_BUILDER
        # The manifest holds hashes only, so the test fakes a matching copy by pointing the manifest at it.
        for relative in ("SKILL.md", "stages/01-discovery/CONTEXT.md"):
            path = self.builder / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"old {relative}\n")
        self.manifest = self.folder / "manifest.sha256"
        hashes = install.file_hashes(self.builder)
        self.manifest.write_text("".join(f"{digest}  {path}\n" for path, digest in hashes.items()))

    def test_an_untouched_copy_is_removed(self):
        with patch.object(install, "LEGACY_MANIFEST", self.manifest):
            self.assertTrue(install.remove_legacy_builder(self.folder))
        self.assertFalse(self.builder.exists())

    def test_a_changed_copy_is_kept(self):
        (self.builder / "SKILL.md").write_text("my edit\n")
        with patch.object(install, "LEGACY_MANIFEST", self.manifest):
            with self.assertLogs(install.log, "WARNING"):
                self.assertFalse(install.remove_legacy_builder(self.folder))
        self.assertTrue(self.builder.exists())

    def test_an_added_file_means_it_is_kept(self):
        (self.builder / "notes.md").write_text("mine\n")
        with patch.object(install, "LEGACY_MANIFEST", self.manifest):
            with self.assertLogs(install.log, "WARNING"):
                self.assertFalse(install.remove_legacy_builder(self.folder))

    def test_the_real_manifest_reads(self):
        hashes = install.legacy_hashes()
        self.assertIn("SKILL.md", hashes)
        self.assertTrue(all(len(digest) == 64 for digest in hashes.values()))


class ChatFolderTests(unittest.TestCase):
    def test_run_and_build_paths_and_status(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            chat = "3f9a01bc" + "0" * 24
            day = date(2026, 11, 28)
            self.assertEqual(workspaces.run_path_for("weekly-sales-report", chat, day), "icm/weekly-sales-report/2026-11-28-3f9a01bc")
            self.assertEqual(workspaces.build_path_for("weekly-sales-report", chat, day), "icm/weekly-sales-report/builds/2026-11-28-3f9a01bc")
            run = workspaces.run_path_for("weekly-sales-report", chat, day)
            stages = ["01-collect", "02-analyse"]
            workspaces.prepare_run(root, run, stages)
            self.assertEqual([item["complete"] for item in workspaces.run_status(root, run, stages)], [False, False])
            (root / run / "01-collect/output/.gitkeep").write_text("")
            (root / run / "01-collect/output/orders.md").write_text("x")
            status = workspaces.run_status(root, run, stages)
            self.assertEqual(status[0], {"stage": "01-collect", "complete": True, "files": ["orders.md"]})
            self.assertFalse(status[1]["complete"])

    def test_notes_hold_only_the_name_and_paths(self):
        note = workspaces.system_note("weekly-sales-report", "icm/weekly-sales-report/2026-11-28-3f9a01bc")
        self.assertIn(".claude/skills/weekly-sales-report/AGENTS.md", note)
        self.assertIn("icm/weekly-sales-report/2026-11-28-3f9a01bc/<stage>/output/", note)
        build = workspaces.build_note("weekly-sales-report", "icm/weekly-sales-report/builds/2026-11-28-3f9a01bc")
        self.assertIn(".mula/harness/SKILL.md", build)
        self.assertIn(".claude/skills/weekly-sales-report/", build)
        for make in (workspaces.system_note, workspaces.build_note):
            with self.assertRaises(Exception):
                make("bad name; rm -rf", "icm/x")


class DraftTests(unittest.TestCase):
    def test_a_draft_is_one_skill_file_and_never_replaces_anything(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = workspaces.create_draft(root, "monthly-report", "  Monthly\nnumbers.  ")
            self.assertEqual([p.name for p in path.iterdir()], ["SKILL.md"])
            self.assertEqual(workspaces.skill_info(path)["description"], "Monthly numbers.")
            self.assertEqual(workspaces.workspace_detail(path)["status"], workspaces.DRAFT)
            with self.assertRaises(Exception):
                workspaces.create_draft(root, "monthly-report", "")
            empty = workspaces.create_draft(root, "other", None)
            self.assertEqual(workspaces.skill_info(empty)["description"], workspaces.DEFAULT_DESCRIPTION)
