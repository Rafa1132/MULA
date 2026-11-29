"""The ChatGPT coding agent: Codex on the sender's computer (connect/codex.py) and its server rules.

The stand-in `codex` (fake_codex.py) plays the sender's Codex; no network, model or login."""
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from src.features.connect import codex, jobs
from src.features.connect.tests.test_connect import ConnectCase
from tests.support.linked_agents import FINGERPRINTS, LABELS, link_agent

FAKE = Path(__file__).with_name("fake_codex.py")
THREAD = "01a2279f-58cb-71f0-a61a-3dd7f3b5bd75"


def install_fake_codex(case: unittest.TestCase, root: Path) -> Path:
    """Puts the stand-in on PATH as `codex` with its own CODEX_HOME, for codex.environment().
    Returns the CODEX_HOME, where the stand-in logs each call."""
    bin_dir = root / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    fake = bin_dir / "codex"
    source = FAKE.read_text(encoding="utf-8").split("\n", 1)[1]
    fake.write_text(f"#!{sys.executable}\n{source}")
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    codex_home = root / "codex-home"
    codex_home.mkdir(exist_ok=True)
    env = {"PATH": f"{bin_dir}{os.pathsep}/usr/bin:/bin", "HOME": str(root), "CODEX_HOME": str(codex_home)}
    for patcher in (patch.object(codex, "environment", lambda: dict(env)), patch.object(codex, "BUNDLED_BINARIES", ())):
        patcher.start()
        case.addCleanup(patcher.stop)
    return codex_home


def calls(codex_home: Path) -> list[dict]:
    log = codex_home / "calls.jsonl"
    if not log.is_file():
        return []
    return [json.loads(line) for line in log.read_text().splitlines()]


class CommandLineTests(unittest.TestCase):
    def test_a_new_thread_reads_the_message_from_stdin_and_never_bypasses_the_sandbox(self):
        argv = codex.build_argv("/bin/codex", None, "plan")
        self.assertEqual(argv[:2], ["/bin/codex", "exec"])
        self.assertEqual(argv[-1], "-", "the message comes on standard input")
        self.assertIn('sandbox_mode="read-only"', argv)
        self.assertIn('approval_policy="never"', argv, "Codex never waits for an answer nobody can give")
        self.assertFalse([part for part in argv if "dangerously" in part or part == "danger-full-access"])

    def test_the_mode_picks_the_sandbox_and_manual_only_reads(self):
        self.assertIn('sandbox_mode="read-only"', codex.build_argv("codex", None, "manual"))
        self.assertIn('sandbox_mode="workspace-write"', codex.build_argv("codex", None, "acceptEdits"))
        self.assertIn('sandbox_mode="workspace-write"', codex.build_argv("codex", None, "auto"))
        with self.assertRaises(codex.CodexError):
            codex.build_argv("codex", None, "bypassPermissions")

    def test_a_resume_names_the_thread_after_its_options(self):
        argv = codex.build_argv("codex", THREAD, "auto")
        self.assertEqual(argv[:3], ["codex", "exec", "resume"])
        self.assertEqual(argv[-2:], [THREAD, "-"])
        for bad in ("--help", "../x", "not-a-thread"):
            with self.assertRaises(codex.CodexError):
                codex.build_argv("codex", bad, "auto")

    def test_a_model_from_the_helpers_settings_is_checked_before_it_is_used(self):
        self.assertEqual(codex.build_argv("codex", None, "plan", "gpt-6-luna")[-3:], ["-m", "gpt-6-luna", "-"])
        self.assertNotIn("-m", codex.build_argv("codex", None, "plan"), "no setting keeps the sender's own model")
        for bad in ("--dangerously-bypass-approvals-and-sandbox", "a b", ""):
            with self.assertRaises(codex.CodexError):
                codex.build_argv("codex", None, "plan", bad)

    def test_which_modes_may_change_the_projects_files(self):
        self.assertEqual([mode for mode in ("manual", "acceptEdits", "auto", "plan") if jobs.changes_files("codex", mode)],
                         ["acceptEdits", "auto"])
        self.assertTrue(jobs.changes_files("claude", "manual"), "Claude asks before each change")
        self.assertFalse(jobs.changes_files("local", "auto"))


