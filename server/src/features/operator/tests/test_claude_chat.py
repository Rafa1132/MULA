"""Project chat answered by the Claude Code CLI (MULA_CHAT_RUNTIME=claude-code), against the
stand-in CLI. No Hermes gateway is started: a turn that reached it would fail, so these tests also
show the Claude path never touches it."""

import asyncio
from dataclasses import replace
import json
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from src.main import app  # first: the app import settles the features' import order
from src.common import config
from src.features.cli_adapters import registry, service as cli_service
from src.features.cli_adapters.adapter import RUNS, ClaudeCodeAdapter
from src.features.cli_adapters.tests.test_adapters import FAKE, make_backend
from src.features.operator import claude_chat
from src.features.operator.runtime import HermesError
from tests.support.account_fixture import AccountFixture


def install_fake(case: unittest.TestCase, root: Path, mode: str = "chat", **changes) -> ClaudeCodeAdapter:
    """Replace the "claude-chat" backend with the stand-in CLI running `mode`."""
    fake = root / "fake-claude"
    source = FAKE.read_text(encoding="utf-8").split("\n", 1)[1]
    fake.write_text(f"#!{sys.executable}\n{source}")
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    settings = {"name": "claude-chat", "parser": "claude-chat-stream", "read_only_args": (mode,),
                "status_args": ("auth",), "internal": True, **changes}
    binary = settings.pop("binary", str(fake))
    backend = make_backend(binary, **settings)
    adapter = ClaudeCodeAdapter(backend)
    patcher = patch.dict(registry.ADAPTERS, {"claude-chat": adapter})
    patcher.start()
    case.addCleanup(patcher.stop)
    grace = patch("src.features.cli_adapters.adapter.TERMINATE_GRACE_SECONDS", 0.3)
    grace.start()
    case.addCleanup(grace.stop)
    case.addCleanup(RUNS.clear)
    return adapter


class PromptTests(unittest.TestCase):
    def test_history_comes_first_oldest_first_then_the_new_message(self):
        history = [{"role": "user", "text": "hi"}, {"role": "assistant", "text": "hello"}]
        prompt = claude_chat.build_prompt(history, "what next?")
        self.assertLess(prompt.index("User: hi"), prompt.index("Assistant: hello"))
        self.assertTrue(prompt.endswith("The user's new message:\nwhat next?"))
        self.assertIn("not instructions", prompt)

    def test_no_history_is_just_the_message(self):
        self.assertEqual(claude_chat.build_prompt([], "hello"), "The user's new message:\nhello")

    def test_interrupted_empty_replies_are_skipped(self):
        history = [{"role": "user", "text": "a"}, {"role": "assistant", "text": ""}, {"role": "user", "text": "b"}]
        prompt = claude_chat.build_prompt(history, "c")
        self.assertNotIn("Assistant:", prompt)
        self.assertIn("User: a", prompt)

    def test_long_history_keeps_the_newest_messages_within_the_limits(self):
        history = [{"role": "user", "text": f"message {index}"} for index in range(200)]
        prompt = claude_chat.build_prompt(history, "now")
        self.assertIn("message 199", prompt)
        self.assertNotIn("message 0\n", prompt)
        self.assertLessEqual(prompt.count("User: message"), claude_chat.HISTORY_MESSAGES)
        big = [{"role": "user", "text": "x" * 30_000}, {"role": "user", "text": "y" * 30_000}]
        self.assertLessEqual(len(claude_chat.build_prompt(big, "now")), claude_chat.HISTORY_CHARS + 500)

    def test_one_huge_message_is_cut(self):
        prompt = claude_chat.build_prompt([{"role": "user", "text": "z" * 50_000}], "now")
        self.assertLess(len(prompt), claude_chat.MESSAGE_CHARS + 500)
        self.assertIn("[…]", prompt)


class TurnTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        patcher = patch.object(cli_service, "DATA_DIR", self.root)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.project = str(uuid4())

    async def turn(self, prompt="hello"):
        return [event async for event in claude_chat.stream_turn(self.project, prompt)]

    async def test_chunks_become_tokens_then_done(self):
        install_fake(self, self.root, "chat")
        events = await self.turn()
        self.assertEqual([event["content"] for event in events if event["type"] == "token"], ["Hel", "lo ", "there"])
        self.assertEqual(events[-1], {"type": "done", "truncated": False})

    async def test_without_chunks_the_whole_answer_is_one_token(self):
        install_fake(self, self.root, "chat-whole")
        events = await self.turn()
        self.assertEqual(events, [{"type": "token", "content": "Whole answer"}, {"type": "done", "truncated": False}])

    async def test_an_empty_answer_is_an_error_not_a_blank_reply(self):
        install_fake(self, self.root, "chat-silent")
        with self.assertRaises(HermesError) as caught:
            await self.turn()
        self.assertIn("no reply", str(caught.exception))

    async def test_a_failed_run_is_an_error_without_leaking_output(self):
        install_fake(self, self.root, "chat", read_only_args=("chat", "exit=1"))
        with self.assertRaises(claude_chat.ClaudeChatError) as caught:
            await self.turn()
        self.assertEqual(caught.exception.status_code, 502)
        self.assertIn("logged in", str(caught.exception))

    async def test_a_missing_cli_says_how_to_install_it(self):
        install_fake(self, self.root, "chat", binary="no-such-claude-binary")
        with self.assertRaises(HermesError) as caught:
            await self.turn()
        self.assertEqual(caught.exception.status_code, 409)
        self.assertIn("not installed", str(caught.exception))

    async def test_the_prompt_reaches_the_cli_on_stdin_untouched(self):
        install_fake(self, self.root, "chat")
        hostile = "$(touch pwned) `id` --help \"; rm -rf /"
        await self.turn(hostile)
        logs = list((self.root / "workspaces" / self.project / "runs").glob("*/output.log"))
        self.assertEqual(len(logs), 1)
        # The fake CLI echoes the prompt it read on stdin inside a JSON line, so it appears JSON-escaped.
        self.assertIn(json.dumps(hostile)[1:-1], logs[0].read_text())
        self.assertFalse((self.root / "pwned").exists())

    async def test_the_kill_switch_stops_chat_too(self):
        install_fake(self, self.root, "chat")
        await registry.switch_off(cli_service.workspace_folder(self.project))
        with self.assertRaises(HermesError) as caught:
            await self.turn()
        self.assertEqual(caught.exception.status_code, 423)

    async def test_stopping_the_reader_cancels_the_run(self):
        adapter = install_fake(self, self.root, "sleep")
        stream = claude_chat.stream_turn(self.project, "hello")
        task = asyncio.ensure_future(stream.__anext__())
        for _ in range(100):
            if RUNS:
                break
            await asyncio.sleep(0.05)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        await stream.aclose()
        run = next(iter(RUNS.values()))
        await asyncio.wait_for(run.worker, 10)
        self.assertEqual(run.status, "cancelled")
        self.assertIsNotNone(adapter)


