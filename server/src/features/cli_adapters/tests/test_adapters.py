"""The adapter layer against real processes: a stand-in CLI that echoes what it receives, spawns
children, floods output or reports its environment. No network, no model, no real CLI login."""

import asyncio
from dataclasses import replace
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from src.common.paths import PROJECT_ROOT
from src.features.cli_adapters import registry, safety
from src.features.cli_adapters.adapter import (RUNS, ClaudeCodeAdapter, CodexAdapter, GenericAdapter, RunOptions,
                                               terminate_tree)
from src.features.cli_adapters.backends import Backend, ConfigError, load_backends, parse_backend
from src.features.cli_adapters.safety import AdapterError, approve_write

FAKE = Path(__file__).parent / "support" / "fake_cli.py"
HOSTILE_TASK = "$(touch pwned); `touch pwned2` \"quoted\" 'single' ; && | > --help -rf --dangerously-skip-permissions\nsecond line"


def make_backend(binary: str, **changes) -> Backend:
    backend = Backend(
        name="fake", label="Fake CLI", binary=binary, parser="plain-text", task_via="stdin",
        read_only_args=("echo", "stdin"), write_args=("echo", "stdin", "write"), add_dir_flag="--add-dir",
        env_allow=("PATH",), timeout_seconds=30, max_output_bytes=1_000_000, status_args=None,
        login_command="fake login", install_hint="Install the fake.",
    )
    return replace(backend, **changes)


