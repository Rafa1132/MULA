"""Workspaces over HTTP: listing, Drafts and Ready, build and run chats, the inventory and uploads.
Chat turns use the stand-in Claude Code."""

import io
import json
import unittest
import zipfile
from unittest.mock import patch
from pathlib import Path

from src.features.claude_code.tests.test_routes import ClaudeRouteCase
from src.features.icm import archive
from src.features.icm.tests.support import make_workspace, replace_in
from tests.support.account_fixture import AccountFixture  # noqa: F401  (ClaudeRouteCase builds on it)

SAMPLE = "weekly-sales-report"
HARNESS_STAGES = ["01-discovery", "02-mapping", "03-scaffolding", "04-questionnaire-design", "05-validation"]


class WorkspaceRouteCase(ClaudeRouteCase):
    def folder(self) -> Path:
        return self.private_folder()

    def add_sample(self, name=SAMPLE) -> Path:
        return make_workspace(self.folder() / ".claude" / "skills", name)

    def upload(self, data: bytes, add=False, client=None):
        url = "/api/inventory/workspaces"
        if add:
            url += "?add=true"
        return (client or self.client).post(url, content=data, headers={"Content-Type": "application/zip"})

    def note(self) -> str:
        argv = self.seen()["argv"]
        return argv[argv.index("--append-system-prompt") + 1]


class ListingTests(WorkspaceRouteCase):
    def test_a_project_starts_empty_with_the_harness_hidden(self):
        listing = self.client.get("/api/workspaces").json()
        self.assertTrue(listing["template"])
        self.assertEqual(listing["workspaces"], [])
        self.assertTrue((self.folder() / "AGENTS.md").is_file())
        self.assertTrue((self.folder() / ".mula/harness/SKILL.md").is_file())
        self.assertFalse((self.folder() / ".claude/skills/agent-builder").exists())

    def test_detail_lists_stages_issues_and_status(self):
        self.add_sample()
        detail = self.client.get(f"/api/workspaces/{SAMPLE}").json()
        self.assertEqual(detail["stages"], ["01-collect", "02-analyse", "03-report"])
        self.assertEqual((detail["issues"], detail["status"]), ([], "ready"))
        self.assertEqual((detail["chats"], detail["builds"]), ([], []))

    def test_unknown_or_bad_names_are_404(self):
        for name in ("nope", "Bad_Name", "..", "a" * 70):
            self.assertEqual(self.client.get(f"/api/workspaces/{name}").status_code, 404, name)

    def test_another_project_never_sees_these_workspaces(self):
        self.add_sample()
        self.switch_to_new_account("stranger")
        self.assertEqual(self.client.get(f"/api/workspaces/{SAMPLE}").status_code, 404)


class DraftTests(WorkspaceRouteCase):
    def test_new_workspace_is_a_draft_until_it_validates(self):
        created = self.client.post("/api/workspaces", json={"name": "monthly-report", "description": "Monthly numbers."})
        self.assertEqual(created.status_code, 201, created.text)
        self.assertEqual((created.json()["status"], created.json()["description"]), ("draft", "Monthly numbers."))
        skill = (self.folder() / ".claude/skills/monthly-report/SKILL.md").read_text()
        self.assertIn("name: monthly-report\n", skill)
        listed = self.client.get("/api/workspaces").json()["workspaces"]
        self.assertEqual([(item["name"], item["status"]) for item in listed], [("monthly-report", "draft")])
        # The harness fills it in; once it validates it is Ready.
        make_workspace(self.data_dir / "built", "monthly-report")
        for path in (self.data_dir / "built" / "monthly-report").rglob("*"):
            if path.is_file():
                target = self.folder() / ".claude/skills/monthly-report" / path.relative_to(self.data_dir / "built" / "monthly-report")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(path.read_bytes())
        self.assertEqual(self.client.get("/api/workspaces/monthly-report").json()["status"], "ready")

    def test_names_descriptions_and_clashes(self):
        self.assertEqual(self.client.post("/api/workspaces", json={"name": "Bad Name"}).status_code, 422)
        self.assertEqual(self.client.post("/api/workspaces", json={"name": "x", "description": "a" * 301}).status_code, 422)
        self.assertEqual(self.client.post("/api/workspaces", json={"name": "x", "description": "---\nname: y"}).status_code, 422)
        self.assertEqual(self.client.post("/api/workspaces", json={"name": "x"}).status_code, 201)
        self.assertEqual(self.client.post("/api/workspaces", json={"name": "x"}).status_code, 409, "never overwrites")
        self.add_sample()
        self.assertEqual(self.client.post("/api/workspaces", json={"name": SAMPLE}).status_code, 409)
        self.assertEqual(self.member_client().post("/api/workspaces", json={"name": "y"}).status_code, 403)

    def test_a_draft_has_no_run_chats(self):
        self.client.post("/api/workspaces", json={"name": "monthly-report"})
        response = self.client.post("/api/agents/operator/chat", json={"message": "go", "stream": True, "workspace": "monthly-report"})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.client.get("/api/chats").json()["chats"], [])


