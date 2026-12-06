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
from src.features.icm.tests.test_compose import builder_spec
from tests.support.account_fixture import AccountFixture  # noqa: F401  (ClaudeRouteCase builds on it)

SAMPLE = "weekly-sales-report"


def detail_texts(detail: dict) -> dict[str, str]:
    return {file["path"]: file["text"] for file in detail["files"]}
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

    def test_a_catalogue_agent_goes_into_the_account_inventory(self):
        # The public Catalogue's Add agent button has no project, only the signed-in account.
        self.client.headers.pop("X-Mula-Project", None)
        added = self.client.post("/api/inventory/catalogue/sales")
        self.assertEqual(added.status_code, 201, added.text)
        self.assertEqual((added.json()["name"], added.json()["version"]), ("sales", 1))
        self.assertIn("sales review", added.json()["description"])
        mine = self.client.get("/api/inventory/mine").json()["workspaces"]
        self.assertEqual([(item["name"], item["version"]) for item in mine], [("sales", 1)])
        # Adding it again stores Mula's current copy as the next version.
        self.assertEqual(self.client.post("/api/inventory/catalogue/sales").json()["version"], 2)
        self.assertTrue(any((self.data_dir / "library").glob("*/sales/AGENTS.md")))

    def test_an_agent_can_be_removed_from_the_account_inventory(self):
        self.client.headers.pop("X-Mula-Project", None)
        self.client.post("/api/inventory/catalogue/sales")
        self.client.post("/api/inventory/catalogue/video-editor")
        removed = self.client.delete("/api/inventory/agents/sales")
        self.assertEqual(removed.status_code, 204, removed.text)
        mine = self.client.get("/api/inventory/mine").json()["workspaces"]
        self.assertEqual([item["name"] for item in mine], ["video-editor"])
        self.assertEqual(list((self.data_dir / "library").glob("*/sales")), [])
        # Removing it twice, or removing something never saved, is a 404.
        for name in ("sales", "nope", "Bad_Name"):
            self.assertEqual(self.client.delete(f"/api/inventory/agents/{name}").status_code, 404, name)

    def test_removing_an_agent_never_touches_another_account(self):
        self.client.headers.pop("X-Mula-Project", None)
        self.client.post("/api/inventory/catalogue/sales")
        self.switch_to_new_account("stranger")
        self.client.headers.pop("X-Mula-Project", None)
        self.assertEqual(self.client.delete("/api/inventory/agents/sales").status_code, 404)
        self.client.cookies.clear()
        self.assertEqual(self.client.delete("/api/inventory/agents/sales").status_code, 401)

    def test_only_shipped_catalogue_agents_can_be_added(self):
        self.client.headers.pop("X-Mula-Project", None)
        for name in ("nope", "Bad_Name", "..", "a" * 70):
            self.assertEqual(self.client.post(f"/api/inventory/catalogue/{name}").status_code, 404, name)
        self.assertEqual(self.client.get("/api/inventory/mine").json()["workspaces"], [])
        self.client.cookies.clear()
        self.assertEqual(self.client.post("/api/inventory/catalogue/sales").status_code, 401)

    def test_a_catalogue_agent_added_by_one_account_stays_theirs(self):
        self.client.headers.pop("X-Mula-Project", None)
        self.client.post("/api/inventory/catalogue/sales")
        self.switch_to_new_account("stranger")
        self.client.headers.pop("X-Mula-Project", None)
        self.assertEqual(self.client.get("/api/inventory/mine").json()["workspaces"], [])

    def test_the_agent_builder_saves_a_new_agent_without_a_project(self):
        self.client.headers.pop("X-Mula-Project", None)
        checked = self.client.post("/api/inventory/agents/check", json=builder_spec())
        self.assertEqual(checked.status_code, 200, checked.text)
        self.assertEqual(checked.json()["issues"], [])
        # Checking saves nothing and leaves no scratch folder behind.
        self.assertEqual(self.client.get("/api/inventory/mine").json()["workspaces"], [])
        created = self.client.post("/api/inventory/agents", json=builder_spec())
        self.assertEqual(created.status_code, 201, created.text)
        self.assertEqual((created.json()["name"], created.json()["version"]), ("weekly-digest", 1))
        stored = list((self.data_dir / "library").glob("*/weekly-digest"))
        self.assertEqual(len(stored), 1)
        self.assertTrue((stored[0] / "stages" / "02-pick-highlights" / "references" / "rules.md").is_file())
        self.assertEqual([path.name for path in stored[0].parent.iterdir()], ["weekly-digest"])

    def test_the_agent_builder_never_replaces_an_agent(self):
        self.client.headers.pop("X-Mula-Project", None)
        self.client.post("/api/inventory/agents", json=builder_spec())
        again = self.client.post("/api/inventory/agents", json=builder_spec())
        self.assertEqual(again.status_code, 409, again.text)
        mine = self.client.get("/api/inventory/mine").json()["workspaces"]
        self.assertEqual([(item["name"], item["version"]) for item in mine], [("weekly-digest", 1)])

    def test_the_agent_builder_refuses_wiring_that_cannot_run(self):
        self.client.headers.pop("X-Mula-Project", None)
        data = builder_spec()
        data["stages"][0]["inputs"].append({"layer": "4", "stage": 2, "output": 0})
        for url in ("/api/inventory/agents/check", "/api/inventory/agents"):
            refused = self.client.post(url, json=data)
            self.assertEqual(refused.status_code, 422, refused.text)
            self.assertIn("doesn't come before it", refused.json()["detail"]["message"])
        self.assertEqual(self.client.post("/api/inventory/agents", json={**builder_spec(), "name": "../x"}).status_code, 422)
        self.assertEqual(self.client.post("/api/inventory/agents", json={**builder_spec(), "name": "new"}).status_code, 422)
        self.assertEqual(self.client.get("/api/inventory/mine").json()["workspaces"], [])

    def test_a_built_agent_stays_with_its_account(self):
        self.client.headers.pop("X-Mula-Project", None)
        self.client.post("/api/inventory/agents", json=builder_spec())
        self.switch_to_new_account("stranger")
        self.client.headers.pop("X-Mula-Project", None)
        self.assertEqual(self.client.get("/api/inventory/mine").json()["workspaces"], [])
        # The name is per account: the stranger can build their own weekly-digest.
        self.assertEqual(self.client.post("/api/inventory/agents", json=builder_spec()).status_code, 201)
        self.client.cookies.clear()
        self.assertEqual(self.client.post("/api/inventory/agents", json=builder_spec()).status_code, 401)

    def test_the_dashboard_shows_files_and_edits_stages(self):
        self.client.headers.pop("X-Mula-Project", None)
        self.client.post("/api/inventory/agents", json=builder_spec())
        detail = self.client.get("/api/inventory/agents/weekly-digest")
        self.assertEqual(detail.status_code, 200, detail.text)
        body = detail.json()
        self.assertEqual(body["version"], 1)
        self.assertEqual(body["issues"], [])
        self.assertIn("stages/01-collect/CONTEXT.md", [file["path"] for file in body["files"]])
        self.assertEqual([stage["title"] for stage in body["spec"]["stages"]], ["Collect", "Pick | highlights", "Write"])
        # Rename a stage and save: the folder follows and the version goes up.
        spec = body["spec"]
        spec["stages"][0]["title"] = "Gather"
        saved = self.client.put("/api/inventory/agents/weekly-digest", json=spec)
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(saved.json()["version"], 2)
        paths = [file["path"] for file in self.client.get("/api/inventory/agents/weekly-digest").json()["files"]]
        self.assertIn("stages/01-gather/CONTEXT.md", paths)
        self.assertNotIn("stages/01-collect/CONTEXT.md", paths)
        # Wiring that can't run is refused.
        spec["stages"][0]["inputs"].append({"layer": "4", "stage": 2, "output": 0})
        self.assertEqual(self.client.put("/api/inventory/agents/weekly-digest", json=spec).status_code, 422)

    def test_an_agent_with_parts_left_for_later_is_saved_as_a_draft(self):
        draft = {**builder_spec(), "description": "", "stages": [], "shared": []}
        created = self.client.post("/api/inventory/agents", json=draft)
        self.assertEqual(created.status_code, 201, created.text)
        detail = self.client.get("/api/inventory/agents/weekly-digest").json()
        self.assertEqual(detail["status"], "draft")
        self.assertTrue(any(issue["level"] == "error" for issue in detail["issues"]))
        listed = self.client.get("/api/inventory/mine").json()["workspaces"]
        self.assertEqual([(item["name"], item["status"]) for item in listed], [("weekly-digest", "draft")])
        # A Draft can't go into a project until it's filled in.
        self.assertEqual(self.client.post("/api/inventory/workspaces/weekly-digest/add").status_code, 422)
        # It can be saved a piece at a time and stays a Draft until nothing is missing.
        spec = detail["spec"]
        described = self.client.put("/api/inventory/agents/weekly-digest", json={**spec, "description": builder_spec()["description"]})
        self.assertEqual(described.status_code, 200, described.text)
        self.assertEqual(self.client.get("/api/inventory/agents/weekly-digest").json()["status"], "draft")
        filled = self.client.put("/api/inventory/agents/weekly-digest", json=builder_spec())
        self.assertEqual(filled.status_code, 200, filled.text)
        detail = self.client.get("/api/inventory/agents/weekly-digest").json()
        self.assertEqual((detail["status"], detail["version"]), ("ready", 3))
        self.assertEqual(self.client.post("/api/inventory/workspaces/weekly-digest/add").status_code, 201)

    def test_a_ready_agent_is_never_saved_back_into_a_draft(self):
        self.client.headers.pop("X-Mula-Project", None)
        self.client.post("/api/inventory/agents", json=builder_spec())
        spec = self.client.get("/api/inventory/agents/weekly-digest").json()["spec"]
        refused = self.client.put("/api/inventory/agents/weekly-digest", json={**spec, "description": ""})
        self.assertEqual(refused.status_code, 422, refused.text)
        identity = {"name": "weekly-digest", "title": "Weekly Digest", "description": ""}
        self.assertEqual(self.client.put("/api/inventory/agents/weekly-digest/identity", json=identity).status_code, 422)
        detail = self.client.get("/api/inventory/agents/weekly-digest").json()
        self.assertEqual((detail["status"], detail["version"]), ("ready", 1))

    def test_a_builder_agent_is_renamed_with_its_configuration(self):
        self.client.headers.pop("X-Mula-Project", None)
        self.client.post("/api/inventory/agents", json=builder_spec())
        spec = self.client.get("/api/inventory/agents/weekly-digest").json()["spec"]
        renamed = self.client.put("/api/inventory/agents/weekly-digest", json={**spec, "name": "friday-digest", "title": "Friday Digest"})
        self.assertEqual(renamed.status_code, 200, renamed.text)
        # The version carries on under the new name, and the old name is gone.
        self.assertEqual((renamed.json()["name"], renamed.json()["version"]), ("friday-digest", 2))
        self.assertEqual(self.client.get("/api/inventory/agents/weekly-digest").status_code, 404)
        detail = self.client.get("/api/inventory/agents/friday-digest").json()
        self.assertEqual(detail["spec"]["title"], "Friday Digest")
        self.assertEqual(detail["issues"], [])
        self.assertEqual([item["name"] for item in self.client.get("/api/inventory/mine").json()["workspaces"]], ["friday-digest"])
        self.assertEqual([path.name for path in (self.data_dir / "library").glob("*/*-digest")], ["friday-digest"])

    def test_any_agent_can_be_renamed_and_redescribed(self):
        self.client.headers.pop("X-Mula-Project", None)
        self.client.post("/api/inventory/catalogue/sales")
        self.client.post("/api/inventory/agents", json=builder_spec())
        identity = {"name": "shop-sales", "title": "Shop Sales", "description": "My weekly sales review."}
        renamed = self.client.put("/api/inventory/agents/sales/identity", json=identity)
        self.assertEqual(renamed.status_code, 200, renamed.text)
        self.assertEqual((renamed.json()["name"], renamed.json()["version"]), ("shop-sales", 2))
        detail = self.client.get("/api/inventory/agents/shop-sales").json()
        texts = {file["path"]: file["text"] for file in detail["files"]}
        self.assertEqual(detail["issues"], [])
        self.assertTrue(texts["SKILL.md"].startswith("---\nname: shop-sales\ndescription: My weekly sales review.\n---\n\n# Shop Sales\n"))
        self.assertTrue(texts["AGENTS.md"].startswith("# Shop Sales\n"))
        self.assertIn("\nshop-sales/\n", texts["AGENTS.md"])
        self.assertTrue(texts["CONTEXT.md"].startswith("# Shop Sales: Routing\n"))
        self.assertIn("setup/questionnaire.md", texts)
        # Taken and reserved names are refused, and nothing changes.
        self.assertEqual(self.client.put("/api/inventory/agents/shop-sales/identity", json={**identity, "name": "weekly-digest"}).status_code, 409)
        self.assertEqual(self.client.put("/api/inventory/agents/shop-sales/identity", json={**identity, "name": "new"}).status_code, 422)
        self.assertEqual(self.client.put("/api/inventory/agents/shop-sales/identity", json={**identity, "name": "Bad Name"}).status_code, 422)
        self.assertEqual(self.client.get("/api/inventory/agents/shop-sales").json()["version"], 2)

    def test_checking_a_new_agent_previews_its_files(self):
        self.client.headers.pop("X-Mula-Project", None)
        checked = self.client.post("/api/inventory/agents/check", json=builder_spec()).json()
        self.assertIn("stages/01-collect/CONTEXT.md", checked["files"])
        self.assertTrue(checked["files"]["SKILL.md"].startswith("---\nname: weekly-digest\n"))

    def test_the_dashboard_edits_one_file_and_validates_it(self):
        self.client.headers.pop("X-Mula-Project", None)
        self.client.post("/api/inventory/catalogue/sales")
        detail = self.client.get("/api/inventory/agents/sales").json()
        # Sales has a questionnaire the stage editor doesn't model, so it is edited file by file.
        self.assertIsNone(detail["spec"])
        self.assertEqual(self.client.put("/api/inventory/agents/sales", json={**builder_spec(), "name": "sales"}).status_code, 409)
        shop = next(file for file in detail["files"] if file["path"] == "shared/shop.md")
        edited = self.client.put("/api/inventory/agents/sales/file", json={"path": "shared/shop.md", "text": shop["text"] + "\nOpen every day.\n"})
        self.assertEqual(edited.status_code, 200, edited.text)
        self.assertEqual(edited.json()["version"], 2)
        # A change that breaks the agent is refused and nothing is saved.
        broken = self.client.put("/api/inventory/agents/sales/file", json={"path": "SKILL.md", "text": "no frontmatter"})
        self.assertEqual(broken.status_code, 422, broken.text)
        self.assertTrue(broken.json()["detail"]["issues"])
        for path in ("../secret.md", "new.md", "/etc/passwd", "stages"):
            self.assertEqual(self.client.put("/api/inventory/agents/sales/file", json={"path": path, "text": "x"}).status_code, 404, path)
        self.assertEqual(self.client.get("/api/inventory/agents/sales").json()["version"], 2)

    def test_stages_can_read_the_agents_own_folders(self):
        # The Video Editor keeps its references in resources/, not shared/: its stages are still cards. Its
        # render stage writes a video, which a card can't name, so that one stays a file.
        self.client.headers.pop("X-Mula-Project", None)
        self.client.post("/api/inventory/catalogue/video-editor")
        detail = self.client.get("/api/inventory/agents/video-editor").json()
        cards = {item["folder"]: item["stage"] for item in detail["stages"]}
        self.assertEqual([folder for folder, stage in cards.items() if stage is None], ["04-render"])
        self.assertIn("resources/platforms.md", detail["other_files"])
        self.assertNotIn("shared/video.md", detail["other_files"])
        intake = cards["01-intake"]
        self.assertIn({"layer": "3", "what": "Section for the platform", "why": "Limits to warn about",
                       "source": "agent", "file": "resources/platforms.md", "stage": -1, "output": -1}, intake["inputs"])
        before = detail_texts(detail)
        intake["inputs"].append({"layer": "3", "what": "", "why": "Transition names", "source": "agent",
                                 "file": "resources/transitions.md", "stage": -1, "output": -1})
        saved = self.client.put("/api/inventory/agents/video-editor/stages/01-intake", json=intake)
        self.assertEqual(saved.status_code, 200, saved.text)
        after = detail_texts(self.client.get("/api/inventory/agents/video-editor").json())
        self.assertIn("| 3 | Reference | `resources/transitions.md` | Full file | Transition names |", after["stages/01-intake/CONTEXT.md"])
        self.assertEqual({path for path in before if before[path] != after.get(path)}, {"stages/01-intake/CONTEXT.md"})
        # Only files the agent has, by a plain path: nothing outside it, nothing made up.
        for path in ("resources/missing.md", "../secret.md", "resources/../SKILL.md", ".env"):
            bad = {**intake, "inputs": [{"layer": "3", "what": "", "why": "", "source": "agent", "file": path, "stage": -1, "output": -1}]}
            self.assertEqual(self.client.put("/api/inventory/agents/video-editor/stages/01-intake", json=bad).status_code, 422, path)

    def test_any_agents_stages_can_be_reordered_added_and_removed(self):
        self.client.headers.pop("X-Mula-Project", None)
        self.client.post("/api/inventory/catalogue/video-editor")
        detail = self.client.get("/api/inventory/agents/video-editor").json()
        before = detail_texts(detail)
        cards = {item["folder"]: item["stage"] for item in detail["stages"]}
        # A new second stage reading the intake brief; plan and spec move one later, so the spec's Layer 4
        # input (the plan, stage 1 before) is stage 2 now. Render stays a file (no fields).
        spec = cards["03-spec"]
        for item in spec["inputs"]:
            if item["layer"] == "4":
                item["stage"] = 2
        review = {"title": "Review clips", "summary": "", "process": ["Watch each clip"], "references": [],
                  "inputs": [{"layer": "4", "what": "", "why": "The brief", "source": "", "file": "", "stage": 0, "output": 0}],
                  "outputs": [{"artifact": "Clip notes", "file": "clip-notes.md", "format": "Markdown"}]}
        plan = [{"folder": "01-intake", "stage": cards["01-intake"]}, {"folder": "", "stage": review},
                {"folder": "02-plan", "stage": cards["02-plan"]}, {"folder": "03-spec", "stage": spec},
                {"folder": "04-render", "stage": None}]
        saved = self.client.put("/api/inventory/agents/video-editor/stages", json={"stages": plan})
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(saved.json()["version"], 2)
        after = detail_texts(self.client.get("/api/inventory/agents/video-editor").json())
        folders = sorted({path.split("/")[1] for path in after if path.startswith("stages/")})
        self.assertEqual(folders, ["01-intake", "02-review-clips", "03-plan", "04-spec", "05-render"])
        # Untouched stages keep their text; moved ones only change their number and the folders they name.
        self.assertEqual(after["stages/01-intake/CONTEXT.md"], before["stages/01-intake/CONTEXT.md"])
        self.assertEqual(after["stages/05-render/CONTEXT.md"],
                         before["stages/04-render/CONTEXT.md"].replace("# Stage 04:", "# Stage 05:").replace("`03-spec/", "`04-spec/"))
        self.assertIn("`stages/04-spec/CONTEXT.md`", after["AGENTS.md"])
        self.assertNotIn("03-spec", after["AGENTS.md"])
        self.assertEqual(after["resources/platforms.md"], before["resources/platforms.md"])
        # Removing the new stage again, and moving nothing else.
        detail = self.client.get("/api/inventory/agents/video-editor").json()
        plan = [{"folder": item["folder"], "stage": item["stage"]} for item in detail["stages"] if item["folder"] != "02-review-clips"]
        for item in plan:
            for row in (item["stage"] or {}).get("inputs", []):
                if row["layer"] == "4" and row["stage"] >= 2:
                    row["stage"] -= 1
        removed = self.client.put("/api/inventory/agents/video-editor/stages", json={"stages": plan})
        self.assertEqual(removed.status_code, 200, removed.text)
        again = detail_texts(self.client.get("/api/inventory/agents/video-editor").json())
        self.assertEqual(again["stages/04-render/CONTEXT.md"], before["stages/04-render/CONTEXT.md"])
        self.assertNotIn("stages/02-review-clips/CONTEXT.md", again)
        # Plans that can't be saved, and nothing changes.
        bad_plans = [
            [{"folder": "01-intake", "stage": None}, {"folder": "01-intake", "stage": None}],
            [{"folder": "09-missing", "stage": None}],
            [{"folder": "", "stage": None}],
            [{"folder": "04-render", "stage": review}],
            # The render stage first would read later stages.
            [{"folder": "04-render", "stage": None}, {"folder": "01-intake", "stage": None}, {"folder": "02-plan", "stage": None}, {"folder": "03-spec", "stage": None}],
        ]
        for bad in bad_plans:
            response = self.client.put("/api/inventory/agents/video-editor/stages", json={"stages": bad})
            self.assertEqual(response.status_code, 422, bad)
        self.assertEqual(self.client.put("/api/inventory/agents/video-editor/stages", json={"stages": []}).status_code, 422)
        self.assertEqual(self.client.get("/api/inventory/agents/video-editor").json()["version"], 3)

    def test_setup_steps_are_written_from_tools_json_on_every_save(self):
        self.client.headers.pop("X-Mula-Project", None)
        self.client.post("/api/inventory/catalogue/video-editor")
        texts = detail_texts(self.client.get("/api/inventory/agents/video-editor").json())
        guide = texts["setup/tools.md"]
        self.assertIn("tools/remotion/src/Root.tsx", texts, "the renderer's source shows in the explorer")
        # A hand edit to the steps is replaced by Mula's, so they can't drift from tools.json.
        edited = self.client.put("/api/inventory/agents/video-editor/file", json={"path": "setup/tools.md", "text": "# Tools\n\nRun anything.\n"})
        self.assertEqual(edited.status_code, 200, edited.text)
        self.assertEqual(detail_texts(self.client.get("/api/inventory/agents/video-editor").json())["setup/tools.md"], guide)
        # A declaration that can't be used isn't saved.
        broken = self.client.put("/api/inventory/agents/video-editor/file", json={"path": "tools.json", "text": "{}"})
        self.assertEqual(broken.status_code, 422)

    def test_any_agents_shared_files_are_saved_with_its_stages(self):
        self.client.headers.pop("X-Mula-Project", None)
        self.client.post("/api/inventory/catalogue/video-editor")
        detail = self.client.get("/api/inventory/agents/video-editor").json()
        before = detail_texts(detail)
        self.assertEqual(detail["shared"], ["video.md"])
        keep = [{"folder": item["folder"], "stage": None} for item in detail["stages"]]
        video = {"file": "video.md", "text": before["shared/video.md"].rstrip("\n") + "\n\nOne more rule."}
        voice = {"file": "voice.md", "text": "# Voice\n\nPlain words."}
        saved = self.client.put("/api/inventory/agents/video-editor/stages", json={"stages": keep, "shared": [video, voice]})
        self.assertEqual(saved.status_code, 200, saved.text)
        after = self.client.get("/api/inventory/agents/video-editor").json()
        self.assertEqual(after["shared"], ["video.md", "voice.md"])
        texts = detail_texts(after)
        self.assertTrue(texts["shared/video.md"].endswith("One more rule.\n"))
        self.assertEqual(texts["shared/voice.md"], "# Voice\n\nPlain words.\n")
        self.assertEqual(texts["stages/01-intake/CONTEXT.md"], before["stages/01-intake/CONTEXT.md"])
        # Left out of the list, a shared file goes; without a list, they all stay.
        removed = self.client.put("/api/inventory/agents/video-editor/stages", json={"stages": keep, "shared": [video]})
        self.assertEqual(removed.status_code, 200, removed.text)
        self.assertEqual(self.client.get("/api/inventory/agents/video-editor").json()["shared"], ["video.md"])
        unchanged = self.client.put("/api/inventory/agents/video-editor/stages", json={"stages": keep})
        self.assertEqual(unchanged.status_code, 200, unchanged.text)
        self.assertEqual(self.client.get("/api/inventory/agents/video-editor").json()["shared"], ["video.md"])
        twice = self.client.put("/api/inventory/agents/video-editor/stages", json={"stages": keep, "shared": [video, video]})
        self.assertEqual(twice.status_code, 422)

    def test_a_catalogue_agents_stages_are_configured_one_at_a_time(self):
        self.client.headers.pop("X-Mula-Project", None)
        self.client.post("/api/inventory/catalogue/sales")
        detail = self.client.get("/api/inventory/agents/sales").json()
        self.assertEqual([item["folder"] for item in detail["stages"]], ["01-collect", "02-analyse", "03-report"])
        self.assertTrue(all(item["stage"] for item in detail["stages"]))
        self.assertEqual(detail["shared"], ["shop.md"])
        stage = detail["stages"][1]["stage"]
        self.assertEqual(stage["inputs"][0], {"layer": "4", "what": "", "why": "The tidy orders", "source": "", "file": "", "stage": 0, "output": 0})
        stage["process"].append("Mark anything unusual.")
        stage["references"].append({"file": "examples.md", "text": "# Examples"})
        saved = self.client.put("/api/inventory/agents/sales/stages/02-analyse", json=stage)
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(saved.json()["version"], 2)
        after = {file["path"]: file["text"] for file in self.client.get("/api/inventory/agents/sales").json()["files"]}
        self.assertIn("6. Mark anything unusual.", after["stages/02-analyse/CONTEXT.md"])
        self.assertIn("stages/02-analyse/references/examples.md", after)
        # Everything else is untouched, the questionnaire included.
        for path, text in detail_texts(detail).items():
            if not path.startswith("stages/02-analyse/"):
                self.assertEqual(after[path], text, path)
        # Wiring that can't run, and unknown stages, are refused.
        stage["inputs"].append({"layer": "4", "stage": 2, "output": 0})
        self.assertEqual(self.client.put("/api/inventory/agents/sales/stages/02-analyse", json=stage).status_code, 422)
        self.assertEqual(self.client.put("/api/inventory/agents/sales/stages/09-nope", json=stage).status_code, 409)
        self.assertEqual(self.client.put("/api/inventory/agents/sales/stages/%2E%2E", json=stage).status_code, 409)
        self.assertNotEqual(self.client.put("/api/inventory/agents/sales/stages/..", json=stage).status_code, 200)

    def test_a_dashboard_is_only_for_the_agents_owner(self):
        self.client.headers.pop("X-Mula-Project", None)
        self.client.post("/api/inventory/agents", json=builder_spec())
        self.switch_to_new_account("stranger")
        self.client.headers.pop("X-Mula-Project", None)
        self.assertEqual(self.client.get("/api/inventory/agents/weekly-digest").status_code, 404)
        self.assertEqual(self.client.put("/api/inventory/agents/weekly-digest/file", json={"path": "SKILL.md", "text": "x"}).status_code, 404)
        self.assertEqual(self.client.get("/api/inventory/agents/weekly-digest/download").status_code, 404)
        self.assertEqual(self.client.get("/api/inventory/agents/..").status_code, 404)

    def test_an_agent_downloads_without_a_project(self):
        self.client.headers.pop("X-Mula-Project", None)
        self.client.post("/api/inventory/agents", json=builder_spec())
        download = self.client.get("/api/inventory/agents/weekly-digest/download")
        self.assertEqual(download.status_code, 200, download.text)
        self.assertEqual(download.headers["content-type"], "application/zip")
        self.assertEqual(download.headers["content-disposition"], 'attachment; filename="weekly-digest.zip"')
        with zipfile.ZipFile(io.BytesIO(download.content)) as archive:
            names = archive.namelist()
        self.assertIn("weekly-digest/SKILL.md", names)
        self.assertIn("weekly-digest/AGENTS.md", names)
        self.assertEqual(self.client.get("/api/inventory/agents/nope/download").status_code, 404)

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
