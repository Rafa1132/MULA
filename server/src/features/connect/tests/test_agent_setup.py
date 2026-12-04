"""One-click Connect on the person's computer: adding Mula's tools to Claude Code and Codex
(connect/agent_setup.py) and the header script Claude Code runs (scripts/mula_mcp_header.py).

No real `claude` runs: a fake runner records the commands. Codex's config is a temporary file."""
import importlib.util
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest

from src.features.connect import agent_setup

SCRIPTS = Path(__file__).resolve().parents[4] / "scripts"
PROJECT = "0b9e6a3c-1f2d-4c5b-8a7e-9d0c1b2a3f4e"
SECRET = "mula_agent_" + "A" * 40
SERVER = {"project_id": PROJECT, "project": "Shop", "name": "shop-mcp", "agent": "claude", "secret": SECRET,
          "url": f"https://mula.example.com/workspace-mcp/{PROJECT}/shop-mcp"}


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeClaude:
    """Stands in for `claude mcp …`: `existing` is what `claude mcp get` prints, None when absent."""

    def __init__(self, existing=None, add_fails=False):
        self.existing = existing
        self.add_fails = add_fails
        self.calls = []

    def __call__(self, argv, env):
        self.calls.append(argv)
        command = argv[2]
        if command == "get":
            if self.existing is None:
                return subprocess.CompletedProcess(argv, 1, "", "No MCP server found")
            return subprocess.CompletedProcess(argv, 0, self.existing, "")
        if command == "add-json" and self.add_fails:
            return subprocess.CompletedProcess(argv, 1, "", "Invalid configuration")
        return subprocess.CompletedProcess(argv, 0, "", "")


class ClaudeTests(unittest.TestCase):
    helper = agent_setup.header_command(Path("/opt/My Mula/.venv/bin/python"), Path("/opt/My Mula/server/scripts/mula_mcp_header.py"),
                                        PROJECT, "claude")

    def test_it_adds_the_server_with_a_header_helper_and_no_key(self):
        fake = FakeClaude()
        self.assertIsNone(agent_setup.add_to_claude("claude", SERVER, self.helper, {}, runner=fake))
        added = fake.calls[-1]
        self.assertEqual(added[:6], ["claude", "mcp", "add-json", "--scope", "user", "shop-mcp"])
        self.assertEqual(json.loads(added[6]), {"type": "http", "url": SERVER["url"], "headersHelper": self.helper})
        self.assertNotIn(SECRET, " ".join(" ".join(call) for call in fake.calls), "the key never goes on a command line")

    def test_paths_with_spaces_are_quoted_for_claude_codes_shell(self):
        self.assertTrue(self.helper.startswith('"/opt/My Mula/.venv/bin/python" "/opt/My Mula/'))
        self.assertTrue(self.helper.endswith(f" {PROJECT} claude"))

    def test_its_own_earlier_entry_is_replaced(self):
        fake = FakeClaude(existing=f"shop-mcp:\n  URL: https://old.example.com/workspace-mcp/{PROJECT}/shop-mcp\n")
        self.assertIsNone(agent_setup.add_to_claude("claude", SERVER, self.helper, {}, runner=fake))
        self.assertEqual([call[2] for call in fake.calls], ["get", "remove", "add-json"])

    def test_someone_elses_server_of_that_name_is_left_alone(self):
        fake = FakeClaude(existing="shop-mcp:\n  URL: https://tools.example.com/mcp\n")
        reason = agent_setup.add_to_claude("claude", SERVER, self.helper, {}, runner=fake)
        self.assertIn("left alone", reason)
        self.assertEqual([call[2] for call in fake.calls], ["get"])

    def test_another_mula_projects_server_keeps_its_name_and_this_one_gets_its_own(self):
        other = "https://mula.example.com/workspace-mcp/ffffffff-1f2d-4c5b-8a7e-9d0c1b2a3f4e/shop-mcp"

        class TwoNames(FakeClaude):
            def __call__(self, argv, env):
                self.calls.append(argv)
                if argv[2] == "get" and argv[3] == "shop-mcp":
                    return subprocess.CompletedProcess(argv, 0, f"URL: {other}\n", "")
                if argv[2] == "get":
                    return subprocess.CompletedProcess(argv, 1, "", "No MCP server found")
                return subprocess.CompletedProcess(argv, 0, "", "")

        fake = TwoNames()
        self.assertIsNone(agent_setup.add_to_claude("claude", SERVER, self.helper, {}, runner=fake))
        self.assertEqual(fake.calls[-1][5], "shop-mcp-0b9e")
        self.assertNotIn("remove", [call[2] for call in fake.calls], "the other project's server stays")

    def test_a_refusal_says_why(self):
        reason = agent_setup.add_to_claude("claude", SERVER, self.helper, {}, runner=FakeClaude(add_fails=True))
        self.assertEqual(reason, "Couldn't add shop-mcp to Claude Code: Invalid configuration")

    def test_a_bad_server_from_mula_never_reaches_a_command(self):
        for field, value in [("name", "shop; rm -rf ~"), ("url", "https://x.example.com/other"), ("secret", 'a" b'),
                             ("project_id", "../../etc")]:
            with self.assertRaises(agent_setup.SetupError):
                agent_setup.checked_server({**SERVER, field: value})
        with self.assertRaises(agent_setup.SetupError):
            agent_setup.checked_server({**SERVER, "agent": "gemini"})


class KeyFileTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.header = load_script("mula_mcp_header")

    def test_the_saved_key_is_owner_only_and_the_header_script_reads_it(self):
        path = agent_setup.save_key(self.root, SERVER)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode), 0o700)
        self.assertEqual(self.header.header(PROJECT, "claude", path.parent), {"Authorization": f"Bearer {SECRET}"})

    def test_the_header_script_refuses_what_it_shouldnt_trust(self):
        folder = agent_setup.key_folder(self.root)
        path = agent_setup.save_key(self.root, SERVER)
        with self.assertRaises(ValueError):
            self.header.header("../../etc/passwd", "claude", folder)
        with self.assertRaises(ValueError):
            self.header.header(PROJECT, "gemini", folder)
        os.chmod(path, 0o644)
        with self.assertRaisesRegex(ValueError, "other accounts"):
            self.header.header(PROJECT, "claude", folder)
        os.chmod(path, 0o600)
        target = folder / "elsewhere.key"
        path.rename(target)
        path.symlink_to(target)
        with self.assertRaises(ValueError):
            self.header.header(PROJECT, "claude", folder)

    def test_the_header_script_runs_on_its_own(self):
        """Claude Code runs it with no Mula imports available, so it must need only the standard library."""
        result = subprocess.run([sys.executable, "-I", str(SCRIPTS / "mula_mcp_header.py"), PROJECT, "claude"],
                                capture_output=True, text=True, check=False)
        self.assertNotIn("Traceback", result.stderr)


class CodexTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.config = self.folder / "config.toml"
        self.codex = {**SERVER, "agent": "codex"}

    def test_a_new_block_is_added_and_the_rest_is_kept_byte_for_byte(self):
        original = 'model = "gpt-5"\n\n[mcp_servers.other]\ncommand = "other"  # mine\n'
        self.config.write_text(original)
        os.chmod(self.config, 0o640)
        self.assertIsNone(agent_setup.add_to_codex(self.config, self.codex))
        text = self.config.read_text()
        self.assertTrue(text.startswith(original))
        self.assertIn(f'[mcp_servers.shop-mcp]\nurl = "{SERVER["url"]}"\n', text)
        self.assertIn(f'http_headers = {{ "Authorization" = "Bearer {SECRET}" }}', text)
        self.assertEqual(stat.S_IMODE(self.config.stat().st_mode), 0o640, "the file keeps its mode")
        self.assertEqual((self.folder / "config.toml.before-mula").read_text(), original)

    def test_its_own_block_is_replaced_in_place(self):
        before = f'a = 1\n\n[mcp_servers.shop-mcp]\nurl = "https://old.example.com/workspace-mcp/{PROJECT}/shop-mcp"\n' \
                 '[mcp_servers.shop-mcp.env]\nX = "1"\n\n[profiles.work]\nmodel = "o3"\n'
        self.config.write_text(before)
        self.assertIsNone(agent_setup.add_to_codex(self.config, self.codex))
        text = self.config.read_text()
        self.assertTrue(text.startswith("a = 1\n\n[mcp_servers.shop-mcp]\n"))
        self.assertTrue(text.endswith('\n[profiles.work]\nmodel = "o3"\n'))
        self.assertNotIn("old.example.com", text)
        self.assertNotIn("shop-mcp.env", text, "its own sub-tables go with it")
        self.assertEqual(text.count("[mcp_servers.shop-mcp]"), 1)

    def test_someone_elses_block_of_that_name_is_left_alone(self):
        before = '[mcp_servers.shop-mcp]\ncommand = "my-shop-tool"\n'
        self.config.write_text(before)
        self.assertIn("left alone", agent_setup.add_to_codex(self.config, self.codex))
        self.assertEqual(self.config.read_text(), before)

    def test_another_mula_projects_block_stays_and_this_one_gets_its_own_name(self):
        before = '[mcp_servers.shop-mcp]\nurl = "https://m.example.com/workspace-mcp/ffffffff-1f2d-4c5b-8a7e-9d0c1b2a3f4e/shop-mcp"\n'
        self.config.write_text(before)
        self.assertIsNone(agent_setup.add_to_codex(self.config, self.codex))
        text = self.config.read_text()
        self.assertTrue(text.startswith(before))
        self.assertIn("[mcp_servers.shop-mcp-0b9e]\n", text)
        # Connecting again replaces its own block under that name, not a third one.
        self.assertIsNone(agent_setup.add_to_codex(self.config, self.codex))
        self.assertEqual(self.config.read_text().count("[mcp_servers.shop-mcp-0b9e]"), 1)

    def test_a_missing_file_is_created_owner_only(self):
        self.assertIsNone(agent_setup.add_to_codex(self.config, self.codex))
        self.assertTrue(self.config.read_text().startswith("[mcp_servers.shop-mcp]\n"))
        self.assertEqual(stat.S_IMODE(self.config.stat().st_mode), 0o600)

    def test_it_doesnt_write_through_a_link(self):
        real = self.folder / "real.toml"
        real.write_text("x = 1\n")
        self.config.symlink_to(real)
        self.assertIn("link", agent_setup.add_to_codex(self.config, self.codex))
        self.assertEqual(real.read_text(), "x = 1\n")


class ArgumentTests(unittest.TestCase):
    def test_setup_takes_one_or_both_agents(self):
        helper = load_script("mula_connect")
        self.assertIsNone(helper.setup_agents([]))
        self.assertEqual(helper.setup_agents(["--setup", "claude"]), ["claude"])
        self.assertEqual(helper.setup_agents(["--setup", "codex,claude,codex"]), ["codex", "claude"])
        for argv in (["--setup"], ["--setup", "gemini"], ["--setup", ""], ["claude"]):
            with self.assertRaises(SystemExit):
                helper.setup_agents(argv)


if __name__ == "__main__":
    unittest.main()
