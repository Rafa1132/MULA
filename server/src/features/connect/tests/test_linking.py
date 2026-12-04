"""Linking a person's own Claude and ChatGPT to their Mula account (connect/linking.py), the logins the
helper reports (connect/identities.py), and what a link gates: the picker, chat turns and MCP tools.

No real login is read here: Claude's status and Codex's login file are stand-ins with fake values."""
import json
import os
from pathlib import Path
import tempfile
import time
import unittest

from fastapi.testclient import TestClient

from src.common.database import system_database
from src.features.connect import identities, jobs, linking
from src.features.connect.tests.test_connect import ConnectCase
from src.features.workspace_mcp import oauth_routes
from src.features.workspace_mcp.tests.test_workspace_mcp import SAMPLE, McpCase
from src.main import app
from tests.support.acting import acting_as
from tests.support.linked_agents import FINGERPRINTS, report_login

CLAUDE_STATUS = {"loggedIn": True, "authMethod": "claude.ai", "email": "Rafa.Example@gmail.com", "orgId": "org-1",
                 "subscriptionType": "pro"}


class IdentityTests(unittest.TestCase):
    def test_a_claude_login_becomes_a_fingerprint_and_a_masked_label(self):
        entry = identities.claude_from_status(0, json.dumps(CLAUDE_STATUS))
        self.assertEqual(entry["label"], "Ra…@gmail.com (Claude Pro)")
        self.assertEqual(entry["fingerprint"], identities.fingerprint("claude:org-1:rafa.example@gmail.com"))
        self.assertNotIn("Rafa.Example", json.dumps(entry), "the email never leaves the computer")
        same = identities.claude_from_status(0, json.dumps({**CLAUDE_STATUS, "email": "rafa.example@GMAIL.com"}))
        self.assertEqual(same["fingerprint"], entry["fingerprint"], "case doesn't make a different login")

    def test_a_signed_out_or_unreadable_claude_says_what_to_do(self):
        self.assertIn("claude auth login", identities.claude_from_status(0, json.dumps({"loggedIn": False}))["problem"])
        self.assertIn("claude auth login", identities.claude_from_status(1, "not json")["problem"])
        self.assertIn("couldn't read", identities.claude_from_status(0, "not json")["problem"])

    def test_codex_needs_a_chatgpt_login_and_only_its_account_id_is_used(self):
        with tempfile.TemporaryDirectory() as name:
            home = Path(name)
            self.assertIn("codex login", identities.codex_identity(home)["problem"], "no login file")
            auth = {"auth_mode": "chatgpt", "OPENAI_API_KEY": None,
                    "tokens": {"id_token": "secret-id", "access_token": "secret-access", "refresh_token": "secret-refresh", "account_id": "acct-9"}}
            (home / "auth.json").write_text(json.dumps(auth))
            entry = identities.codex_identity(home)
            self.assertEqual(entry["fingerprint"], identities.fingerprint("codex:acct-9"))
            self.assertTrue(entry["label"].startswith("ChatGPT account ••••"))
            self.assertNotIn("secret", json.dumps(entry), "no token goes anywhere")
            (home / "auth.json").write_text(json.dumps({"auth_mode": "apikey", "OPENAI_API_KEY": "sk-x"}))
            self.assertIn("API key", identities.codex_identity(home)["problem"])
            (home / "auth.json").unlink()
            os.symlink(home / "elsewhere.json", home / "auth.json")
            self.assertIn("codex login", identities.codex_identity(home)["problem"], "a link is never followed")

    def test_the_server_keeps_only_reports_of_the_known_shape(self):
        report = linking.checked_report({"claude": {"fingerprint": "A" * 64, "label": "x"},
                                         "codex": {"problem": "  Codex   is signed out "}, "gemini": {"fingerprint": "a" * 64}})
        self.assertEqual(report, {"codex": {"problem": "Codex is signed out"}}, "a malformed fingerprint and unknown agents are dropped")

    def test_which_agent_an_app_needs(self):
        cases = {"Claude Code": "claude", "claude.ai": "claude", "Codex": "codex", "ChatGPT": "codex", "OpenAI Platform": "codex",
                 "Cursor": None, "VS Code": None, "MCP client": None, "": None, None: None}
        for name, agent in cases.items():
            self.assertEqual(linking.agent_for_client(name), agent, name)


