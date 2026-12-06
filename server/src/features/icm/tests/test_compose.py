"""The agent builder's generator: what the owner writes per layer becomes a valid ICM agent."""

import copy
import tempfile
import unittest
from pathlib import Path

from pydantic import ValidationError

from src.features.icm import compose, validator


def builder_spec() -> dict:
    """What /agents/new sends for a small three-stage agent, with every kind of input."""
    return {
        "name": "weekly-digest",
        "title": "Weekly Digest",
        "description": "Turns the week's notes into a short digest for the team.",
        "purpose": "Collects the week's notes, picks what matters and writes a digest.",
        "overview": "Run the stages in order; each reads the one before it.",
        "shared": [{"file": "voice.md", "text": "# Voice\n\nPlain words, short sentences."}],
        "stages": [
            {"title": "Collect", "summary": "Gather the notes.",
             "inputs": [{"layer": "user", "what": "This week's notes", "why": "The raw material"}],
             "process": ["Ask for the notes", "List them by day"],
             "outputs": [{"artifact": "Notes list", "file": "notes.md", "format": "Markdown list"}]},
            {"title": "Pick | highlights", "summary": "",
             "inputs": [{"layer": "4", "stage": 0, "output": 0, "why": "The notes to pick from"},
                        {"layer": "3", "source": "stage", "file": "rules.md", "what": "All rules"}],
             "process": ["Mark the three most important notes"],
             "outputs": [{"artifact": "Highlights", "file": "highlights.md"}],
             "references": [{"file": "rules.md", "text": "# Rules\n\nNewest first."}]},
            {"title": "Write", "summary": "Write the digest.",
             "inputs": [{"layer": "4", "stage": 1, "output": 0},
                        {"layer": "3", "source": "shared", "file": "voice.md"}],
             "process": ["Write one paragraph per highlight"],
             "outputs": [{"artifact": "Digest", "file": "digest.md"}]},
        ],
    }


def composed(data: dict) -> dict[str, str]:
    return compose.compose(compose.AgentSpec.model_validate(data), today="2026-12-06")


class ComposeTests(unittest.TestCase):
    def test_every_layer_becomes_its_file(self):
        files = composed(builder_spec())
        self.assertEqual(sorted(files), [
            "AGENTS.md", "CLAUDE.md", "CONTEXT.md", "SKILL.md", "shared/voice.md",
            "stages/01-collect/CONTEXT.md",
            "stages/02-pick-highlights/CONTEXT.md", "stages/02-pick-highlights/references/rules.md",
            "stages/03-write/CONTEXT.md",
        ])
        self.assertEqual(files["CLAUDE.md"], "@AGENTS.md\n")
        self.assertIn("name: weekly-digest\n", files["SKILL.md"])
        self.assertIn("`shared/voice.md`", files["CONTEXT.md"])

    def test_layer_4_inputs_point_at_the_earlier_stage_output(self):
        files = composed(builder_spec())
        self.assertIn("`01-collect/output/[run-slug]-notes.md`", files["stages/02-pick-highlights/CONTEXT.md"])
        self.assertIn("`stages/02-pick-highlights/references/rules.md`", files["stages/02-pick-highlights/CONTEXT.md"])
        self.assertIn("`02-pick-highlights/output/[run-slug]-highlights.md`", files["stages/03-write/CONTEXT.md"])

    def test_free_text_cannot_break_a_table_or_add_a_heading(self):
        data = builder_spec()
        data["stages"][0]["inputs"][0]["why"] = "line one\n## Injected\n| x |"
        stage = composed(data)["stages/01-collect/CONTEXT.md"]
        self.assertNotIn("\n## Injected", stage)
        self.assertIn("line one ## Injected / x /", stage)

    def test_the_composed_agent_passes_the_validator(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp) / "weekly-digest"
            for relative, text in composed(builder_spec()).items():
                (folder / relative).parent.mkdir(parents=True, exist_ok=True)
                (folder / relative).write_text(text, encoding="utf-8")
            issues = validator.validate_workspace(folder, "weekly-digest")
        self.assertEqual([issue.to_json() for issue in issues], [])

    def test_reordering_the_stages_renumbers_the_folders(self):
        data = builder_spec()
        # Only the first stage reads nothing earlier, so it can move freely when others don't depend on it.
        data["stages"] = [data["stages"][0]]
        data["stages"].insert(0, {"title": "Prepare", "process": ["Get ready"],
                                  "outputs": [{"artifact": "Plan", "file": "plan.md"}]})
        self.assertIn("stages/01-prepare/CONTEXT.md", composed(data))
        self.assertIn("stages/02-collect/CONTEXT.md", composed(data))

    def test_wiring_that_cannot_run_is_refused(self):
        cases = {
            "a stage reading itself": (2, {"layer": "4", "stage": 2, "output": 0}),
            "a stage reading a later one": (0, {"layer": "4", "stage": 1, "output": 0}),
            "a missing output": (2, {"layer": "4", "stage": 0, "output": 5}),
            "a shared file that isn't there": (2, {"layer": "3", "source": "shared", "file": "gone.md"}),
            "a reference the stage lacks": (0, {"layer": "3", "source": "stage", "file": "rules.md"}),
            "a Layer 3 input without a source": (0, {"layer": "3", "file": "rules.md"}),
        }
        for label, (stage, item) in cases.items():
            data = copy.deepcopy(builder_spec())
            data["stages"][stage]["inputs"].append(item)
            with self.assertRaises(compose.ComposeError, msg=label):
                composed(data)

    def test_duplicate_file_names_are_refused(self):
        data = builder_spec()
        data["shared"].append({"file": "voice.md", "text": "again"})
        with self.assertRaises(compose.ComposeError):
            composed(data)
        data = builder_spec()
        data["stages"][0]["outputs"].append({"artifact": "Again", "file": "notes.md"})
        with self.assertRaises(compose.ComposeError):
            composed(data)

    def test_blank_process_steps_are_refused(self):
        data = builder_spec()
        data["stages"][0]["process"] = ["  ", ""]
        with self.assertRaises(compose.ComposeError):
            composed(data)

    def test_a_draft_with_parts_left_for_later_still_composes(self):
        # The new-agent wizard can skip the description and the stages; the agent is then a Draft.
        files = composed({**builder_spec(), "description": "", "stages": [], "shared": []})
        self.assertIn("(none yet)", files["AGENTS.md"])
        self.assertEqual(sorted(files), ["AGENTS.md", "CLAUDE.md", "CONTEXT.md", "SKILL.md"])
        spec, _today = compose.read_back(files)
        self.assertEqual((spec.description, spec.stages), ("", []))

    def test_the_spec_rejects_unsafe_names_and_unknown_fields(self):
        for change in ({"name": "../etc"}, {"name": "Weekly"}, {"extra": True}):
            data = {**builder_spec(), **change}
            with self.assertRaises(ValidationError, msg=str(change)):
                compose.AgentSpec.model_validate(data)
        data = builder_spec()
        data["shared"][0]["file"] = "../secret.md"
        with self.assertRaises(ValidationError):
            compose.AgentSpec.model_validate(data)
        data = builder_spec()
        data["stages"][0]["outputs"][0]["file"] = "run.sh"
        with self.assertRaises(ValidationError):
            compose.AgentSpec.model_validate(data)


