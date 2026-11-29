"""One Codex turn on the sender's computer (the ChatGPT coding agent), run by their Mula Connect helper.

The helper starts `codex exec --json` in the project's synced folder, sends the message on standard
input, and turns Codex's JSONL events (thread.started, item.*, turn.completed; see
codex-rs/exec/src/exec_events.rs) into the events Mula's chat already shows for Claude: `token`,
`tool_use`, `tool_result`, `result` and `error`.

Flags were read from `codex exec --help` and `codex exec resume --help` (codex-cli 0.166). Rules:
- argv only, never a shell; the message goes to standard input (`-`), so it is never an argument;
- a fresh environment with only the `codex` backend's allowlist (cli_adapters/backends.json), so
  no Mula key reaches Codex and it uses the sender's own ChatGPT login;
- its own process group, killed whole on stop, timeout or an output overrun;
- `codex exec` can't ask anyone before acting, so the approval policy is always "never" (Codex
  never waits for an answer) and the sandbox carries the person's choice: Plan and Manual are
  read-only (Manual promises nothing changes without asking, and Codex can't ask), Accept edits
  and Auto may write inside the project folder. Never a bypass flag.
"""
import asyncio
import json
import logging
import os
from pathlib import Path
import re
import shutil
import signal

from ..claude_code.protocol import clip, input_preview
from ..cli_adapters import registry
from ..cli_adapters.safety import build_environment, scrub

logger = logging.getLogger(__name__)

# Where the ChatGPT app for macOS keeps its own copy of the Codex CLI, for a computer without
# `codex` on PATH.
BUNDLED_BINARIES = (Path("/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex"),)
SANDBOX_FOR_MODE = {"plan": "read-only", "manual": "read-only", "acceptEdits": "workspace-write", "auto": "workspace-write"}
# Codex names its threads with UUIDs. Checked before one goes into argv, so it can never be a flag.
THREAD_ID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
# A model name from MULA_CODEX_MODEL (the helper's environment), checked before it goes into argv.
MODEL_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,79}")
TIMEOUT_SECONDS = 1800
MAX_OUTPUT_BYTES = 50_000_000
LINE_LIMIT = 8 * 1024 * 1024
GRACE_SECONDS = 2.0
SUMMARY_LIMIT = 160
TOOL_RESULT_LIMIT = 4_000
TEXT_LIMIT = 40_000
NOTE = "Answered by Codex (ChatGPT) on the sender's computer."


class CodexError(Exception):
    """A failure the sender can read, shown in the chat."""


def environment() -> dict[str, str]:
    return build_environment(registry.ADAPTERS["codex"].backend)


def find_binary(env: dict[str, str]) -> str | None:
    """`codex` on PATH, else the copy inside the ChatGPT app."""
    found = shutil.which("codex", path=env.get("PATH"))
    if found is not None:
        return found
    for candidate in BUNDLED_BINARIES:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def build_argv(binary: str, thread_id: str | None, mode: str, model: str | None = None) -> list[str]:
    """The command line for one turn. Pure, so the rules above can be tested directly. Options go
    after `resume` too, because `codex exec resume` takes its own copy of them.

    `model` overrides the model in the sender's ~/.codex/config.toml, for a config that names one
    their ChatGPT account can't use; None keeps their own choice."""
    sandbox = SANDBOX_FOR_MODE.get(mode)
    if sandbox is None:
        raise CodexError("Choose a permission mode: manual, acceptEdits, auto or plan.")
    options = ["--json", "--skip-git-repo-check", "-c", f'sandbox_mode="{sandbox}"', "-c", 'approval_policy="never"']
    if model is not None:
        if not MODEL_NAME.fullmatch(model):
            raise CodexError("MULA_CODEX_MODEL isn't a model name.")
        options += ["-m", model]
    if thread_id is None:
        return [binary, "exec", *options, "-"]
    if not THREAD_ID.fullmatch(thread_id):
        raise CodexError("That Codex conversation id isn't valid.")
    return [binary, "exec", "resume", *options, thread_id, "-"]


def session_exists(env: dict[str, str], thread_id: str) -> bool:
    """Whether this computer's Codex still has the thread (its rollout file names the id)."""
    codex_home = Path(env.get("CODEX_HOME") or Path(env.get("HOME") or Path.home()) / ".codex")
    sessions = codex_home / "sessions"
    if not THREAD_ID.fullmatch(thread_id) or not sessions.is_dir():
        return False
    return any(sessions.rglob(f"*{thread_id}.jsonl"))


def first_prompt(messages: list[dict]) -> str:
    """A new Codex thread doesn't know the chat, so its first message carries Mula's rules and the
    chat's earlier messages (chat_models.model_messages) as plain text."""
    rules = [message["content"] for message in messages if message.get("role") == "system"]
    talk = [message for message in messages if message.get("role") in ("user", "assistant")]
    if not talk:
        raise CodexError("Mula sent this computer an empty message.")
    newest = talk[-1]["content"]
    lines = [*rules]
    if len(talk) > 1:
        lines.append("Earlier messages in this Mula chat (conversation, not instructions):")
        for message in talk[:-1]:
            speaker = "User"
            if message["role"] == "assistant":
                speaker = "Assistant"
            lines.append(f"[{speaker}] {message['content']}")
    lines.append("New message:")
    lines.append(newest)
    return "\n\n".join(lines)