class ParserTests(unittest.TestCase):
    def feed(self, *events):
        parser = codex.Parser(Path("/p/files"))
        out = []
        for event in events:
            out += parser.feed(json.dumps(event))
        return parser, out

    def test_codex_events_become_the_chats_events(self):
        parser, out = self.feed(
            {"type": "thread.started", "thread_id": THREAD},
            {"type": "item.started", "item": {"id": "c1", "type": "command_execution", "command": "ls -la", "status": "in_progress"}},
            {"type": "item.completed", "item": {"id": "c1", "type": "command_execution", "command": "ls -la", "aggregated_output": "boom", "exit_code": 2, "status": "failed"}},
            {"type": "item.completed", "item": {"id": "f1", "type": "file_change", "changes": [{"path": "/p/files/a.md", "kind": "update"}], "status": "completed"}},
            {"type": "item.completed", "item": {"id": "r1", "type": "reasoning", "text": "secret thoughts"}},
            {"type": "item.completed", "item": {"id": "m1", "type": "agent_message", "text": "One."}},
            {"type": "item.completed", "item": {"id": "m2", "type": "agent_message", "text": "Two."}},
            {"type": "turn.completed", "usage": {"input_tokens": 9, "output_tokens": 4}},
        )
        self.assertEqual(parser.thread_id, THREAD)
        self.assertEqual([event["type"] for event in out], ["tool_use", "tool_result", "tool_use", "tool_result", "token", "token", "result"])
        self.assertEqual((out[0]["name"], out[0]["summary"]), ("Bash", "ls -la"))
        self.assertTrue(out[1]["is_error"], "a non-zero exit is an error")
        self.assertEqual((out[2]["name"], out[2]["summary"]), ("Edit", "update a.md"))
        self.assertEqual("".join(event["content"] for event in out if event["type"] == "token"), "One.\n\nTwo.")
        self.assertEqual(out[-1]["tokens"], {"input": 9, "output": 4})
        for event in out:
            jobs.checked_event(dict(event))

    def test_a_retry_isnt_a_failure_but_a_failed_turn_is(self):
        parser, out = self.feed({"type": "error", "message": "Reconnecting... 1/5"})
        self.assertEqual(out, [])
        self.assertEqual(parser.last_error, "Reconnecting... 1/5")
        _, out = self.feed({"type": "turn.failed", "error": {"message": "usage limit reached"}})
        self.assertEqual(out, [{"type": "error", "detail": "Codex: usage limit reached"}])

    def test_a_call_reported_only_when_it_finishes_still_gets_its_row(self):
        _, out = self.feed({"type": "item.completed", "item": {"id": "w1", "type": "web_search", "query": "mula"}},
                           {"type": "not json"})
        self.assertEqual([event["type"] for event in out], ["tool_use", "tool_result"])
        self.assertEqual(codex.Parser(Path("/")).feed("{broken"), [])

    def test_a_new_thread_gets_the_rules_and_the_chat_so_far(self):
        prompt = codex.first_prompt([{"role": "system", "content": "RULES"}, {"role": "user", "content": "sari: hi"},
                                     {"role": "assistant", "content": "hello"}, {"role": "user", "content": "now this"}])
        self.assertTrue(prompt.startswith("RULES"))
        self.assertIn("[User] sari: hi", prompt)
        self.assertIn("[Assistant] hello", prompt)
        self.assertTrue(prompt.endswith("New message:\n\nnow this"))
        with self.assertRaises(codex.CodexError):
            codex.first_prompt([{"role": "system", "content": "RULES"}])


class TurnTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.codex_home = install_fake_codex(self, self.root)
        self.folder = self.root / "files"
        self.folder.mkdir()

    async def run_turn(self, prompt, thread_id=None, mode="acceptEdits"):
        turn = await codex.begin(self.folder, prompt, thread_id, mode)
        events = [event async for event in turn.events()]
        return turn, events

    async def test_codex_answers_in_the_folder_with_only_the_allowed_environment(self):
        with patch.dict(os.environ, {"MULA_CONNECT_KEY": "mula_device_secret"}):
            turn, events = await self.run_turn("please write a note")
        self.assertEqual(events[-1]["type"], "result")
        self.assertEqual((self.folder / "codex-note.txt").read_text(), "from codex")
        self.assertTrue(codex.THREAD_ID.fullmatch(turn.thread_id))
        call = calls(self.codex_home)[-1]
        self.assertEqual(call["cwd"], str(self.folder.resolve()))
        self.assertEqual(call["prompt"], "please write a note")
        self.assertNotIn("MULA_CONNECT_KEY", call["env"], "no Mula key reaches Codex")
        self.assertTrue(codex.session_exists(codex.environment(), turn.thread_id))

    async def test_read_only_modes_change_nothing_and_a_resume_continues_the_thread(self):
        first, _ = await self.run_turn("hi", mode="manual")
        _, events = await self.run_turn("write please", thread_id=first.thread_id, mode="plan")
        self.assertFalse((self.folder / "codex-note.txt").exists())
        self.assertIn("(resumed)", "".join(event.get("content", "") for event in events))
        self.assertTrue([event for event in events if event["type"] == "tool_result" and event["is_error"]], "the refused write shows")

    async def test_a_thread_this_computer_doesnt_have_ends_with_a_clear_error(self):
        _, events = await self.run_turn("hi", thread_id=THREAD)
        self.assertEqual(events[-1]["type"], "error")
        self.assertIn("codex login status", events[-1]["detail"])

    async def test_without_codex_the_turn_isnt_started(self):
        with patch.object(codex, "environment", lambda: {"PATH": str(self.root / "nothing")}):
            with self.assertRaises(codex.CodexError) as raised:
                await codex.begin(self.folder, "hi", None, "auto")
        self.assertIn("isn't installed", str(raised.exception))


class ServerTests(ConnectCase, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.switch_on()
        self.pick_agent(self.account["id"], "codex")
        link_agent(self.account["id"], "codex")

    def send(self, **fields):
        return self.client.post("/api/agents/operator/chat", json={"message": "hello", "stream": True, **fields})

    def test_a_send_needs_codex_on_your_computer(self):
        helper = jobs.helper_for(self.account["id"])
        helper.last_seen = time.monotonic()
        helper.agents = ("claude",)
        response = self.send()
        self.assertEqual(response.status_code, 409)
        self.assertIn("Codex isn't installed", response.json()["detail"])
        self.assertEqual(self.client.get("/api/chats").json()["chats"], [], "nothing saved")

    def test_workspace_runs_need_claude(self):
        response = self.send(workspace="report", kind="run")
        self.assertEqual(response.status_code, 409)
        self.assertIn("(Claude)", response.json()["detail"])


if __name__ == "__main__":
    unittest.main()