class LinkingTests(ConnectCase, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.client.delete("/api/me/linked-agents/claude")
        self.secret = self.client.post("/api/connect/keys", json={"label": "laptop"}).json()["secret"]
        self.device = {"Authorization": f"Bearer {self.secret}"}

    def view(self):
        return {agent["id"]: agent for agent in self.client.get("/api/me/linked-agents").json()["agents"]}

    def report(self, **entries):
        response = self.client.post("/api/connect/identities", json=entries, headers=self.device)
        self.assertEqual(response.status_code, 204, response.text)

    def online(self):
        jobs.helper_for(self.account["id"]).last_seen = time.monotonic()

    def test_nothing_is_linked_until_you_add_it_and_adding_needs_your_helper(self):
        self.assertEqual({agent: entry["linked"] for agent, entry in self.view().items()}, {"claude": False, "codex": False})
        refused = self.client.post("/api/me/linked-agents/claude")
        self.assertEqual(refused.status_code, 409)
        self.assertIn("Open Mula Connect", refused.json()["detail"])

    def test_the_login_your_computer_reports_is_linked_and_only_a_masked_label_is_kept(self):
        self.online()
        self.report(claude={"fingerprint": FINGERPRINTS["claude"], "label": "ra…@gmail.com (Claude Pro)"})
        response = self.client.post("/api/me/linked-agents/claude")
        self.assertEqual(response.status_code, 200, response.text)
        claude = {agent["id"]: agent for agent in response.json()["agents"]}["claude"]
        self.assertEqual((claude["linked"], claude["login"]), (True, "ra…@gmail.com (Claude Pro)"))
        with system_database() as db:
            row = db.execute("SELECT * FROM linked_agents WHERE account_id = %s", (self.account["id"],)).fetchone()
        self.assertNotEqual(row["identity_hash"], FINGERPRINTS["claude"], "the fingerprint itself isn't stored")
        again = self.client.post("/api/me/linked-agents/claude")
        self.assertEqual(again.status_code, 409)
        self.assertIn("Remove it first", again.json()["detail"])
        self.assertEqual(self.client.delete("/api/me/linked-agents/claude").status_code, 200)
        self.assertFalse(self.view()["claude"]["linked"])
        self.assertEqual(self.client.delete("/api/me/linked-agents/claude").status_code, 404)
        self.assertEqual(self.client.post("/api/me/linked-agents/gemini").status_code, 404)

    def test_what_the_computer_says_is_wrong_comes_back_as_the_reason(self):
        self.online()
        self.report(codex={"problem": identities.CODEX_API_KEY})
        refused = self.client.post("/api/me/linked-agents/codex")
        self.assertEqual((refused.status_code, refused.json()["detail"]), (409, identities.CODEX_API_KEY))
        self.report()
        self.assertIn("codex login", self.client.post("/api/me/linked-agents/codex").json()["detail"])

    def test_the_picker_and_a_send_need_the_link_and_the_same_login(self):
        by_id = {choice["id"]: choice for choice in self.client.get("/api/project/coding-agent").json()["choices"]}
        self.assertEqual(by_id["claude"]["reason"], "Add Claude in Settings → Coding agents first.")
        self.switch_on()
        stopped = self.client.post("/api/agents/operator/chat", json={"message": "hi", "stream": True})
        self.assertEqual(stopped.status_code, 409)
        self.assertIn("Add Claude in Settings", stopped.json()["detail"])
        self.online()
        self.report(claude={"fingerprint": FINGERPRINTS["claude"], "label": "ra…@gmail.com"})
        self.assertEqual(self.client.post("/api/me/linked-agents/claude").status_code, 200)
        # Now the computer signs in to a different Claude account.
        report_login(self.account["id"], "claude", "e" * 64)
        refused = self.client.post("/api/agents/operator/chat", json={"message": "hi", "stream": True})
        self.assertEqual(refused.status_code, 409)
        self.assertIn("different Claude account", refused.json()["detail"])
        self.assertEqual(self.client.get("/api/chats").json()["chats"], [], "nothing saved")


class McpLinkTests(McpCase):
    """Connections are kept without a link, but their tools wait for it."""

    def setUp(self):
        super().setUp()
        self.add_sample()

    def unlink(self, agent):
        self.assertEqual(self.client.delete(f"/api/me/linked-agents/{agent}").status_code, 200)

    def relink(self, agent):
        # As if the person pressed Add again with the same login on their computer.
        jobs.helper_for(self.account["id"]).last_seen = time.monotonic()
        report_login(self.account["id"], agent)
        self.assertEqual(self.client.post(f"/api/me/linked-agents/{agent}").status_code, 200)

    def connect(self, client):
        response = self.client.post("/api/project/agent-connections", json={"client": client})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["secret"]

    def test_a_claude_connection_works_only_while_claude_is_linked(self):
        secret = self.connect("claude-code")
        self.unlink("claude")
        refused = self.refused("list_workspaces", key=secret, project="")
        self.assertIn("Link Claude to your Mula account", refused)
        self.assertIn("Link Claude", self.refused("list_workspaces", key=secret, project=""), "every call checks")
        self.relink("claude")
        self.assertEqual(self.ok("list_workspaces", key=secret, project="")["workspaces"][0]["name"], SAMPLE,
                         "the same connection works again, no reconnect")

    def test_a_chatgpt_connection_needs_chatgpt_not_just_claude(self):
        secret = self.connect("codex")
        self.unlink("codex")
        self.assertIn("Link ChatGPT", self.refused("list_workspaces", key=secret, project=""))

    def test_other_apps_and_computer_keys_need_at_least_one_linked_agent(self):
        secret = self.connect("cursor")
        self.unlink("codex")
        self.ok("list_workspaces", key=secret, project="")
        self.unlink("claude")
        self.assertIn("Link Claude or ChatGPT", self.refused("list_workspaces", key=secret, project=""))
        self.assertIn("Link Claude or ChatGPT", self.refused("list_workspaces"), "the computer key too")

    def test_a_claude_or_chatgpt_connection_cant_be_made_before_linking(self):
        self.unlink("claude")
        refused = self.client.post("/api/project/agent-connections", json={"client": "claude-code"})
        self.assertEqual(refused.status_code, 409)
        self.assertEqual(refused.json()["detail"], "Add Claude in Settings → Coding agents first.")
        self.assertEqual(self.client.post("/api/project/agent-connections", json={"client": "cursor"}).status_code, 201,
                         "another app can still be connected while ChatGPT is linked")

    def test_the_sign_in_page_refuses_an_unlinked_claude_app(self):
        self.unlink("claude")
        # The page is checked once the person signed in on it (oauth_routes.sign_in acts as them).
        with acting_as(self.account["id"]):
            page = oauth_routes.unlinked_agent_page(self.account["id"], "Claude")
            self.assertEqual(page.status_code, 403)
            self.assertIn("Add Claude in Settings", page.body.decode())
            self.assertIsNone(oauth_routes.unlinked_agent_page(self.account["id"], "ChatGPT"), "ChatGPT is still linked")
            self.assertIsNone(oauth_routes.unlinked_agent_page(self.account["id"], "Cursor"))

    def test_a_stranger_still_sees_nothing(self):
        stranger = TestClient(app)
        self.switch_to_new_account("stranger", stranger)
        key = stranger.post("/api/connect/keys", json={"label": "x"}).json()["secret"]
        self.assertIn("not found", self.refused("list_workspaces", key=key), "membership is checked before the link")


if __name__ == "__main__":
    unittest.main()