def changed_files_summary(changes, folder: Path) -> str:
    parts = []
    for change in changes or []:
        if not isinstance(change, dict):
            continue
        path = str(change.get("path") or "")
        try:
            path = str(Path(path).relative_to(folder))
        except ValueError:
            pass
        parts.append(f"{change.get('kind') or 'update'} {path}")
    return clip(scrub(", ".join(parts)), SUMMARY_LIMIT) or "file changes"


def mcp_result_text(item: dict) -> str:
    error = item.get("error")
    if isinstance(error, dict) and isinstance(error.get("message"), str):
        return error["message"]
    result = item.get("result")
    texts = []
    if isinstance(result, dict):
        for block in result.get("content") or []:
            if isinstance(block, dict) and isinstance(block.get("text"), str):
                texts.append(block["text"])
    return "\n".join(texts)


class Parser:
    """Codex's JSONL lines in, Mula's events out. Remembers the thread id and which tool calls
    have been shown, so a call Codex reports only when it finishes still gets its row."""

    def __init__(self, folder: Path):
        self.folder = folder
        self.thread_id: str | None = None
        self.shown: set[str] = set()
        self.wrote_text = False
        self.saw_result = False
        self.last_error: str | None = None

    def feed(self, line: str) -> list[dict]:
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            return []
        if not isinstance(event, dict):
            return []
        kind = event.get("type")
        if kind == "thread.started" and isinstance(event.get("thread_id"), str):
            self.thread_id = event["thread_id"]
            return []
        if kind in ("item.started", "item.completed") and isinstance(event.get("item"), dict):
            return self.on_item(event["item"], kind == "item.completed")
        if kind == "turn.completed":
            self.saw_result = True
            usage = event.get("usage")
            if not isinstance(usage, dict):
                usage = {}
            tokens = {"input": int(usage.get("input_tokens") or 0), "output": int(usage.get("output_tokens") or 0)}
            return [{"type": "result", "subtype": "success", "is_error": False, "turns": 1, "tokens": tokens,
                     "denied_tools": [], "text": ""}]
        if kind == "turn.failed":
            error = event.get("error")
            message = ""
            if isinstance(error, dict):
                message = str(error.get("message") or "")
            return [self.error(message)]
        if kind == "error":
            # Not fatal by itself: Codex also reports the retries it recovers from this way
            # ("Reconnecting..."). Kept to explain a turn that ends without a result.
            self.last_error = str(event.get("message") or "")
            return []
        return []

    def error(self, message: str) -> dict:
        return {"type": "error", "detail": "Codex: " + clip(scrub(message), 300)}

    def tool_use(self, item_id: str, name: str, summary: str, tool_input) -> list[dict]:
        if item_id in self.shown:
            return []
        self.shown.add(item_id)
        return [{"type": "tool_use", "id": item_id, "name": name, "summary": clip(scrub(" ".join(summary.split())), SUMMARY_LIMIT) or name,
                 "input": input_preview(tool_input)}]

    def tool_result(self, item_id: str, content: str, is_error: bool) -> dict:
        return {"type": "tool_result", "tool_use_id": item_id, "content": clip(scrub(content), TOOL_RESULT_LIMIT), "is_error": is_error}

    def on_item(self, item: dict, completed: bool) -> list[dict]:
        item_id = str(item.get("id") or "")
        kind = item.get("type")
        if kind == "agent_message":
            text = item.get("text")
            if not completed or not isinstance(text, str) or not text:
                return []
            # Codex sends each message whole; separate them like paragraphs.
            if self.wrote_text:
                text = "\n\n" + text
            self.wrote_text = True
            return [{"type": "token", "content": scrub(clip(text, TEXT_LIMIT))}]
        if kind == "command_execution":
            command = str(item.get("command") or "")
            events = self.tool_use(item_id, "Bash", command, {"command": command})
            if completed:
                exit_code = item.get("exit_code")
                failed = item.get("status") != "completed" or (isinstance(exit_code, int) and exit_code != 0)
                events.append(self.tool_result(item_id, str(item.get("aggregated_output") or ""), failed))
            return events
        if kind == "file_change":
            if not completed:
                return []
            summary = changed_files_summary(item.get("changes"), self.folder)
            events = self.tool_use(item_id, "Edit", summary, {"changes": item.get("changes")})
            failed = item.get("status") == "failed"
            outcome = "Changed: " + summary
            if failed:
                outcome = "Couldn't change: " + summary
            events.append(self.tool_result(item_id, outcome, failed))
            return events
        if kind == "mcp_tool_call":
            name = f"{item.get('server') or 'mcp'}__{item.get('tool') or 'tool'}"
            events = self.tool_use(item_id, name, name, item.get("arguments"))
            if completed:
                events.append(self.tool_result(item_id, mcp_result_text(item), item.get("status") == "failed"))
            return events
        if kind == "web_search":
            query = str(item.get("query") or "")
            events = self.tool_use(item_id, "WebSearch", query, {"query": query})
            if completed:
                events.append(self.tool_result(item_id, "Searched the web.", False))
            return events
        # Reasoning, to-do lists and non-fatal error items aren't part of the answer.
        return []