class AdapterTestCase(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        # The fake runs under the interpreter running these tests, wherever that lives.
        self.fake = self.root / "fake-cli"
        source = FAKE.read_text(encoding="utf-8").split("\n", 1)[1]
        self.fake.write_text(f"#!{sys.executable}\n{source}")
        self.fake.chmod(self.fake.stat().st_mode | stat.S_IXUSR)
        self.addCleanup(RUNS.clear)
        # Registered after the folder cleanup, so it runs first: let every run finish writing its
        # record before the workspace is deleted.
        self.addAsyncCleanup(self.settle_runs)
        # A process tree keeps the pipes open after SIGTERM kills its leader, so every tree kill
        # waits out the grace period before SIGKILL. Keep that short here.
        grace = patch("src.features.cli_adapters.adapter.TERMINATE_GRACE_SECONDS", 0.3)
        grace.start()
        self.addCleanup(grace.stop)

    def adapter(self, kind=GenericAdapter, **changes):
        binary = changes.pop("binary", str(self.fake))
        return kind(make_backend(binary, **changes))

    async def settle_runs(self):
        for run in list(RUNS.values()):
            if not run.done:
                run.stop_reason = run.stop_reason or "cancelled"
                await terminate_tree(run)
            if run.worker is not None:
                await asyncio.wait_for(run.worker, 10)

    async def collect(self, adapter, run_id, timeout=15):
        events = []

        async def gather():
            async for event in adapter.stream(run_id):
                events.append(event)

        await asyncio.wait_for(gather(), timeout)
        return events

    async def run_to_end(self, adapter, task="hello", options=None):
        run_id = await adapter.start(task, self.workspace, options)
        events = await self.collect(adapter, run_id)
        return run_id, events, adapter.result(run_id)

    async def wait_for_line(self, adapter, run_id, wanted):
        async def wait():
            async for event in adapter.stream(run_id):
                if event.get("text") == wanted:
                    return
        await asyncio.wait_for(wait(), 10)


class EachAdapterTests(AdapterTestCase):
    async def test_each_adapter_starts_streams_and_returns_a_result(self):
        for kind in (ClaudeCodeAdapter, CodexAdapter, GenericAdapter):
            with self.subTest(kind=kind.__name__):
                adapter = self.adapter(kind, read_only_args=("echo", "stdin", "exit=3"))
                run_id, events, result = await self.run_to_end(adapter, "list my files")
                statuses = [event["status"] for event in events if event["type"] == "status"]
                self.assertEqual(statuses, ["running", "failed"])
                self.assertEqual(result["exitCode"], 3)
                self.assertEqual(result["status"], "failed")
                echoed = json.loads(result["finalMessage"])
                self.assertEqual(echoed["stdin"], "list my files")
                # The run happened in its own folder under the workspace's runs/.
                self.assertEqual(Path(echoed["cwd"]).resolve(), (self.workspace / "runs" / run_id).resolve())
                self.assertEqual(result["artifacts"], [])

    async def test_success_and_stream_replay(self):
        adapter = self.adapter()
        run_id, events, result = await self.run_to_end(adapter)
        self.assertEqual(result["exitCode"], 0)
        self.assertEqual(result["status"], "succeeded")
        # A second stream() (a reconnect) replays the same events.
        self.assertEqual(await self.collect(adapter, run_id), events)
        self.assertEqual([event["seq"] for event in events], list(range(len(events))))

    async def test_claude_stream_json_is_shown_readably_and_final_message_comes_from_result(self):
        adapter = self.adapter(ClaudeCodeAdapter, parser="claude-stream-json", read_only_args=("claude",))
        _, events, result = await self.run_to_end(adapter)
        lines = [event["text"] for event in events if event["type"] == "line"]
        self.assertEqual(lines, ["thinking aloud"])
        self.assertEqual(result["finalMessage"], "the final answer")

    async def test_artifacts_are_listed_and_engine_files_are_not(self):
        adapter = self.adapter(read_only_args=("artifact",))
        run_id, _, result = await self.run_to_end(adapter)
        self.assertEqual(result["artifacts"], ["notes.txt"])
        self.assertTrue((self.workspace / "runs" / run_id / "run.json").is_file())
        self.assertTrue((self.workspace / "runs" / run_id / "output.log").is_file())

    async def test_result_before_the_run_ends_is_refused(self):
        adapter = self.adapter(read_only_args=("sleep",))
        run_id = await adapter.start("wait", self.workspace)
        with self.assertRaises(AdapterError) as caught:
            adapter.result(run_id)
        self.assertEqual(caught.exception.code, "not_finished")
        await adapter.cancel(run_id)

    async def test_unknown_run_is_refused(self):
        with self.assertRaises(AdapterError) as caught:
            self.adapter().result("0" * 32)
        self.assertEqual(caught.exception.code, "unknown_run")


class CancelAndLimitTests(AdapterTestCase):
    async def test_cancel_kills_the_whole_process_tree(self):
        adapter = self.adapter(read_only_args=("tree",))
        run_id = await adapter.start("go", self.workspace)
        await self.wait_for_line(adapter, run_id, "ready")
        child = int((self.workspace / "runs" / run_id / "child.pid").read_text())
        os.kill(child, 0)  # alive before the cancel
        await adapter.cancel(run_id)
        self.assertEqual(adapter.result(run_id)["status"], "cancelled")
        for _ in range(40):
            try:
                os.kill(child, 0)
            except ProcessLookupError:
                return
            await asyncio.sleep(0.05)
        self.fail("the grandchild survived the cancel")

    async def test_timeout_is_enforced_and_kills_the_tree(self):
        adapter = self.adapter(read_only_args=("tree",))
        started = time.monotonic()
        run_id, _, result = await self.run_to_end(adapter, options=RunOptions(timeout_seconds=1))
        self.assertLess(time.monotonic() - started, 10)
        self.assertEqual(result["status"], "timeout")
        child = int((self.workspace / "runs" / run_id / "child.pid").read_text())
        for _ in range(40):
            try:
                os.kill(child, 0)
            except ProcessLookupError:
                return
            await asyncio.sleep(0.05)
        self.fail("the grandchild survived the timeout")

    async def test_callers_cannot_raise_the_backend_limits(self):
        adapter = self.adapter(timeout_seconds=1, read_only_args=("sleep",))
        started = time.monotonic()
        _, _, result = await self.run_to_end(adapter, options=RunOptions(timeout_seconds=500))
        self.assertLess(time.monotonic() - started, 10)
        self.assertEqual(result["status"], "timeout")

    async def test_output_size_limit_stops_a_flood(self):
        adapter = self.adapter(read_only_args=("flood",))
        run_id, _, result = await self.run_to_end(adapter, options=RunOptions(max_output_bytes=20_000))
        self.assertEqual(result["status"], "output_limit")
        self.assertLessEqual(RUNS[run_id].bytes_seen, 20_000 + 4096)
        log = (self.workspace / "runs" / run_id / "output.log").stat().st_size
        self.assertLess(log, 100_000)


class UntrustedInputTests(AdapterTestCase):
    async def test_task_text_reaches_stdin_untouched(self):
        _, _, result = await self.run_to_end(self.adapter(), HOSTILE_TASK)
        self.assertEqual(json.loads(result["finalMessage"])["stdin"], HOSTILE_TASK)
        self.assertEqual(os.listdir(self.workspace / "runs" / next(iter(RUNS))), ["output.log", "run.json"])

    async def test_task_text_is_one_argument_after_double_dash_and_runs_nothing(self):
        adapter = self.adapter(task_via="argv", read_only_args=("echo",))
        run_id, _, result = await self.run_to_end(adapter, HOSTILE_TASK)
        argv = json.loads(result["finalMessage"])["argv"]
        self.assertEqual(argv, ["echo", "--", HOSTILE_TASK])
        for folder in (self.workspace / "runs" / run_id, self.workspace, Path.cwd()):
            self.assertFalse((folder / "pwned").exists())
            self.assertFalse((folder / "pwned2").exists())

    async def test_bad_tasks_are_refused(self):
        adapter = self.adapter()
        for task in ("", "   ", "a\x00b", "x" * 20_001):
            with self.subTest(task=task[:10]):
                with self.assertRaises(AdapterError) as caught:
                    await adapter.start(task, self.workspace)
                self.assertEqual(caught.exception.code, "bad_task")

    async def test_child_environment_has_no_secrets(self):
        secrets = {
            "OPENROUTER_API_KEY": "sk-or-v1-should-never-arrive", "ANTHROPIC_API_KEY": "sk-ant-api-never",
            "MULA_SECRET_KEY": "a" * 64, "MULA_TOOLS_KEY": "b" * 64, "HERMES_API_KEY": "hermes-never",
            "AWS_SECRET_ACCESS_KEY": "aws-never", "GITHUB_TOKEN": "ghp_never",
        }
        # Even a careless config that allows these names must not pass them on.
        adapter = self.adapter(read_only_args=("env",), env_allow=("PATH", *secrets))
        with patch.dict(os.environ, secrets):
            _, _, result = await self.run_to_end(adapter)
        child_environment = json.loads(result["finalMessage"])
        self.assertIn("PATH", child_environment)
        for name, value in secrets.items():
            self.assertNotIn(name, child_environment)
            self.assertNotIn(value, json.dumps(child_environment))

    async def test_default_environment_is_only_the_allowlist(self):
        adapter = self.adapter(read_only_args=("env",))
        with patch.dict(os.environ, {"SOMETHING_ELSE": "x"}):
            _, _, result = await self.run_to_end(adapter)
        # The Python interpreter running the fake adds these two to its own environment (macOS
        # text encoding and locale coercion); they are not passed by Mula. Nothing else is expected.
        names = set(json.loads(result["finalMessage"])) - {"__CF_USER_TEXT_ENCODING", "LC_CTYPE"}
        self.assertEqual(names, {"PATH"})

    async def test_secrets_in_output_are_redacted_everywhere(self):
        adapter = self.adapter(read_only_args=("secret",))
        run_id, events, result = await self.run_to_end(adapter)
        everything = json.dumps(events) + result["finalMessage"]
        everything += (self.workspace / "runs" / run_id / "output.log").read_text()
        everything += (self.workspace / "runs" / run_id / "run.json").read_text()
        self.assertNotIn("sk-abcdefghijklmnopqrstuvwxyz0123", everything)
        self.assertNotIn("Bearer abcdefghijklmnop1234", everything)
        self.assertIn("[redacted]", everything)


class ApprovalAndSwitchTests(AdapterTestCase):
    async def test_write_access_is_blocked_without_approval(self):
        adapter = self.adapter()
        with self.assertRaises(AdapterError) as caught:
            await adapter.start("edit things", self.workspace, RunOptions(write=True))
        self.assertEqual(caught.exception.code, "approval_required")
        self.assertEqual(RUNS, {})
        self.assertFalse((self.workspace / "runs").exists())

    async def test_extra_write_folders_need_an_approved_write_run(self):
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir()
        with self.assertRaises(AdapterError) as caught:
            await self.adapter().start("x", self.workspace, RunOptions(write_dirs=[str(elsewhere)]))
        self.assertEqual(caught.exception.code, "approval_required")

    async def test_read_only_is_the_default_and_write_changes_the_invocation(self):
        adapter = self.adapter()
        _, _, read_only = await self.run_to_end(adapter)
        self.assertNotIn("write", json.loads(read_only["finalMessage"])["argv"])
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir()
        approval = approve_write("owner-1")
        options = RunOptions(write=True, approval=approval, write_dirs=[str(elsewhere)])
        run_id, _, written = await self.run_to_end(adapter, options=options)
        argv = json.loads(written["finalMessage"])["argv"]
        self.assertEqual(argv, ["echo", "stdin", "write", "--add-dir", str(elsewhere.resolve())])
        record = json.loads((self.workspace / "runs" / run_id / "run.json").read_text())
        self.assertEqual(record["approval"]["approved_by"], "owner-1")
        self.assertTrue(record["write"])

    async def test_backend_without_a_write_mode_refuses_even_approved_writes(self):
        adapter = self.adapter(write_args=None)
        with self.assertRaises(AdapterError) as caught:
            await adapter.start("x", self.workspace, RunOptions(write=True, approval=approve_write("owner-1")))
        self.assertEqual(caught.exception.code, "write_unsupported")

    async def test_broad_write_folders_are_refused(self):
        for broad in (str(PROJECT_ROOT), str(Path.home()), "/"):
            with self.subTest(folder=broad):
                with self.assertRaises(AdapterError) as caught:
                    options = RunOptions(write=True, approval=approve_write("owner-1"), write_dirs=[broad])
                    await self.adapter().start("x", self.workspace, options)
                self.assertEqual(caught.exception.code, "bad_write_dir")

    async def test_runs_never_live_in_the_repo_root_or_home(self):
        for forbidden in (PROJECT_ROOT, Path.home(), Path("/")):
            with self.subTest(folder=str(forbidden)):
                with self.assertRaises(AdapterError) as caught:
                    await self.adapter().start("x", forbidden)
                self.assertEqual(caught.exception.code, "bad_workdir")

    async def test_kill_switch_blocks_new_runs_and_cancels_running_ones(self):
        adapter = self.adapter(read_only_args=("sleep",))
        with patch.dict(registry.ADAPTERS, {"fake": adapter}):
            run_id = await adapter.start("long job", self.workspace)
            await self.wait_for_line(adapter, run_id, "ready")
            cancelled = await registry.switch_off(self.workspace)
            self.assertEqual(cancelled, 1)
            self.assertEqual(adapter.result(run_id)["status"], "cancelled")
            with self.assertRaises(AdapterError) as caught:
                await adapter.start("again", self.workspace)
            self.assertEqual(caught.exception.code, "disabled")
            registry.switch_on(self.workspace)
            # Switched back on: runs start again (with an adapter that finishes by itself).
            await self.run_to_end(self.adapter())

    async def test_run_record_has_a_short_summary_not_the_whole_task(self):
        long_task = "summarise sk-abcdefghijklmnopqrstuvwxyz0123 " + "word " * 200
        run_id, _, _ = await self.run_to_end(self.adapter(), long_task)
        text = (self.workspace / "runs" / run_id / "run.json").read_text()
        record = json.loads(text)
        self.assertLessEqual(len(record["task_summary"]), 120)
        self.assertNotIn("sk-abcdefghijklmnopqrstuvwxyz0123", text)
        self.assertNotIn("PATH", text)
        self.assertEqual(record["status"], "succeeded")
        self.assertEqual(record["exit_code"], 0)
        self.assertIsNotNone(record["ended_at"])


class StatusTests(AdapterTestCase):
    async def test_not_installed_needs_setup_with_the_install_step(self):
        adapter = self.adapter(binary="definitely-not-installed-cli")
        status = await adapter.status()
        self.assertEqual(status["state"], "needs_setup")
        self.assertFalse(status["checklist"][0]["done"])

    async def test_logged_in_and_logged_out_show_the_command_to_run(self):
        logged_in = self.adapter(ClaudeCodeAdapter, status_args=("auth",))
        ready = await logged_in.status()
        self.assertEqual(ready["state"], "logged_in")
        self.assertTrue(ready["ready"])
        logged_out = self.adapter(ClaudeCodeAdapter, status_args=("auth", "logged-out"))
        status = await logged_out.status()
        self.assertEqual(status["state"], "installed")
        # Installed but not logged in must not be startable from the task form.
        self.assertFalse(status["ready"])
        self.assertEqual(status["command"], "fake login")

    async def test_unreadable_login_check_is_an_error(self):
        adapter = self.adapter(ClaudeCodeAdapter, status_args=("echo",))
        self.assertEqual((await adapter.status())["state"], "error")

    async def test_unverified_cli_is_listed_but_cannot_start(self):
        adapter = self.adapter(CodexAdapter, read_only_args=None, write_args=None)
        self.assertEqual((await adapter.status())["state"], "needs_setup")
        with self.assertRaises(AdapterError) as caught:
            await adapter.start("x", self.workspace)
        self.assertEqual(caught.exception.code, "not_runnable")


class ConfigTests(unittest.TestCase):
    def test_shipped_config_loads_and_keeps_dangerous_flags_out(self):
        backends = load_backends()
        self.assertEqual(set(backends), {"claude-code", "claude-session", "codex", "generic"})
        claude = backends["claude-code"]
        self.assertTrue(claude.runnable)
        for flag in ("-p", "--restricted", "--permission-mode", "plan"):
            self.assertIn(flag, claude.read_only_args)
        text = (Path(__file__).parents[1] / "backends.json").read_text()
        for forbidden in ("dangerously", "bypassPermissions"):
            self.assertNotIn(forbidden, text)
        # A chat's Claude Code session: internal (not in the task form), asks the host before an edit or
        # command (stdio prompt tool), and has no write mode of its own and no bypass flag.
        session = backends["claude-session"]
        self.assertTrue(session.internal)
        self.assertIsNone(session.write_args)
        self.assertEqual(session.read_only_args[session.read_only_args.index("--permission-prompt-tool") + 1], "stdio")
        for flag in ("-p", "--input-format", "--include-partial-messages", "--setting-sources"):
            self.assertIn(flag, session.read_only_args)
        self.assertFalse(claude.internal)
        # Codex's flags are unverified, so it can't be started.
        self.assertFalse(backends["codex"].runnable)
        self.assertFalse(backends["generic"].runnable)

    def test_shipped_claude_environment_has_no_secret_names(self):
        claude = load_backends()["claude-code"]
        for name in claude.env_allow:
            self.assertIsNone(safety.SECRET_NAME.search(name), name)
        source = {"PATH": "/bin", "USER": "me", "ANTHROPIC_API_KEY": "x", "OPENROUTER_API_KEY": "y"}
        self.assertEqual(safety.build_environment(claude, source), {"PATH": "/bin", "USER": "me"})

    def test_bad_config_is_refused(self):
        good = {"task_via": "stdin", "parser": "plain-text", "timeout_seconds": 1, "max_output_bytes": 1, "env_allow": []}
        parse_backend("ok", good)
        for change in ({"task_via": "shell"}, {"parser": "magic"}, {"timeout_seconds": 0}, {"max_output_bytes": True}, {"env_allow": "PATH"}):
            with self.subTest(change=change):
                with self.assertRaises(ConfigError):
                    parse_backend("bad", {**good, **change})


if __name__ == "__main__":
    unittest.main()
