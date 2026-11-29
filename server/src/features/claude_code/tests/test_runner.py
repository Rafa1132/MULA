"""runner.py against a stand-in `claude` that speaks the stream-json protocol. No network, model or
login is involved."""

import asyncio
from contextlib import aclosing
from dataclasses import replace
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from src.main import app  # noqa: F401  first: settles the features' import order
from src.features.cli_adapters import registry
from src.features.cli_adapters.adapter import ClaudeCodeAdapter
from src.features.cli_adapters.safety import set_disabled
from src.features.cli_adapters.tests.test_adapters import make_backend
from src.features.claude_code import runner

FAKE = Path(__file__).parent / "support" / "fake_claude.py"
BASE_ARGS = ("-p", "--input-format", "stream-json", "--output-format", "stream-json", "--permission-prompt-tool", "stdio")


def install_fake_claude(case: unittest.TestCase, root: Path, **changes):
    """Make the "claude-session" backend run the stand-in. Returns its path."""
    fake = root / "fake-claude"
    source = FAKE.read_text(encoding="utf-8").split("\n", 1)[1]
    fake.write_text(f"#!{sys.executable}\n{source}")
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    settings = {"name": "claude-session", "read_only_args": BASE_ARGS, "internal": True, "status_args": ("auth",), **changes}
    binary = settings.pop("binary", str(fake))
    adapter = ClaudeCodeAdapter(make_backend(binary, **settings))
    patcher = patch.dict(registry.ADAPTERS, {"claude-session": adapter})
    patcher.start()
    case.addCleanup(patcher.stop)
    grace = patch.object(runner, "GRACE_SECONDS", 0.3)
    grace.start()
    case.addCleanup(grace.stop)
    return fake


