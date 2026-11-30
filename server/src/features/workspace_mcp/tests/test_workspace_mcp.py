"""The workspace MCP server over real HTTP JSON-RPC, as Codex or Claude Code would call it."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from src.common import config
from src.features.auth import service as accounts
from src.features.chats import service as chats
from src.features.claude_code import service as claude_service
from src.features.connect import lease
from src.features.icm.tests.support import make_workspace
from src.main import app
from src.features.workspace_mcp import files, routes, tools  # after src.main: routes needs the app's import order
from tests.support.account_fixture import AccountFixture
from tests.support.linked_agents import link_agent

SAMPLE = "weekly-sales-report"
ACCEPT = "application/json, text/event-stream"


class McpCase(AccountFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        # Entering the client runs the app's startup, which starts the MCP session manager.
        # The SDK only accepts a localhost Host header (DNS rebinding protection).
        self.mcp = self.enterContext(TestClient(app, base_url="http://127.0.0.1:8000"))
        self.key = self.client.post("/api/connect/keys", json={"label": "laptop"}).json()["secret"]
        # MCP tools need a linked agent (connect/linking.py); the linking tests unlink it themselves.
        link_agent(self.account["id"], "claude")
        link_agent(self.account["id"], "codex")
        self.folder = claude_service.private_folder(self.project["id"])
        self.next_id = 0

    def rpc(self, method, params, key=None, project=None, address="/workspace-mcp/", headers=None):
        self.next_id += 1
        sent = {"Accept": ACCEPT, "Authorization": f"Bearer {key or self.key}", **(headers or {})}
        if project != "":
            sent["X-Mula-Project"] = project or self.project["id"]
        return self.mcp.post(address, json={"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params},
                             headers=sent)

    def call(self, tool, key=None, project=None, address="/workspace-mcp/", headers=None, **arguments):
        """(ok, text) for one tool call."""
        response = self.rpc("tools/call", {"name": tool, "arguments": arguments}, key, project, address, headers)
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()["result"]
        return not result.get("isError", False), result["content"][0]["text"]

    def ok(self, tool, **arguments):
        succeeded, text = self.call(tool, **arguments)
        self.assertTrue(succeeded, text)
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text

    def refused(self, tool, **arguments) -> str:
        succeeded, text = self.call(tool, **arguments)
        self.assertFalse(succeeded, text)
        return text

    def add_sample(self):
        return make_workspace(self.folder / ".claude" / "skills", SAMPLE)

    def teammate(self, role):
        """A second account on this project with `role`, and its own Connect key."""
        other = TestClient(app)
        self.assertEqual(other.post("/api/auth/signup", json={"username": "sari", "password": "long-password-123"}).status_code, 201)
        added = self.client.post("/api/project/members", json={"username": "sari", "role": role})
        self.assertEqual(added.status_code, 201, added.text)
        link_agent(added.json()["account_id"], "claude")
        return other.post("/api/connect/keys", json={"label": "sari's laptop"}).json()["secret"]


class ConnectionTests(McpCase):
    def test_only_a_valid_key_connects(self):
        initialize = {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "codex", "version": "1"}}
        self.assertEqual(self.rpc("initialize", initialize, key="mula_connect_wrong").status_code, 401)
        response = self.rpc("initialize", initialize)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["result"]["serverInfo"]["name"], "mula-workspaces")

    def test_the_tools_and_prompts_are_listed(self):
        tools = {tool["name"] for tool in self.rpc("tools/list", {}).json()["result"]["tools"]}
        self.assertLessEqual({"list_workspaces", "start_run", "write_output", "write_workspace_file", "validate_workspace"}, tools)
        prompts = {prompt["name"] for prompt in self.rpc("prompts/list", {}).json()["result"]["prompts"]}
        self.assertEqual(prompts, {"run_workspace", "build_workspace"})

    def test_the_project_header_is_required_and_checked(self):
        self.assertIn("X-Mula-Project", self.refused("list_workspaces", project=""))
        self.assertIn("not found", self.refused("list_workspaces", project="00000000-0000-0000-0000-000000000000"))

    def test_a_revoked_key_stops_working_at_once(self):
        key_id = self.client.get("/api/connect/keys").json()["keys"][0]["id"]
        self.client.delete(f"/api/connect/keys/{key_id}")
        self.assertEqual(self.rpc("tools/call", {"name": "list_workspaces", "arguments": {}}).status_code, 401)


class ReadingTests(McpCase):
    def test_workspaces_are_listed_and_read(self):
        self.assertIn("no workspaces yet", self.ok("list_workspaces"))
        self.add_sample()
        listing = self.ok("list_workspaces")
        self.assertEqual((listing["role"], listing["workspaces"][0]["name"], listing["workspaces"][0]["status"]), ("owner", SAMPLE, "ready"))
        detail = self.ok("read_workspace", workspace=SAMPLE)
        self.assertIn("stages/01-collect/CONTEXT.md", detail["files"])
        self.assertTrue(detail["skill_md"].startswith("---\nname: weekly-sales-report"))
        self.assertIn("# Stage 01: Collect", self.ok("read_workspace_file", workspace=SAMPLE, path="stages/01-collect/CONTEXT.md"))
        self.assertEqual(self.ok("validate_workspace", workspace=SAMPLE), {"status": "ready", "issues": []})

    def test_paths_never_leave_the_workspace(self):
        path = self.add_sample()
        (self.folder / "secret.txt").write_text("not for agents")
        for bad in ("../../secret.txt", "/etc/passwd", "~/x", "a\\b", "C:/x"):
            self.assertNotIn("not for agents", self.refused("read_workspace_file", workspace=SAMPLE, path=bad), bad)
        os.symlink(self.folder / "secret.txt", path / "shared" / "link.md")
        self.assertIn("symbolic link", self.refused("read_workspace_file", workspace=SAMPLE, path="shared/link.md"))
        self.assertNotIn("shared/link.md", self.ok("read_workspace", workspace=SAMPLE)["files"])
        self.assertIn("wasn't found", self.refused("read_workspace", workspace=".."))

    def test_the_builder_can_be_read(self):
        text = self.ok("read_harness_file")
        self.assertIn("Files in the builder:", text)
        self.assertIn("stages/01-discovery/CONTEXT.md", text)


class RunTests(McpCase):
    def test_a_run_shows_in_mula_and_keeps_each_stages_output(self):
        self.add_sample()
        started = self.ok("start_run", workspace=SAMPLE)
        run = started["run"]
        self.assertEqual([stage["stage"] for stage in started["stages"]], ["01-collect", "02-analyse", "03-report"])
        self.assertIn("write_output", started["next"])
        # It is an ordinary run chat on the workspace page.
        chats = self.client.get(f"/api/workspaces/{SAMPLE}").json()["chats"]
        self.assertEqual([chat["id"] for chat in chats], [run])
        self.assertEqual(chats[0]["title"], "Run by owner over MCP")
        saved = self.ok("write_output", run=run, stage="01-collect", path="orders.md", content="| order | total |")
        self.assertTrue(saved["stages"][0]["complete"])
        self.assertEqual((self.folder / started["folder"] / "01-collect/output/orders.md").read_text(), "| order | total |")
        self.assertEqual(self.ok("read_run_file", run=run, path="01-collect/output/orders.md"), "| order | total |")
        # Writing again replaces it.
        self.ok("write_output", run=run, stage="01-collect", path="orders.md", content="v2")
        self.assertEqual(self.ok("read_run_file", run=run, path="01-collect/output/orders.md"), "v2")
        self.assertIn("no stage 09-nope", self.refused("write_output", run=run, stage="09-nope", path="x.md", content="x"))
        self.assertIn("relative path", self.refused("write_output", run=run, stage="01-collect", path="../../escape.md", content="x"))
        listed = self.ok("list_runs", workspace=SAMPLE)["runs"]
        self.assertEqual((listed[0]["run"], listed[0]["kind"]), (run, "run"))

    def test_a_draft_cant_run_and_a_run_of_another_project_is_not_found(self):
        self.ok("create_workspace", name="new-flow", description="Something new")
        self.assertIn("Draft", self.refused("start_run", workspace="new-flow"))
        self.assertIn("wasn't found", self.refused("write_output", run="0" * 32, stage="01-collect", path="a.md", content="x"))


class BuildTests(McpCase):
    def test_a_workspace_is_built_and_checked_through_the_tools(self):
        created = self.ok("create_workspace", name="new-flow", description="Writes a newsletter")
        self.assertEqual(created["status"], "draft")
        build = self.ok("start_run", workspace="new-flow", kind="build")
        self.assertEqual(build["stages"][0]["stage"], "01-discovery")
        self.ok("write_output", run=build["run"], stage="01-discovery", path="notes.md", content="The owner wants a newsletter.")
        written = self.ok("write_workspace_file", workspace="new-flow", path="shared/voice.md", content="Friendly and short.")
        self.assertEqual(written["saved"], ".claude/skills/new-flow/shared/voice.md")
        self.assertIn("no-stages", [issue["check"] for issue in written["issues"]])
        self.assertEqual((self.folder / ".claude/skills/new-flow/shared/voice.md").read_text(), "Friendly and short.")
        self.assertEqual(self.client.get("/api/workspaces/new-flow").json()["builds"][0]["id"], build["run"])
        self.assertIn("SKILL.md", self.refused("delete_workspace_file", workspace="new-flow", path="SKILL.md"))
        self.ok("delete_workspace_file", workspace="new-flow", path="shared/voice.md")
        self.assertFalse((self.folder / ".claude/skills/new-flow/shared/voice.md").exists())
        self.assertIn("already exists", self.refused("create_workspace", name="new-flow"))

    def test_deleting_a_stages_last_file_removes_the_empty_stage(self):
        # Renaming a stage is write-new then delete-old; an empty old folder would still count as a stage.
        self.ok("create_workspace", name="new-flow")
        workspace = self.folder / ".claude/skills/new-flow"
        self.ok("write_workspace_file", workspace="new-flow", path="stages/01-old/references/a.md", content="x")
        self.ok("write_workspace_file", workspace="new-flow", path="stages/01-old/CONTEXT.md", content="x")
        self.ok("write_workspace_file", workspace="new-flow", path="shared/keep.md", content="x")
        self.ok("delete_workspace_file", workspace="new-flow", path="stages/01-old/references/a.md")
        self.assertTrue((workspace / "stages/01-old").is_dir(), "a folder that still holds a file stays")
        deleted = self.ok("delete_workspace_file", workspace="new-flow", path="stages/01-old/CONTEXT.md")
        self.assertFalse((workspace / "stages").exists(), "empty folders go, all the way up")
        self.assertNotIn("missing-contract", [issue["check"] for issue in deleted["issues"]])
        self.assertTrue((workspace / "shared/keep.md").is_file())
        self.ok("delete_workspace_file", workspace="new-flow", path="shared/keep.md")
        self.assertTrue((workspace / "SKILL.md").is_file(), "the workspace folder itself is never removed")

    def test_files_are_capped(self):
        self.ok("create_workspace", name="new-flow")
        big = "x" * (files.MAX_WORKSPACE_FILE_BYTES + 1)
        self.assertIn("under", self.refused("write_workspace_file", workspace="new-flow", path="shared/big.md", content=big))


class RoleTests(McpCase):
    def test_a_member_reads_but_never_changes(self):
        self.add_sample()
        key = self.teammate("member")
        succeeded, text = self.call("list_workspaces", key=key)
        self.assertTrue(succeeded, text)
        self.assertEqual(json.loads(text)["role"], "member")
        for tool, arguments in (("start_run", {"workspace": SAMPLE}), ("create_workspace", {"name": "mine"}),
                                ("write_workspace_file", {"workspace": SAMPLE, "path": "shared/x.md", "content": "x"})):
            succeeded, text = self.call(tool, key=key, **arguments)
            self.assertFalse(succeeded, tool)
            self.assertIn("member of this project", text)

    def test_an_editor_runs_and_builds(self):
        self.add_sample()
        key = self.teammate("editor")
        succeeded, text = self.call("start_run", key=key, workspace=SAMPLE)
        self.assertTrue(succeeded, text)
        self.assertEqual(self.client.get(f"/api/workspaces/{SAMPLE}").json()["chats"][0]["title"], "Run by sari over MCP")

    def test_someone_off_the_project_sees_nothing(self):
        self.add_sample()
        other = TestClient(app)
        self.switch_to_new_account("stranger", other)
        key = other.post("/api/connect/keys", json={"label": "theirs"}).json()["secret"]
        succeeded, text = self.call("list_workspaces", key=key)
        self.assertFalse(succeeded)
        self.assertIn("not found", text)

    def test_writes_wait_while_a_connect_turn_changes_the_files(self):
        self.add_sample()
        self.assertTrue(lease.take(self.project["id"], self.account["id"], "a" * 32))
        self.assertIn("changing this project's files", self.refused("start_run", workspace=SAMPLE))
        self.assertEqual(self.ok("list_workspaces")["workspaces"][0]["name"], SAMPLE, "reading still works")


class AgentConnectionTests(McpCase):
    def connect(self, client="claude-code"):
        response = self.client.post("/api/project/agent-connections", json={"client": client})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_one_click_gives_a_key_that_needs_no_project_header(self):
        self.add_sample()
        made = self.connect()
        self.assertTrue(made["secret"].startswith("mula_agent_"))
        address = f"http://127.0.0.1:8000/workspace-mcp/{self.project['id']}/test-business-mcp"
        self.assertEqual((made["url"], made["connection"]["label"]), (address, "Claude Code"))
        listing = self.ok("list_workspaces", key=made["secret"], project="")
        self.assertEqual(listing["workspaces"][0]["name"], SAMPLE)
        listed = self.client.get("/api/project/agent-connections").json()
        self.assertEqual([connection["id"] for connection in listed["connections"]], [made["connection"]["id"]])
        self.assertNotIn(made["connection"]["id"], [key["id"] for key in self.client.get("/api/connect/keys").json()["keys"]],
                         "Settings lists computers only")

    def test_an_agent_key_opens_only_its_project_and_never_the_helper_routes(self):
        secret = self.connect()["secret"]
        _, other = self.switch_to_new_account("stranger", TestClient(app))
        succeeded, text = self.call("list_workspaces", key=secret, project=other["id"])
        self.assertFalse(succeeded)
        self.assertIn("not found", text)
        self.assertEqual(self.client.get("/api/connect/me", headers={"Authorization": f"Bearer {secret}"}).status_code, 401)

    def test_every_listed_app_gets_a_key_and_unknown_ones_are_refused(self):
        for client, label in (("cursor", "Cursor"), ("vscode", "VS Code"), ("gemini-cli", "Gemini CLI"), ("windsurf", "Windsurf")):
            made = self.connect(client)
            self.assertEqual(made["connection"]["label"], label)
        refused = self.client.post("/api/project/agent-connections", json={"client": "chatgpt"})
        self.assertEqual(refused.status_code, 422, "ChatGPT signs in itself; it needs no key from here")

    def test_disconnecting_stops_the_agent_at_once(self):
        made = self.connect("codex")
        self.assertEqual(self.client.delete(f"/api/project/agent-connections/{made['connection']['id']}").status_code, 200)
        self.assertEqual(self.rpc("tools/call", {"name": "list_workspaces", "arguments": {}}, key=made["secret"], project="").status_code, 401)
        self.assertEqual(self.client.get("/api/project/agent-connections").json()["connections"], [])

    def test_a_members_agent_reads_only(self):
        self.add_sample()
        self.teammate("member")
        other = TestClient(app)
        other.post("/api/auth/login", json={"username": "sari", "password": "long-password-123"})
        other.headers["X-Mula-Project"] = self.project["id"]
        secret = other.post("/api/project/agent-connections", json={"client": "other"}).json()["secret"]
        succeeded, text = self.call("start_run", key=secret, project="", workspace=SAMPLE)
        self.assertFalse(succeeded)
        self.assertIn("member of this project", text)

    def test_the_connection_is_named_after_the_project(self):
        self.assertEqual(self.connect()["name"], "test-business-mcp")
        for name, expected in (("Mula", "mula-mcp"), ("Café Orders!!", "cafe-orders-mcp"), (None, "mula-mcp"), ("???", "mula-mcp"),
                               ("Shop MCP", "shop-mcp")):
            self.assertEqual(routes.mcp_name({"name": name}), expected, name)

    def test_the_hosted_address_is_used_once_there_is_one(self):
        with patch.object(config, "MULA_PUBLIC_URL", "https://mula.example.com"):
            self.assertEqual(self.connect()["url"], f"https://mula.example.com/workspace-mcp/{self.project['id']}/test-business-mcp")
            hosts = tools.transport_security().allowed_hosts
        self.assertIn("mula.example.com", hosts)


class ChatTests(McpCase):
    """list_chats and read_chat: the project's conversations, read only."""

    def chat_with(self, count, workspace=None, kind="run"):
        """A chat of `count` messages: the owner's odd ones, Claude's replies (with tool activity) even."""
        chat_id = chats.create(self.project["id"], title="Plan the launch", workspace=workspace, kind=kind)
        blocks = [{"type": "text", "text": "ok"},
                  {"type": "tool", "id": "t1", "name": "Read", "summary": "Read notes.md", "input": {"secret": "x"},
                   "result": {"content": "file body", "is_error": False}, "permission": None},
                  {"type": "tool", "id": "t2", "name": "Bash", "summary": "rm -rf /", "input": {}, "result": None, "permission": "denied"}]
        for number in range(1, count + 1):
            if number % 2 == 1:
                accounts.add_message(self.project["id"], "user", f"message {number}", chat_id=chat_id, author_account_id=self.account["id"])
            else:
                reply = accounts.add_message(self.project["id"], "assistant", "", chat_id=chat_id)
                accounts.save_reply(reply, f"message {number}", None, blocks)
        return chat_id

    def test_chats_are_listed_and_read_with_who_wrote_what(self):
        self.assertIn("no chats yet", self.ok("list_chats"))
        chat_id = self.chat_with(4)
        listed = self.ok("list_chats")["chats"]
        self.assertEqual([(item["chat"], item["messages"]) for item in listed], [(chat_id, 4)])
        read = self.ok("read_chat", chat=chat_id)
        self.assertEqual(read["context"]["title"], "Plan the launch")
        self.assertEqual([(m["n"], m["role"], m["author"]) for m in read["messages"]],
                         [(1, "user", "owner"), (2, "assistant", None), (3, "user", "owner"), (4, "assistant", None)])
        used = read["messages"][1]["activity"]
        self.assertEqual(used, [{"tool": "Read", "summary": "Read notes.md"}, {"tool": "Bash", "summary": "rm -rf /", "denied": True}])
        self.assertNotIn("secret", json.dumps(read), "tool inputs stay in Mula")
        self.assertNotIn("file body", json.dumps(read), "and so do full results")

    def test_long_chats_page_backwards(self):
        chat_id = self.chat_with(7)
        latest = self.ok("read_chat", chat=chat_id, limit=3)
        self.assertEqual([m["n"] for m in latest["messages"]], [5, 6, 7])
        self.assertIn("before=5", latest["earlier"])
        older = self.ok("read_chat", chat=chat_id, limit=3, before=5)
        self.assertEqual([m["n"] for m in older["messages"]], [2, 3, 4])
        first = self.ok("read_chat", chat=chat_id, limit=3, before=2)
        self.assertEqual([m["n"] for m in first["messages"]], [1])
        self.assertNotIn("earlier", first)

    def test_a_workspace_run_shows_its_stages(self):
        self.add_sample()
        run = self.ok("start_run", workspace=SAMPLE)["run"]
        context = self.ok("read_chat", chat=run)["context"]
        self.assertEqual((context["workspace"], context["kind"]), (SAMPLE, "run"))
        self.assertEqual(context["run"]["stages"][0]["stage"], "01-collect")

    def test_members_read_chats_but_other_projects_stay_hidden(self):
        chat_id = self.chat_with(2)
        member_key = self.teammate("member")
        succeeded, text = self.call("read_chat", key=member_key, chat=chat_id)
        self.assertTrue(succeeded, text)
        _, other = self.switch_to_new_account("stranger", TestClient(app))
        self.assertIn("wasn't found", self.refused("read_chat", chat="0" * 32))
        self.assertIn("wasn't found", self.refused("read_chat", chat="../x"))
        foreign = chats.create(other["id"], title="Theirs")
        self.assertIn("wasn't found", self.refused("read_chat", chat=foreign))