class BuildChatTests(WorkspaceRouteCase):
    def test_a_build_chat_uses_the_harness_and_its_own_notes_folder(self):
        self.client.post("/api/workspaces", json={"name": "monthly-report"})
        chat_id = self.send("Build it", workspace="monthly-report", kind="build")[0]["chat_id"]
        opened = self.client.get(f"/api/chats/{chat_id}").json()
        self.assertEqual((opened["workspace"], opened["kind"]), ("monthly-report", "build"))
        self.assertRegex(opened["run_path"], rf"^icm/monthly-report/builds/\d{{4}}-\d{{2}}-\d{{2}}-{chat_id[:8]}$")
        note = self.note()
        self.assertIn(".mula/harness/SKILL.md", note)
        self.assertIn(".claude/skills/monthly-report/", note)
        self.assertIn(opened["run_path"], note)
        self.assertNotIn("Build it", " ".join(self.seen()["argv"]), "user text never reaches argv")
        status = self.client.get(f"/api/workspaces/chats/{chat_id}").json()
        self.assertEqual([stage["stage"] for stage in status["stages"]], HARNESS_STAGES)
        self.assertEqual((status["kind"], status["status"]), ("build", "draft"))
        detail = self.client.get("/api/workspaces/monthly-report").json()
        self.assertEqual(([chat["id"] for chat in detail["builds"]], detail["chats"]), ([chat_id], []))
        self.assertEqual(self.client.get("/api/workspaces").json()["workspaces"][0]["chats"], 0, "only runs are counted")

    def test_a_ready_workspace_can_be_edited(self):
        self.add_sample()
        chat_id = self.send("Change stage 02", workspace=SAMPLE, kind="build")[0]["chat_id"]
        self.assertEqual(self.client.get(f"/api/workspaces/chats/{chat_id}").json()["status"], "ready")
        self.assertIn(".mula/harness/SKILL.md", self.note())

    def test_build_chats_need_the_harness(self):
        self.add_sample()
        mula = self.folder() / ".mula"
        (mula / "harness" / "stages").rename(mula / "gone")
        with patch("src.features.icm.install.keep_current"):
            response = self.client.post("/api/agents/operator/chat", json={"message": "go", "stream": True, "workspace": SAMPLE, "kind": "build"})
        self.assertEqual(response.status_code, 409)