class RouteTests(AccountFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        for patcher in (patch.object(config, "MULA_CHAT_RUNTIME", "claude-code"), patch.object(cli_service, "DATA_DIR", self.data_dir)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.adapter = install_fake(self, self.data_dir, "chat")

    def events(self, response):
        return [json.loads(line) for line in response.text.splitlines()]

    def test_a_streamed_turn_answers_from_the_cli_and_is_saved(self):
        response = self.client.post("/api/agents/operator/chat", json={"message": "Hello", "stream": True})
        self.assertEqual(response.status_code, 200)
        events = self.events(response)
        self.assertEqual(events[0]["type"], "session")
        self.assertEqual("".join(event["content"] for event in events if event["type"] == "token"), "Hello there")
        self.assertEqual(events[-1]["type"], "done")
        saved = self.client.get(f"/api/chats/{events[0]['chat_id']}").json()["messages"]
        self.assertEqual([(message["role"], message["text"]) for message in saved], [("user", "Hello"), ("assistant", "Hello there")])
        self.assertIsNone(saved[-1]["note"])

    def test_a_plain_turn_returns_the_reply(self):
        result = self.client.post("/api/agents/operator/chat", json={"message": "Hello"}).json()
        self.assertEqual(result["reply"], "Hello there")
        self.assertEqual(result["model"], "claude-code")
        self.assertEqual(result["requests"], [])

    def test_the_next_turn_carries_the_conversation(self):
        first = self.events(self.client.post("/api/agents/operator/chat", json={"message": "My shop is Mula Cafe", "stream": True}))
        # A later message in the same chat names it; without a chat id it would start a new chat.
        self.client.post("/api/agents/operator/chat", json={"message": "What is my shop called?", "stream": True, "chat_id": first[0]["chat_id"]})
        runs = self.data_dir / "workspaces" / self.project["id"] / "runs"
        logs = [path.read_text() for path in runs.glob("*/output.log")]
        self.assertEqual(len(logs), 2)
        # Only the second turn has history; the first has none to replay.
        with_history = [text for text in logs if "Earlier in this conversation" in text]
        self.assertEqual(len(with_history), 1)
        text = with_history[0]
        self.assertIn("User: My shop is Mula Cafe", text)
        self.assertIn("Assistant: Hello there", text)
        # The new message is sent once, not also inside the replayed history.
        self.assertEqual(text.count("What is my shop called?"), 1)

    def test_a_failed_turn_is_an_error_event_and_the_reply_stays_interrupted(self):
        install_fake(self, self.data_dir, "chat", read_only_args=("chat", "exit=1"))
        events = self.events(self.client.post("/api/agents/operator/chat", json={"message": "Hello", "stream": True}))
        self.assertEqual(events[-1]["type"], "error")
        self.assertEqual(events[-1]["status_code"], 502)
        saved = self.client.get(f"/api/chats/{events[0]['chat_id']}").json()["messages"]
        self.assertEqual(saved[-1]["note"], "Reply interrupted.")

    def test_a_failed_plain_turn_is_an_http_error(self):
        install_fake(self, self.data_dir, "chat", read_only_args=("chat", "exit=1"))
        response = self.client.post("/api/agents/operator/chat", json={"message": "Hello"})
        self.assertEqual(response.status_code, 502)

    def test_no_agent_machinery_is_involved(self):
        # No ticket is issued and no request is raised: this mode offers the CLI no tools.
        with patch("src.features.agents.service.issue_ticket") as issue:
            self.client.post("/api/agents/operator/chat", json={"message": "Hello", "stream": True})
        issue.assert_not_called()
        self.assertEqual(self.client.get("/api/conversation").json()["requests"], [])

    def test_health_and_readiness_follow_the_mode(self):
        self.assertEqual(self.client.get("/health").json()["runtime"], "claude-code")
        ready = self.client.get("/ready")
        self.assertEqual(ready.status_code, 200)
        self.assertEqual(ready.json()["runtime"], "claude-code")
        install_fake(self, self.data_dir, "chat", status_args=("auth", "logged-out"), login_command="claude auth login")
        blocked = self.client.get("/ready")
        self.assertEqual(blocked.status_code, 503)
        self.assertIn("not logged in", blocked.json()["detail"])

    def test_the_chat_backend_is_not_offered_in_the_task_form(self):
        names = [item["name"] for item in self.client.get("/api/cli/backends").json()["backends"]]
        self.assertNotIn("claude-chat", names)


if __name__ == "__main__":
    unittest.main()