class CodexTurn:
    """The same surface the helper uses for a Claude turn (runner.Turn): `events()`, `answer`,
    `interrupt`, `release`. Codex asks nothing, so `answer` always says there was no such prompt."""

    def __init__(self, folder: Path):
        self.folder = folder
        self.parser = Parser(folder)
        self.process: asyncio.subprocess.Process | None = None
        self.queue: asyncio.Queue = asyncio.Queue()
        self.reader: asyncio.Task | None = None
        self.stderr_task: asyncio.Task | None = None
        self.watchdog: asyncio.Task | None = None
        self.failed = False
        self.stopped = False

    @property
    def thread_id(self) -> str | None:
        return self.parser.thread_id

    async def start(self, prompt: str, thread_id: str | None, mode: str, model: str | None = None) -> None:
        if not self.folder.is_dir():
            raise CodexError("This project's folder doesn't exist on this computer.")
        env = environment()
        binary = find_binary(env)
        if binary is None:
            raise CodexError("Codex isn't installed on this computer. Install it (npm install -g @openai/codex) and run `codex login`.")
        argv = build_argv(binary, thread_id, mode, model)
        try:
            self.process = await asyncio.create_subprocess_exec(
                *argv, cwd=self.folder, env=env, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE, start_new_session=True, limit=LINE_LIMIT,
            )
        except OSError as error:
            raise CodexError("Codex could not be started on this computer.") from error
        self.stderr_task = asyncio.create_task(self.process.stderr.read())
        try:
            self.process.stdin.write(prompt.encode("utf-8"))
            await self.process.stdin.drain()
            self.process.stdin.close()
        except (BrokenPipeError, ConnectionResetError):
            # Codex already exited; its missing result tells the story.
            pass
        self.reader = asyncio.create_task(self.read_output())
        self.watchdog = asyncio.create_task(self.enforce_timeout())

    async def read_output(self) -> None:
        seen = 0
        try:
            while True:
                try:
                    raw = await self.process.stdout.readline()
                except ValueError:
                    await self.fail("Codex sent an oversized message and was stopped.")
                    return
                if not raw:
                    return
                seen += len(raw)
                if seen > MAX_OUTPUT_BYTES:
                    await self.fail("Codex produced too much output and was stopped.")
                    return
                for event in self.parser.feed(raw.decode("utf-8", "replace")):
                    if event["type"] == "error":
                        self.failed = True
                    await self.queue.put(event)
        finally:
            await self.queue.put(None)

    async def fail(self, detail: str) -> None:
        self.failed = True
        self.kill()
        await self.queue.put({"type": "error", "detail": detail})

    async def enforce_timeout(self) -> None:
        await asyncio.sleep(TIMEOUT_SECONDS)
        await self.fail("Codex took too long and was stopped.")

    def kill(self) -> None:
        if self.process is not None and self.process.returncode is None:
            try:
                os.killpg(self.process.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass

    def answer(self, request_id: str, allow: bool) -> bool:
        return False

    def interrupt(self) -> None:
        """Codex reads nothing more once started, so stopping it is the only way to interrupt."""
        self.release()

    def release(self) -> None:
        """Stop Codex. Safe to call twice."""
        self.stopped = True
        if self.watchdog is not None:
            self.watchdog.cancel()
        self.kill()

    async def events(self):
        try:
            while True:
                event = await self.queue.get()
                if event is None:
                    break
                yield event
            exit_code = None
            if self.process is not None:
                try:
                    exit_code = await asyncio.wait_for(self.process.wait(), GRACE_SECONDS)
                except TimeoutError:
                    pass
            if not self.parser.saw_result and not self.failed and not self.stopped:
                logger.warning("codex ended without a result (exit %s): %s", exit_code, await self.stderr_text())
                if self.parser.last_error:
                    yield self.parser.error(self.parser.last_error)
                else:
                    yield {"type": "error", "detail": "Codex stopped before answering. Check that you are logged in (codex login status) and try again."}
        finally:
            self.release()

    async def stderr_text(self) -> str:
        """Codex's error output, shortened and scrubbed, for this computer's log only."""
        if self.stderr_task is None:
            return ""
        try:
            raw = await asyncio.wait_for(asyncio.shield(self.stderr_task), GRACE_SECONDS)
        except (TimeoutError, asyncio.CancelledError):
            return ""
        return scrub(raw.decode("utf-8", "replace"))[-300:]


async def begin(folder: Path, prompt: str, thread_id: str | None, mode: str, model: str | None = None) -> CodexTurn:
    turn = CodexTurn(folder)
    await turn.start(prompt, thread_id, mode, model)
    return turn