class RunChatTests(WorkspaceRouteCase):
    def test_a_new_run_chat_has_its_own_folder(self):
        self.add_sample()
        events = self.send("Start this week's report", workspace=SAMPLE)
        chat_id = events[0]["chat_id"]
        opened = self.client.get(f"/api/chats/{chat_id}").json()
        self.assertEqual((opened["workspace"], opened["kind"]), (SAMPLE, "run"))
        run = opened["run_path"]
        self.assertRegex(run, rf"^icm/{SAMPLE}/\d{{4}}-\d{{2}}-\d{{2}}-{chat_id[:8]}$")
        for stage in ("01-collect", "02-analyse", "03-report"):
            self.assertTrue((self.folder() / run / stage / "output").is_dir(), stage)
        note = self.note()
        self.assertIn(f".claude/skills/{SAMPLE}/AGENTS.md", note)
        self.assertIn(run, note)
        self.assertNotIn("Start this week's report", " ".join(self.seen()["argv"]))

    def test_workspace_chats_and_general_chats_are_listed_apart(self):
        self.add_sample()
        run_chat = self.send("Workspace work", workspace=SAMPLE)[0]["chat_id"]
        general_chat = self.send("Just a question")[0]["chat_id"]
        self.assertEqual([chat["id"] for chat in self.client.get("/api/chats").json()["chats"]], [general_chat])
        listed = self.client.get(f"/api/workspaces/{SAMPLE}").json()["chats"]
        self.assertEqual([chat["id"] for chat in listed], [run_chat])
        self.assertEqual([stage["complete"] for stage in listed[0]["stages"]], [False, False, False])
        self.assertEqual(self.client.get("/api/workspaces").json()["workspaces"][0]["chats"], 1)
        self.assertNotIn("--append-system-prompt", self.seen()["argv"], "a general chat has no note")

    def test_a_later_turn_keeps_the_workspace_and_marks_completed_stages(self):
        self.add_sample()
        chat_id = self.send("first", workspace=SAMPLE)[0]["chat_id"]
        run = self.client.get(f"/api/chats/{chat_id}").json()["run_path"]
        (self.folder() / run / "01-collect" / "output" / "orders.md").write_text("orders")
        self.send("second", chat_id=chat_id)
        self.assertIn("--append-system-prompt", self.seen()["argv"])
        status = self.client.get(f"/api/workspaces/chats/{chat_id}").json()
        self.assertEqual([stage["complete"] for stage in status["stages"]], [True, False, False])

    def test_an_unknown_workspace_is_404_and_saves_nothing(self):
        response = self.client.post("/api/agents/operator/chat", json={"message": "hi", "stream": True, "workspace": "nope"})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.client.get("/api/chats").json()["chats"], [])


