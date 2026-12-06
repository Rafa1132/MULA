"""The workspace validator: the shipped harness and a sample workspace pass; each rule catches its break."""

import os
import tempfile
import unittest
from pathlib import Path

from src.features.icm import install, library, validator
from src.features.icm.tests.support import make_workspace, replace_in


def errors(issues):
    return sorted({issue.check for issue in issues if issue.level == "error"})


def warnings(issues):
    return sorted({issue.check for issue in issues if issue.level == "warning"})


class ShippedTests(unittest.TestCase):
    def test_the_harness_is_clean(self):
        # No errors and no warnings: the shipped harness must pass the checks it teaches.
        issues = validator.validate_workspace(install.HARNESS_SOURCE)
        self.assertEqual(issues, [])

    def test_verbatim_copies_match_the_vendored_icm_files(self):
        upstream = install.ICM_SOURCE / "upstream" / "_core"
        references = install.HARNESS_SOURCE / "references"
        # CONVENTIONS.md is split in two at "## Pattern 8" (references stay under 200 lines); joined, it is unchanged.
        conventions = (references / "icm-conventions.md").read_bytes() + (references / "icm-conventions-2.md").read_bytes()
        self.assertEqual(conventions, (upstream / "CONVENTIONS.md").read_bytes())
        for copy, original in ((references / "placeholder-syntax.md", upstream / "placeholder-syntax.md"),
                               (references / "templates" / "questionnaire-template.md", upstream / "templates" / "questionnaire-template.md"),
                               (references / "icm-license.txt", install.ICM_SOURCE / "upstream" / "LICENSE")):
            self.assertEqual(copy.read_bytes(), original.read_bytes(), copy.name)

    def test_every_catalogue_agent_is_clean(self):
        # The public Catalogue adds these straight to people's inventories, so each must be Ready.
        folders = sorted(path for path in library.CATALOGUE.iterdir() if path.is_dir())
        self.assertTrue(folders)
        for folder in folders:
            self.assertEqual(validator.validate_workspace(folder, folder.name), [], folder.name)

    def test_project_claude_md_only_imports_agents_md(self):
        self.assertEqual((install.PROJECT_FILES / "CLAUDE.md").read_text(), "@AGENTS.md\n")

    def test_the_upstream_workspace_format_is_not_an_agent(self):
        # Plain ICM workspaces (CLAUDE.md + CONTEXT.md, no Layer column) must be converted first.
        issues = validator.validate_workspace(install.ICM_SOURCE / "upstream" / "workspaces" / "workspace-builder")
        self.assertIn("missing-skill", errors(issues))
        self.assertIn("layer-column", errors(issues))


class SampleTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.agent = make_workspace(Path(folder.name))

    def check(self):
        return validator.validate_workspace(self.agent)

    def test_the_sample_passes_cleanly(self):
        self.assertEqual(self.check(), [])

    def test_a_stage_without_outputs_is_rejected(self):
        replace_in(self.agent / "stages/03-report/CONTEXT.md", "## Outputs", "## Results")
        self.assertIn("contract-section", errors(self.check()))

    def test_an_output_outside_the_stage_output_folder_is_rejected(self):
        replace_in(self.agent / "stages/03-report/CONTEXT.md", "`output/[run-slug]-report.md`", "`../../shared/report.md`")
        self.assertIn("output-outside", errors(self.check()))

    def test_writing_into_another_stages_output_is_rejected(self):
        replace_in(self.agent / "stages/03-report/CONTEXT.md", "`output/[run-slug]-report.md`", "`02-analyse/output/x.md`")
        self.assertIn("output-outside", errors(self.check()))

    def test_a_missing_reference_file_is_rejected(self):
        (self.agent / "stages/02-analyse/references/rules.md").unlink()
        self.assertIn("missing-input", errors(self.check()))

    def test_reading_a_later_stage_is_rejected(self):
        replace_in(self.agent / "stages/02-analyse/CONTEXT.md", "`01-collect/output/[run-slug]-orders.md`", "`03-report/output/x.md`")
        self.assertIn("stage-order", errors(self.check()))

    def test_layer4_must_name_a_stage_output(self):
        replace_in(self.agent / "stages/02-analyse/CONTEXT.md", "`01-collect/output/[run-slug]-orders.md`", "`notes/x.md`")
        self.assertIn("layer4-path", errors(self.check()))

    def test_paths_that_escape_are_rejected(self):
        for bad in ("`../../etc/passwd`", "`/etc/passwd`", "`~/secrets.md`"):
            with self.subTest(bad=bad):
                agent = make_workspace(Path(tempfile.mkdtemp(dir=self.agent.parent)))
                replace_in(agent / "stages/01-collect/CONTEXT.md", "`shared/shop.md`", bad)
                self.assertIn("path-escape", errors(validator.validate_workspace(agent)))

    def test_a_symbolic_link_is_rejected_and_not_followed(self):
        os.symlink("/etc", self.agent / "shared" / "outside")
        self.assertIn("symlink", errors(self.check()))

    def test_inputs_need_a_layer(self):
        replace_in(self.agent / "stages/01-collect/CONTEXT.md", "| Layer | Source |", "| Kind | Source |")
        self.assertIn("layer-column", errors(self.check()))
        agent = make_workspace(Path(tempfile.mkdtemp(dir=self.agent.parent)))
        replace_in(agent / "stages/01-collect/CONTEXT.md", "| 3 | Reference |", "| 5 | Reference |")
        self.assertIn("layer", errors(validator.validate_workspace(agent)))

    def test_frontmatter_rules(self):
        replace_in(self.agent / "SKILL.md", "name: weekly-sales-report", "name: Weekly Sales")
        self.assertIn("name", errors(self.check()))
        agent = make_workspace(Path(tempfile.mkdtemp(dir=self.agent.parent)), "other-agent")
        replace_in(agent / "SKILL.md", "name: other-agent", "name: weekly-sales-report")
        self.assertIn("name", errors(validator.validate_workspace(agent)), "the name must match the folder")
        agent = make_workspace(Path(tempfile.mkdtemp(dir=self.agent.parent)))
        replace_in(agent / "SKILL.md", "description: Writes a weekly sales report from last week's orders.", "description: " + "x" * 1025)
        self.assertIn("description", errors(validator.validate_workspace(agent)))
        (agent / "SKILL.md").write_text("# No frontmatter\n")
        self.assertIn("frontmatter", errors(validator.validate_workspace(agent)))

    def test_missing_skill_or_stages(self):
        (self.agent / "SKILL.md").unlink()
        self.assertIn("missing-skill", errors(self.check()))
        agent = make_workspace(Path(tempfile.mkdtemp(dir=self.agent.parent)))
        (agent / "stages/03-report/CONTEXT.md").unlink()
        self.assertIn("missing-contract", errors(validator.validate_workspace(agent)))

    def test_placeholders_and_questions_must_match(self):
        replace_in(self.agent / "shared/shop.md", "{{SHOP_NAME}}", "{{SHOP_NAME}} in {{CITY}}")
        self.assertIn("placeholder", errors(self.check()))

    def test_a_question_whose_placeholder_was_filled_is_only_a_warning(self):
        replace_in(self.agent / "shared/shop.md", "{{SHOP_NAME}}", "Toko Rafa")
        issues = self.check()
        self.assertEqual(errors(issues), [])
        self.assertIn("question", warnings(issues))

    def test_placeholders_shown_as_code_examples_are_not_placeholders(self):
        replace_in(self.agent / "stages/02-analyse/references/rules.md", "A change", "Write `{{EXAMPLE}}` like this. A change")
        self.assertEqual(errors(self.check()), [])

    def test_conditionals_wrap_whole_sections(self):
        (self.agent / "shared/extra.md").write_text("# Extra\n\nKeep {{?OPTIONAL}}this{{/OPTIONAL}} inline.\n")
        self.assertIn("conditional", errors(self.check()))
        agent = make_workspace(Path(tempfile.mkdtemp(dir=self.agent.parent)))
        (agent / "shared/extra.md").write_text("# Extra\n\n{{?OPTIONAL}}\n\n## Optional part\n\nText.\n\n{{/OPTIONAL}}\n")
        self.assertNotIn("conditional", errors(validator.validate_workspace(agent)))

    def test_icm_layer_0_and_1_are_expected_but_only_warned_about(self):
        (self.agent / "AGENTS.md").unlink()
        (self.agent / "CONTEXT.md").unlink()
        issues = self.check()
        self.assertEqual(errors(issues), [], "an older workspace still runs")
        self.assertEqual(warnings(issues), ["missing-layer0", "missing-layer1"])
        (self.agent / "CLAUDE.md").unlink()
        missing = sorted(issue.path for issue in self.check() if issue.check == "missing-layer0")
        self.assertEqual(missing, ["AGENTS.md", "CLAUDE.md"])

    def test_claude_md_imports_agents_md_or_matches_it(self):
        (self.agent / "CLAUDE.md").write_text((self.agent / "AGENTS.md").read_text())
        self.assertEqual(self.check(), [], "a full copy is fine too")
        (self.agent / "CLAUDE.md").write_text("# Something else\n")
        self.assertEqual(warnings(self.check()), ["layer0-differs"])

    def test_layer_0_stays_a_short_routing_table(self):
        (self.agent / "AGENTS.md").write_text("# Weekly\n" + "| Task | Go To |\n" * 50)
        lengths = [issue.path for issue in self.check() if issue.check == "length"]
        self.assertEqual(lengths, ["AGENTS.md"], "50 lines is the limit for Layer 0, not 80")

    def test_quality_warnings(self):
        (self.agent / "stages/02-analyse/references/long.md").write_text("line\n" * 201)
        (self.agent / "shared/Shop Notes.md").write_text("A dash — here.\n")
        replace_in(self.agent / "stages/03-report/CONTEXT.md", "`02-analyse/output/`", "`01-collect/output/`")
        issues = self.check()
        self.assertEqual(errors(issues), [])
        self.assertEqual(warnings(issues), ["em-dash", "handoff", "length", "naming"])


class ReaderTests(unittest.TestCase):
    def test_frontmatter_reads_simple_values_and_quotes(self):
        self.assertEqual(validator.frontmatter("---\nname: a\ndescription: \"b: c\"\n---\nbody"), {"name": "a", "description": "b: c"})
        self.assertIsNone(validator.frontmatter("---\nname: a\n"), "unclosed")
        self.assertIsNone(validator.frontmatter("name: a"))

    def test_table_reads_header_and_rows(self):
        columns, rows = validator.table("text\n| A | B |\n|---|:-:|\n| 1 | `x` |\n| 2 | y |\nafter")
        self.assertEqual(columns, ["a", "b"])
        self.assertEqual(rows, [["1", "`x`"], ["2", "y"]])
        self.assertEqual(validator.table("no table"), ([], []))

    def test_sections_ignore_headings_inside_code(self):
        found = validator.sections("## Inputs\na\n```\n## Not a heading\n```\n## Outputs\nb")
        self.assertEqual(sorted(found), ["inputs", "outputs"])
