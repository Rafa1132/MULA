"""One-click Connect: a computer links its logins and gets one MCP key per project
(connect/computer_setup.py), and the hosted site's one-time codes (connect/setup_codes.py).

No real login is read: the reports use the stand-in fingerprints from tests/support/linked_agents.py."""
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from src.common import config
from src.common.database import system_database
from src.features.connect import computer_setup, setup_codes
from src.features.connect.tests.test_connect import ConnectCase
from src.main import app
from tests.support.linked_agents import FINGERPRINTS, LABELS

CLAUDE = {"claude": {"fingerprint": FINGERPRINTS["claude"], "label": LABELS["claude"]}}


class SetupTests(ConnectCase, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.client.delete("/api/me/linked-agents/claude")
        self.secret = self.new_key(label="Rafa's MacBook")["secret"]

    def set_up(self, agents=("claude",), identities=None, secret=None):
        if identities is None:
            identities = CLAUDE
        body = {"agents": list(agents), "identities": identities}
        return self.client.post("/api/connect/setup", json=body, headers={"Authorization": f"Bearer {secret or self.secret}"})

    def agent_keys(self, label=None):
        with system_database() as db:
            rows = db.execute("""SELECT project_id, label, agent, revoked_at FROM connect_keys
                                 WHERE account_id = %s AND purpose = 'agent' ORDER BY created""", (self.account["id"],)).fetchall()
        return [row for row in rows if label is None or row["label"] == label]

    def test_it_links_the_login_and_hands_out_one_key_per_project(self):
        second = self.open_new_project(self.client)
        response = self.set_up()
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()
        self.assertEqual(result["agents"]["claude"], {"linked": True, "login": LABELS["claude"], "problem": None})
        servers = result["servers"]
        self.assertEqual(sorted(server["project_id"] for server in servers), sorted([self.project["id"], second["id"]]))
        for server in servers:
            self.assertTrue(server["secret"].startswith("mula_agent_"))
            self.assertIn(f"/workspace-mcp/{server['project_id']}/", server["url"])
            self.assertEqual(server["agent"], "claude")
        rows = self.agent_keys("Claude Code · Rafa's MacBook")
        self.assertEqual(len(rows), 2)
        self.assertEqual({row["agent"] for row in rows}, {"claude"}, "the key's agent gates its MCP tools")
        self.assertTrue(self.client.get("/api/me/linked-agents").json()["agents"][0]["linked"])

    def test_connecting_again_replaces_this_computers_keys(self):
        self.set_up()
        self.set_up()
        rows = self.agent_keys("Claude Code · Rafa's MacBook")
        self.assertEqual([row["revoked_at"] is None for row in rows], [False, True], "the old one is revoked")

    def test_a_computer_signed_in_to_another_login_is_told_so_and_gets_no_keys(self):
        self.set_up()
        other = {"claude": {"fingerprint": "e" * 64, "label": "ot…@example.com"}}
        result = self.set_up(identities=other).json()
        self.assertFalse(result["agents"]["claude"]["linked"])
        self.assertIn("different Claude account", result["agents"]["claude"]["problem"])
        self.assertEqual(result["servers"], [])

    def test_a_signed_out_agent_says_what_to_do(self):
        result = self.set_up(agents=["codex"], identities={"codex": {"problem": "Codex is signed out: run codex login."}}).json()
        self.assertEqual(result["agents"]["codex"], {"linked": False, "login": None, "problem": "Codex is signed out: run codex login."})

    def test_it_needs_a_computer_key(self):
        self.assertEqual(self.client.post("/api/connect/setup", json={"agents": ["claude"], "identities": CLAUDE}).status_code, 401)
        self.assertEqual(self.set_up(agents=["gemini"]).status_code, 422)

    def test_two_projects_with_the_same_name_get_different_server_names(self):
        names = computer_setup.server_names([{"id": "aaaa1111", "name": "Shop"}, {"id": "bbbb2222", "name": "Shop"},
                                             {"id": "cccc3333", "name": "Blog"}])
        self.assertEqual(names, {"aaaa1111": "shop-mcp-aaaa", "bbbb2222": "shop-mcp-bbbb", "cccc3333": "blog-mcp"})


class CodeTests(ConnectCase, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(setup_codes.CODES.clear)
        self.addCleanup(setup_codes.TRIES.clear)

    def redeem(self, code, label="Sari's laptop"):
        return TestClient(app).post("/api/connect/setup-codes/redeem", json={"code": code, "label": label})

    def test_the_hosted_page_gets_a_command_and_the_code_works_once(self):
        with patch.object(config, "MULA_PUBLIC_URL", "https://mula.example.com"):
            made = self.client.post("/api/me/setup-codes", json={"agent": "claude"})
        self.assertEqual(made.status_code, 201, made.text)
        code = made.json()["code"]
        self.assertRegex(code, setup_codes.CODE.pattern)
        self.assertEqual(made.json()["command"],
                         f"curl -fsSL https://mula.example.com/api/connect/connect.sh | bash -s -- {code} claude")
        redeemed = self.redeem(code)
        self.assertEqual(redeemed.status_code, 201, redeemed.text)
        self.assertTrue(redeemed.json()["secret"].startswith("mula_connect_"))
        self.assertEqual(redeemed.json()["username"], self.account["username"])
        again = self.redeem(code)
        self.assertEqual((again.status_code, again.json()["detail"]), (404, setup_codes.EXPIRED))

    def test_only_the_codes_hash_is_kept(self):
        code = setup_codes.new_code(self.account["id"])
        self.assertNotIn(code, setup_codes.CODES)
        self.assertNotIn(code, repr(setup_codes.CODES))

    def test_an_expired_or_made_up_code_looks_the_same(self):
        code = setup_codes.new_code(self.account["id"], now=1000.0)
        with self.assertRaises(Exception) as caught:
            setup_codes.redeem(code, "laptop", "1.2.3.4", now=1000.0 + setup_codes.CODE_SECONDS + 1)
        self.assertEqual(caught.exception.detail, setup_codes.EXPIRED)
        self.assertEqual(self.redeem("AAAA-BBBB").json()["detail"], setup_codes.EXPIRED)
        self.assertEqual(self.redeem("not a code").json()["detail"], setup_codes.EXPIRED)

    def test_running_it_twice_on_one_computer_replaces_its_key(self):
        first = self.redeem(setup_codes.new_code(self.account["id"])).json()["key"]["id"]
        self.redeem(setup_codes.new_code(self.account["id"]))
        listed = {key["id"]: key for key in self.client.get("/api/connect/keys").json()["keys"]}
        self.assertIsNotNone(listed[first]["revoked_at"])

    def test_guessing_is_slowed_down(self):
        for _ in range(setup_codes.REDEEM_TRIES):
            self.redeem("AAAA-BBBB")
        self.assertEqual(self.redeem("AAAA-BBBB").status_code, 429)

    def test_codes_need_a_sign_in_and_a_known_agent(self):
        self.assertEqual(TestClient(app).post("/api/me/setup-codes", json={"agent": "claude"}).status_code, 401)
        self.assertEqual(self.client.post("/api/me/setup-codes", json={"agent": "gemini"}).status_code, 422)

    def test_the_script_is_served_as_text(self):
        with patch.object(config, "MULA_PUBLIC_URL", "https://mula.example.com"):
            response = TestClient(app).get("/api/connect/connect.sh")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.text.startswith("#!/usr/bin/env bash"))
        self.assertIn('MULA_URL="${MULA_URL:-https://mula.example.com}"', response.text, "it knows which server it came from")
        self.assertIn("text/plain", response.headers["content-type"])


class ScriptTests(unittest.TestCase):
    """connect.sh refuses a bad line before it touches anything on the computer."""

    def run_script(self, *args):
        import subprocess
        from src.features.connect.routes import CONNECT_SCRIPT
        env = {"PATH": "/usr/bin:/bin", "HOME": "/nonexistent", "MULA_URL": "https://mula.example.com"}
        return subprocess.run(["bash", str(CONNECT_SCRIPT), *args], env=env, capture_output=True, text=True, timeout=30, check=False)

    def test_bad_lines_are_refused_with_a_reason(self):
        for args, reason in [((), "usage"), (("k7Q2-9XmP; rm -rf ~", "claude"), "code doesn't look right"),
                             (("k7Q2-9XmP", "gemini"), "claude or codex")]:
            result = self.run_script(*args)
            self.assertEqual(result.returncode, 1, args)
            self.assertIn(reason, result.stderr, args)


if __name__ == "__main__":
    unittest.main()