class ReadBackTests(unittest.TestCase):
    def test_a_built_agent_reads_back_to_the_same_fields(self):
        spec = compose.AgentSpec.model_validate(builder_spec())
        files = compose.compose(spec, today="2026-12-06")
        read, today = compose.read_back(files)
        self.assertEqual(today, "2026-12-06")
        self.assertEqual(compose.compose(read, today=today), files)
        self.assertEqual(compose.editable_spec(files), read)
        self.assertEqual(read.stages[2].inputs[0].stage, 1)

    def test_without_a_purpose_the_description_opens_agents_and_skill(self):
        data = {**builder_spec(), "purpose": ""}
        files = composed(data)
        description = data["description"]
        self.assertIn(f"\n{description} Last updated: 2026-12-06\n", files["AGENTS.md"])
        self.assertIn(f"\n{description} Start at `AGENTS.md`", files["SKILL.md"])
        read, today = compose.read_back(files)
        self.assertEqual(read.purpose, "", "the same words as the description read back as no purpose")
        self.assertEqual(compose.compose(read, today=today), files)
        # An older agent's own purpose still reads back, so it stays editable as cards.
        self.assertEqual(compose.read_back(composed(builder_spec()))[0].purpose, builder_spec()["purpose"])

    def test_an_agent_with_anything_extra_is_not_stage_editable(self):
        files = composed(builder_spec())
        self.assertIsNone(compose.editable_spec({**files, "setup/questionnaire.md": "# Questions\n"}))
        edited = {**files, "stages/01-collect/CONTEXT.md": files["stages/01-collect/CONTEXT.md"] + "\nA note.\n"}
        self.assertIsNone(compose.editable_spec(edited))
        self.assertIsNone(compose.editable_spec({"SKILL.md": "not frontmatter"}))

    def test_the_catalogue_sales_agent_is_edited_by_file(self):
        folder = Path(__file__).resolve().parents[4] / "icm" / "catalogue" / "sales"
        files = {path.relative_to(folder).as_posix(): path.read_text(encoding="utf-8")
                 for path in folder.rglob("*") if path.is_file()}
        self.assertIsNone(compose.editable_spec(files))


if __name__ == "__main__":
    unittest.main()