class InventoryTests(WorkspaceRouteCase):
    def test_save_add_and_versions(self):
        self.add_sample()
        first = self.client.post(f"/api/workspaces/{SAMPLE}/save")
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(first.json()["version"], 1)
        self.assertEqual(self.client.post(f"/api/workspaces/{SAMPLE}/save").json()["version"], 2)
        listing = self.client.get("/api/inventory/workspaces").json()["workspaces"]
        self.assertEqual([(item["name"], item["version"]) for item in listing], [(SAMPLE, 2)])
        found = {item["name"]: item for item in self.client.get("/api/workspaces").json()["workspaces"]}
        self.assertEqual(found[SAMPLE]["inventory_version"], 2)
        # Adding to a project that already has it never overwrites.
        self.assertEqual(self.client.post(f"/api/inventory/workspaces/{SAMPLE}/add").status_code, 409)
        # Another project of the same owner gets a copy.
        self.open_new_project(self.client, "Second shop")
        added = self.client.post(f"/api/inventory/workspaces/{SAMPLE}/add")
        self.assertEqual(added.status_code, 201, added.text)
        self.assertIn(SAMPLE, [item["name"] for item in self.client.get("/api/workspaces").json()["workspaces"]])

    def test_a_workspace_with_errors_or_a_draft_cannot_be_saved(self):
        workspace = self.add_sample()
        (workspace / "stages/02-analyse/references/rules.md").unlink()
        response = self.client.post(f"/api/workspaces/{SAMPLE}/save")
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["detail"]["issues"][0]["check"], "missing-input")
        self.client.post("/api/workspaces", json={"name": "fresh"})
        self.assertEqual(self.client.post("/api/workspaces/fresh/save").status_code, 422)

    def test_download_then_upload_under_a_new_name(self):
        self.add_sample()
        download = self.client.get(f"/api/workspaces/{SAMPLE}/download")
        self.assertEqual(download.headers["content-type"], "application/zip")
        renamed = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(download.content)) as source, zipfile.ZipFile(renamed, "w") as target:
            for name in source.namelist():
                body = source.read(name)
                if name.endswith("SKILL.md"):
                    body = body.replace(b"name: weekly-sales-report", b"name: monthly-report")
                target.writestr(name.replace(SAMPLE, "monthly-report", 1), body)
        response = self.upload(renamed.getvalue(), add=True)
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual((response.json()["name"], response.json()["version"], response.json()["added"]), ("monthly-report", 1, True))
        self.assertTrue((self.folder() / ".claude/skills/monthly-report/SKILL.md").is_file())
        again = self.client.get("/api/inventory/workspaces/monthly-report/download")
        self.assertEqual(again.status_code, 200)

    def test_bad_uploads_are_refused_with_reasons(self):
        bad = io.BytesIO()
        with zipfile.ZipFile(bad, "w") as handle:
            handle.writestr("../evil.md", "x")
        response = self.upload(bad.getvalue())
        self.assertEqual(response.status_code, 422)
        self.assertIn("safe path", response.json()["detail"]["message"])
        self.assertEqual(self.client.post("/api/inventory/workspaces", content=b"x", headers={"Content-Type": "text/plain"}).status_code, 415)
        invalid = make_workspace(self.data_dir / "scratch")
        replace_in(invalid / "stages/03-report/CONTEXT.md", "`output/[run-slug]-report.md`", "`../elsewhere.md`")
        response = self.upload(archive.export_workspace(invalid))
        self.assertEqual(response.status_code, 422)
        self.assertIn("output-outside", [issue["check"] for issue in response.json()["detail"]["issues"]])
        self.assertEqual(self.client.get("/api/inventory/workspaces").json()["workspaces"], [])
        library = self.data_dir / "library"
        leftovers = [path.name for path in library.rglob("*") if path.name.startswith((".upload-", ".incoming-"))]
        self.assertEqual(leftovers, [])

    def test_members_cannot_write(self):
        self.add_sample()
        member = self.member_client()
        self.assertEqual(member.get("/api/workspaces").status_code, 200)
        self.assertEqual(member.post(f"/api/workspaces/{SAMPLE}/save").status_code, 403)
        self.assertEqual(member.post(f"/api/inventory/workspaces/{SAMPLE}/add").status_code, 403)
        self.assertEqual(self.upload(b"x", client=member).status_code, 403)
        self.assertEqual(member.post("/api/icm/template").status_code, 403)

    def test_the_account_inventory_needs_no_project(self):
        # The Workspace page lists the account's agents without choosing a project first.
        self.add_sample()
        self.client.post(f"/api/workspaces/{SAMPLE}/save")
        self.client.headers.pop("X-Mula-Project", None)
        mine = self.client.get("/api/inventory/mine")
        self.assertEqual(mine.status_code, 200, mine.text)
        self.assertEqual([(item["name"], item["version"]) for item in mine.json()["workspaces"]], [(SAMPLE, 1)])
        self.switch_to_new_account("stranger")
        self.client.headers.pop("X-Mula-Project", None)
        self.assertEqual(self.client.get("/api/inventory/mine").json()["workspaces"], [])
        self.client.cookies.clear()
        self.assertEqual(self.client.get("/api/inventory/mine").status_code, 401)

    def test_inventories_are_personal(self):
        self.add_sample()
        self.client.post(f"/api/workspaces/{SAMPLE}/save")
        self.switch_to_new_account("stranger")
        self.assertEqual(self.client.get("/api/inventory/workspaces").json()["workspaces"], [])
        self.assertEqual(self.client.post(f"/api/inventory/workspaces/{SAMPLE}/add").status_code, 404)


class ChosenFolderTests(WorkspaceRouteCase):
    def test_a_chosen_folder_gets_the_template_only_from_the_button(self):
        chosen = self.data_dir / "my-repo"
        chosen.mkdir()
        (chosen / "CLAUDE.md").write_text("mine\n")
        self.assertEqual(self.client.put("/api/claude/folder", json={"path": str(chosen)}).status_code, 200)
        listing = self.client.get("/api/workspaces").json()
        self.assertFalse(listing["template"])
        self.assertEqual(listing["workspaces"], [])
        response = self.client.post("/api/icm/template")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["detail"]["clashes"], ["CLAUDE.md"])
        self.assertEqual((chosen / "CLAUDE.md").read_text(), "mine\n")
        self.assertFalse((chosen / ".mula").exists())
        (chosen / "CLAUDE.md").unlink()
        self.assertEqual(self.client.post("/api/icm/template").status_code, 201)
        self.assertTrue((chosen / ".mula/harness/SKILL.md").is_file())
        self.assertEqual(json.loads(json.dumps(self.client.get("/api/workspaces").json()["template"])), True)