class RunnerTestCase(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.workspace = (self.root / "workspace").resolve()
        self.folder = self.workspace / "files"
        self.folder.mkdir(parents=True)
        install_fake_claude(self, self.root)
        self.addCleanup(runner.LIVE.clear)

    async def begin(self, message, chat="c" * 32, resume=False, mode="manual", session=None):
        return await runner.begin(chat, self.workspace, self.folder, message, session or str(uuid4()), resume, mode)

    async def run_turn(self, message, **kwargs):
        turn = await self.begin(message, **kwargs)
        return turn, [event async for event in turn.events()]

    def seen(self):
        return json.loads((self.folder / "seen.json").read_text())


class TurnTests(RunnerTestCase):
    async def test_a_turn_streams_text_and_ends_with_a_result(self):
        _, events = await self.run_turn("hello")
        kinds = [event["type"] for event in events]
        self.assertEqual(kinds, ["init", "commands", "token", "token", "result"])
        self.assertEqual("".join(event["content"] for event in events if event["type"] == "token"), "Hello")
        self.assertEqual(events[-1]["tokens"], {"input": 1003, "output": 42})
        self.assertNotIn("cost", events[-1], "a subscription has no per-message price to show")

    async def test_first_turn_picks_the_session_and_later_turns_resume_it(self):
        session = str(uuid4())
        await self.run_turn("hello", session=session)
        argv = self.seen()["argv"]
        self.assertEqual(argv[argv.index("--session-id") + 1], session)
        self.assertNotIn("--resume", argv)
        await self.run_turn("hello", session=session, resume=True)
        argv = self.seen()["argv"]
        self.assertEqual(argv[argv.index("--resume") + 1], session)
        self.assertNotIn("--session-id", argv)

    async def test_the_message_goes_to_stdin_never_to_argv(self):
        hostile = "$(touch pwned) --dangerously-skip-permissions `id` ; rm -rf /"
        _, events = await self.run_turn(hostile)
        self.assertEqual("".join(event["content"] for event in events if event["type"] == "token"), "You said: " + hostile)
        self.assertNotIn(hostile, " ".join(self.seen()["argv"]))
        self.assertFalse((self.folder / "pwned").exists())

    async def test_slash_commands_pass_through_untouched(self):
        _, events = await self.run_turn("/cost")
        self.assertEqual([event["type"] for event in events if event["type"] in ("token", "result")], ["token", "result"])
        self.assertEqual(events[-1]["local_command"], "cost")
        self.assertNotIn("/cost", self.seen()["argv"])

    async def test_it_runs_in_the_chats_folder_with_a_minimal_environment(self):
        secrets = {"OPENROUTER_API_KEY": "sk-or-never", "ANTHROPIC_API_KEY": "sk-ant-never", "MULA_TOOLS_KEY": "a" * 64, "MULA_SECRET_KEY": "b" * 64}
        with patch.dict(os.environ, secrets):
            await self.run_turn("hello")
        seen = self.seen()
        self.assertEqual(Path(seen["cwd"]).resolve(), self.folder.resolve())
        for name in secrets:
            self.assertNotIn(name, seen["env"])

    async def test_argv_has_the_permission_prompt_tool_and_never_a_bypass(self):
        await self.run_turn("hello")
        argv = self.seen()["argv"]
        self.assertIn("--permission-prompt-tool", argv)
        self.assertEqual(argv[argv.index("--permission-mode") + 1], "manual")
        for forbidden in ("--dangerously-skip-permissions", "--allow-dangerously-skip-permissions", "bypassPermissions"):
            self.assertNotIn(forbidden, argv)

    async def test_only_known_permission_modes_are_accepted(self):
        for mode in ("acceptEdits", "auto", "plan", "manual"):
            _, events = await self.run_turn("hello", mode=mode)
            self.assertEqual(events[-1]["type"], "result")
        for bad in ("bypassPermissions", "dontAsk", "", "manual --foo", "auto --foo"):
            with self.subTest(mode=bad):
                with self.assertRaises(runner.TurnError) as caught:
                    await self.begin("hello", mode=bad)
                self.assertEqual(caught.exception.status, 422)

    async def test_bad_input_is_refused_before_anything_starts(self):
        for message in ("", "   ", "a\x00b", "x" * (runner.MAX_MESSAGE_CHARS + 1)):
            with self.subTest(message=message[:8]):
                with self.assertRaises(runner.TurnError) as caught:
                    await self.begin(message)
                self.assertEqual(caught.exception.status, 422)
        self.assertEqual(runner.LIVE, {})

    async def test_a_missing_folder_or_binary_is_a_clear_refusal(self):
        self.folder.rmdir()
        with self.assertRaises(runner.TurnError) as caught:
            await self.begin("hello")
        self.assertEqual(caught.exception.status, 409)
        self.folder.mkdir()
        install_fake_claude(self, self.root, binary="no-such-claude")
        with self.assertRaises(runner.TurnError) as caught:
            await self.begin("hello")
        self.assertIn("not installed", str(caught.exception))
        self.assertEqual(runner.LIVE, {})

    async def test_a_cli_that_ends_without_answering_is_an_error(self):
        _, events = await self.run_turn("noresult")
        self.assertEqual(events[-1]["type"], "error")
        self.assertIn("logged in", events[-1]["detail"])
        self.assertNotIn("not logged in", json.dumps(events))

    async def test_one_live_turn_per_chat(self):
        first = await self.begin("slow", chat="a" * 32)
        with self.assertRaises(runner.TurnError) as caught:
            await self.begin("hello", chat="a" * 32)
        self.assertEqual(caught.exception.status, 409)
        other = await self.begin("slow", chat="b" * 32)
        for turn in (first, other):
            turn.interrupt()
            [event async for event in turn.events()]
        self.assertEqual(runner.LIVE, {})
        _, events = await self.run_turn("hello", chat="a" * 32)
        self.assertEqual(events[-1]["type"], "result")


class PermissionTests(RunnerTestCase):
    async def drive(self, allow):
        turn = await self.begin("ask-write")
        events = []
        async for event in turn.events():
            events.append(event)
            if event["type"] == "permission_request":
                self.assertTrue(turn.decide(event["request_id"], allow))
        return events

    async def test_the_prompt_reaches_the_ui_and_allow_runs_the_tool(self):
        events = await self.drive(True)
        request = next(event for event in events if event["type"] == "permission_request")
        self.assertEqual((request["tool"], request["request_id"]), ("Write", "req-1"))
        self.assertTrue(request["suggests_accept_edits"])
        self.assertNotIn("raw_input", request)
        self.assertTrue((self.folder / "note.txt").exists())
        self.assertEqual([event for event in events if event["type"] == "permission_answered"][0]["allow"], True)
        self.assertEqual(events[-1]["denied_tools"], [])

    async def test_deny_leaves_the_file_alone_and_tells_claude(self):
        events = await self.drive(False)
        self.assertFalse((self.folder / "note.txt").exists())
        result = next(event for event in events if event["type"] == "tool_result")
        self.assertTrue(result["is_error"])
        self.assertEqual(events[-1]["denied_tools"], ["Write"])

    async def test_an_unknown_or_repeated_answer_changes_nothing(self):
        turn = await self.begin("ask-write")
        async for event in turn.events():
            if event["type"] == "permission_request":
                self.assertFalse(turn.decide("not-a-request", True))
                self.assertTrue(turn.decide(event["request_id"], False))
                self.assertFalse(turn.decide(event["request_id"], True), "the second answer is ignored")
        self.assertFalse((self.folder / "note.txt").exists())

    async def test_an_unanswered_prompt_is_denied_after_the_timeout(self):
        with patch.object(runner, "PERMISSION_SECONDS", 0.3):
            _, events = await self.run_turn("ask-write")
        answered = next(event for event in events if event["type"] == "permission_answered")
        self.assertEqual((answered["allow"], answered["expired"]), (False, True))
        self.assertFalse((self.folder / "note.txt").exists())
        self.assertEqual(events[-1]["type"], "result")

    async def test_stopping_the_reader_denies_what_is_waiting_and_kills_the_process(self):
        turn = await self.begin("ask-write")
        stream = turn.events()
        async for event in stream:
            if event["type"] == "permission_request":
                break
        await stream.aclose()
        self.assertEqual(turn.pending, {})
        self.assertFalse((self.folder / "note.txt").exists())
        self.assertIsNotNone(turn.process.returncode if turn.process.returncode is not None else await asyncio.wait_for(turn.process.wait(), 5))
        self.assertEqual(runner.LIVE, {})


class StoppingTests(RunnerTestCase):
    async def test_interrupt_ends_the_turn_and_keeps_going_afterwards(self):
        turn = await self.begin("slow")
        events = []
        async for event in turn.events():
            events.append(event)
            if event["type"] == "token":
                turn.interrupt()
        self.assertEqual(events[-1]["subtype"], "error_during_execution")
        self.assertTrue(events[-1]["is_error"])

    async def alive(self, pid):
        for _ in range(40):
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return False
            await asyncio.sleep(0.05)
        return True

    async def test_closing_the_stream_kills_the_whole_process_tree(self):
        turn = await self.begin("stuck")
        stream = turn.events()
        async for event in stream:
            if event["type"] == "token":
                break
        child = int((self.folder / "child.pid").read_text())
        os.kill(child, 0)
        await stream.aclose()
        self.assertFalse(await self.alive(child), "the grandchild survived")

    async def test_the_kill_switch_stops_live_turns_and_blocks_new_ones(self):
        turn = await self.begin("stuck")
        stream = turn.events()
        async for event in stream:
            if event["type"] == "token":
                break
        child = int((self.folder / "child.pid").read_text())
        self.assertEqual(await registry.switch_off(self.workspace), 1)
        self.assertFalse(await self.alive(child))
        await stream.aclose()
        with self.assertRaises(runner.TurnError) as caught:
            await self.begin("hello")
        self.assertEqual(caught.exception.status, 423)
        set_disabled(self.workspace, False)

    async def test_a_closed_page_under_level_triggered_cancellation_still_frees_the_chat(self):
        """Starlette cancels a response with an anyio scope, which re-cancels every await in a
        `finally` block. The turn must be released without awaiting anything."""
        import anyio
        turn = await self.begin("stuck", chat="d" * 32)

        async def read():
            async for _ in turn.events():
                pass

        async with anyio.create_task_group() as group:
            group.start_soon(read)
            for _ in range(100):
                if (self.folder / "child.pid").exists():
                    break
                await asyncio.sleep(0.05)
            group.cancel_scope.cancel()
        self.assertEqual(runner.LIVE, {}, "the chat is free the moment the reader goes away")
        child = int((self.folder / "child.pid").read_text())
        self.assertFalse(await self.alive(child), "and the CLI and its children are gone")
        _, events = await self.run_turn("hello", chat="d" * 32)
        self.assertEqual(events[-1]["type"], "result")

    async def test_a_pending_prompt_is_denied_when_the_page_is_closed_the_same_way(self):
        import anyio
        turn = await self.begin("ask-write", chat="e" * 32)

        async def read():
            # As the chat route does: the generator is closed when the page's response is cancelled.
            async with aclosing(turn.events()) as events:
                async for event in events:
                    if event["type"] == "permission_request":
                        await asyncio.sleep(60)

        async with anyio.create_task_group() as group:
            group.start_soon(read)
            for _ in range(100):
                if turn.pending:
                    break
                await asyncio.sleep(0.05)
            group.cancel_scope.cancel()
        self.assertEqual((runner.LIVE, turn.pending), ({}, {}))
        await asyncio.wait_for(turn.process.wait(), 5)
        self.assertFalse((self.folder / "note.txt").exists())

    async def test_a_turn_nobody_reads_is_cleaned_up(self):
        """A response that never starts (the browser left right after the headers) never calls events()."""
        with patch.object(runner, "ORPHAN_SECONDS", 0.5):
            turn = await self.begin("stuck", chat="f" * 32)
            for _ in range(100):
                if (self.folder / "child.pid").exists():
                    break
                await asyncio.sleep(0.05)
            child = int((self.folder / "child.pid").read_text())
            await asyncio.sleep(1.2)
        self.assertEqual(runner.LIVE, {})
        self.assertFalse(await self.alive(child))
        self.assertIsNotNone(turn.process.returncode)

    async def test_releasing_a_turn_is_safe_to_repeat(self):
        turn = await self.begin("hello", chat="9" * 32)
        turn.release()
        turn.release()
        await turn.cancel()
        self.assertEqual(runner.LIVE, {})

    async def test_a_normal_finish_lets_the_cli_exit_by_itself(self):
        turn, events = await self.run_turn("hello", chat="8" * 32)
        self.assertEqual(events[-1]["type"], "result")
        self.assertEqual(turn.process.returncode, 0, "not killed: it exited on its own after the result")

    async def test_a_runaway_output_is_stopped(self):
        install_fake_claude(self, self.root, max_output_bytes=50_000)
        _, events = await self.run_turn("flood")
        self.assertEqual(events[-1]["type"], "error")
        self.assertIn("too much output", events[-1]["detail"])

    async def test_an_oversized_line_is_stopped(self):
        with patch.object(runner, "LINE_LIMIT", 50_000):
            _, events = await self.run_turn("bigline")
        self.assertEqual(events[-1]["type"], "error")
        self.assertIn("oversized", events[-1]["detail"])

    async def test_a_turn_that_never_ends_is_stopped_at_the_timeout(self):
        install_fake_claude(self, self.root, timeout_seconds=1)
        _, events = await self.run_turn("stuck")
        self.assertEqual(events[-1]["type"], "error")
        self.assertIn("too long", events[-1]["detail"])


if __name__ == "__main__":
    unittest.main()