class ProjectAddressTests(McpCase):
    """/workspace-mcp/<project id>/<name>-mcp: the id picks the project, the name is only for reading."""

    def address(self, project_id=None, name="test-business-mcp"):
        return f"/workspace-mcp/{project_id or self.project['id']}/{name}"

    def test_the_address_names_the_project_for_any_key(self):
        self.add_sample()
        agent = self.client.post("/api/project/agent-connections", json={"client": "codex"}).json()["secret"]
        for key in (agent, self.key):
            for path in (self.address(), self.address() + "/", self.address(name="renamed-later-mcp"), f"/workspace-mcp/{self.project['id']}"):
                succeeded, text = self.call("list_workspaces", key=key, project="", address=path)
                self.assertTrue(succeeded, f"{path}: {text}")
                self.assertEqual(json.loads(text)["workspaces"][0]["name"], SAMPLE)

    def test_an_agent_key_on_another_projects_address_is_not_found(self):
        agent = self.client.post("/api/project/agent-connections", json={"client": "codex"}).json()["secret"]
        _, other = self.switch_to_new_account("stranger", TestClient(app))
        self.assertIn("not found", self.refused("list_workspaces", key=agent, project="", address=self.address(other["id"])))
        self.assertIn("not found", self.refused("list_workspaces", project="", address=self.address(other["id"])),
                      "a computer key isn't on that project either")

    def test_a_client_cant_set_the_address_headers_itself(self):
        # A stranger naming this project in the header ProjectPath sets must get no further than with no project.
        stranger = TestClient(app)
        self.switch_to_new_account("stranger", stranger)
        key = stranger.post("/api/connect/keys", json={"label": "x"}).json()["secret"]
        forged = {tools.URL_PROJECT_HEADER: self.project["id"]}
        self.assertIn("X-Mula-Project", self.refused("list_workspaces", key=key, project="", headers=forged))

    def test_other_paths_under_the_server_are_not_found(self):
        for path in ("/workspace-mcp/not-a-project/x", f"/workspace-mcp/{self.project['id']}/a/b"):
            response = self.rpc("tools/list", {}, address=path)
            self.assertEqual(response.status_code, 404, path)


class FileHelperTests(unittest.TestCase):
    def test_writes_replace_atomically_and_listing_skips_links(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            files.write_text(root, "a/b.md", "one", 100)
            files.write_text(root, "a/b.md", "two", 100)
            self.assertEqual((root / "a/b.md").read_text(), "two")
            os.symlink(root / "a", root / "linked")
            self.assertEqual(files.list_files(root), ["a/b.md"])
            with self.assertRaises(files.FileRefused):
                files.write_text(root, "linked/c.md", "x", 100)


if __name__ == "__main__":
    unittest.main()
