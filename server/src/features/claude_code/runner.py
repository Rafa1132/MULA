"""One Claude Code turn: start `claude`, send the message, stream normalized events, and carry the
owner's answers to permission prompts back in.

A chat's turns are separate processes that resume one session (`--session-id` the first time,
`--resume` after), so nothing idles between turns and a restart loses nothing. The process lives for
the whole turn, which is what lets it pause on a permission prompt until the owner answers.

Safety (same rules as features/cli_adapters):
- argv only, never a shell; the message goes to standard input (a message such as "/cost" or
  "--help" is data, not an argument);
- a fresh environment from the backend's allowlist: no OpenRouter, Anthropic API or Mula keys, so
  the CLI uses the owner's own login;
- its own process group, killed whole on cancel, timeout, output overrun or a closed page;
- the permission mode can only be manual, acceptEdits, auto or plan: there is no way to ask for
  bypassPermissions or dontAsk, and a prompt nobody answers is denied after PERMISSION_SECONDS.
  In auto, Claude Code's own safety check approves routine actions; what it won't approve is
  refused or comes here as a prompt. Mula itself never approves anything."""

import asyncio
import logging
import os
from pathlib import Path
import shutil
import signal
from uuid import uuid4

from ..cli_adapters import registry
from ..cli_adapters.backends import Backend
from ..cli_adapters.safety import build_environment, is_disabled, scrub
from . import protocol

logger = logging.getLogger(__name__)

BACKEND = "claude-session"
PERMISSION_MODES = ("manual", "acceptEdits", "auto", "plan")
DEFAULT_MODE = "manual"
PERMISSION_SECONDS = 600
GRACE_SECONDS = 2.0
# A turn nobody starts reading (the browser left right after the headers) is released after this.
ORPHAN_SECONDS = 30.0
# After a normal result the CLI is given this long to exit by itself (it flushes its session first).
REAP_SECONDS = 5.0
# One stdout line can be large (the init message, a compaction summary, a big tool result).
LINE_LIMIT = 8 * 1024 * 1024
MAX_MESSAGE_CHARS = 20_000


class TurnError(Exception):
    """A refusal or failure the owner can read. `status` is the HTTP status a route should use."""

    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


def kill_group(group: int, sig: int) -> None:
    try:
        os.killpg(group, sig)
    except (ProcessLookupError, PermissionError):
        # Nothing left in the group: that is the goal state.
        pass


def backend() -> Backend:
    return registry.ADAPTERS[BACKEND].backend


def build_argv(binary: str, base_args: tuple[str, ...], session_id: str, resume: bool, mode: str,
               system_note: str | None = None) -> list[str]:
    """The command line for one turn. Pure, so the rules above can be tested directly.

    `system_note` is Mula's own sentence for a workspace's chat (features/icm/workspaces.py
    `system_note` / `build_note`), built only from validated names; user text never reaches argv."""
    if mode not in PERMISSION_MODES:
        raise TurnError("Choose a permission mode: manual, acceptEdits, auto or plan.", 422)
    argv = [binary, *base_args, "--permission-mode", mode]
    if resume:
        argv += ["--resume", session_id]
    else:
        argv += ["--session-id", session_id]
    if system_note is not None:
        argv += ["--append-system-prompt", system_note]
    return argv


class Turn:
    def __init__(self, workspace: Path, folder: Path):
        self.workspace = workspace
        self.folder = folder
        # Who alone may answer this turn's prompts. None on the server: the owner or an editor may.
        # A Mula Connect turn (connect/jobs.RemoteTurn) sets its sender, whose computer runs it.
        self.account_id: str | None = None
        self.process: asyncio.subprocess.Process | None = None
        self.queue: asyncio.Queue = asyncio.Queue()
        self.pending: dict[str, dict] = {}
        self.timers: dict[str, asyncio.TimerHandle] = {}
        self.parser = protocol.Parser()
        self.reader: asyncio.Task | None = None
        self.watchdog: asyncio.Task | None = None
        self.stderr_task: asyncio.Task | None = None
        self.saw_result = False
        self.failed = False
        self.cancelled = False
        self.consumed = False
        self.released = False
        self.reap_task: asyncio.Task | None = None
        self.orphan_timer: asyncio.TimerHandle | None = None

    # --- starting ----------------------------------------------------------------------------

    async def start(self, message: str, session_id: str, resume: bool, mode: str = DEFAULT_MODE,
                    system_note: str | None = None) -> None:
        config = backend()
        if is_disabled(self.workspace):
            raise TurnError("CLI adapters are switched off for this workspace.", 423)
        if not isinstance(message, str) or not message.strip() or "\x00" in message or len(message) > MAX_MESSAGE_CHARS:
            raise TurnError(f"Use a message of 1-{MAX_MESSAGE_CHARS} characters.", 422)
        if not self.folder.is_dir():
            raise TurnError("This chat's working folder doesn't exist.", 409)
        environment = build_environment(config)
        binary = shutil.which(config.binary, path=environment.get("PATH"))
        if binary is None:
            raise TurnError(f"{config.label} is not installed. {config.install_hint}", 409)
        argv = build_argv(binary, config.read_only_args, session_id, resume, mode, system_note)
        try:
            self.process = await asyncio.create_subprocess_exec(
                *argv, cwd=self.folder, env=environment, stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                start_new_session=True, limit=LINE_LIMIT,
            )
        except OSError as error:
            logger.warning("claude could not start: %s", type(error).__name__)
            raise TurnError("Claude Code could not be started on this computer.", 503) from error
        self.stderr_task = asyncio.create_task(self.process.stderr.read())
        self.send(protocol.user_line(message))
        self.reader = asyncio.create_task(self.read_output(config.max_output_bytes))
        self.watchdog = asyncio.create_task(self.enforce_timeout(config.timeout_seconds))
        self.orphan_timer = asyncio.get_running_loop().call_later(ORPHAN_SECONDS, self.release_if_unread)

    def send(self, line: str) -> None:
        try:
            self.process.stdin.write(line.encode("utf-8"))
        except (BrokenPipeError, ConnectionResetError, RuntimeError):
            # The CLI already exited; its result (or its absence) tells the story.
            pass

    # --- reading -----------------------------------------------------------------------------

    async def read_output(self, max_bytes: int) -> None:
        seen = 0
        try:
            while True:
                try:
                    raw = await self.process.stdout.readline()
                except ValueError:
                    # A single line over LINE_LIMIT: treat as a runaway and stop the turn.
                    await self.fail("Claude Code sent an oversized message and was stopped.")
                    self.kill()
                    await self.drain()
                    return
                if not raw:
                    break
                seen += len(raw)
                if seen > max_bytes:
                    await self.fail("Claude Code produced too much output and was stopped.")
                    self.kill()
                    await self.drain()
                    break
                for event in self.parser.feed(raw.decode("utf-8", "replace")):
                    await self.handle(event)
                    if event["type"] == "result":
                        # The turn is over; closing stdin lets the CLI exit on its own.
                        self.saw_result = True
                        self.close_stdin()
        finally:
            await self.queue.put(None)

    async def drain(self) -> None:
        """Read and discard what is left until end-of-file. asyncio closes a pipe's transport only
        after it has seen end-of-file, so a reader that just stops would leak the pipe."""
        try:
            while await self.process.stdout.read(65536):
                pass
        except (ValueError, ConnectionError):
            pass

    async def fail(self, detail: str) -> None:
        self.failed = True
        await self.queue.put({"type": "error", "detail": detail})

    async def handle(self, event: dict) -> None:
        kind = event["type"]
        if kind == "unsupported_request":
            self.send(protocol.unsupported_request_line(event["request_id"]))
            return
        if kind == "permission_request":
            self.pending[event["request_id"]] = {"input": event.pop("raw_input"), "tool": event["tool"]}
            loop = asyncio.get_running_loop()
            self.timers[event["request_id"]] = loop.call_later(PERMISSION_SECONDS, self.expire, event["request_id"])
        await self.queue.put(event)

    def expire(self, request_id: str) -> None:
        """No answer in time: deny, so the CLI doesn't wait forever on a closed page."""
        if self.answer(request_id, allow=False, message="No answer was given in time."):
            self.queue.put_nowait({"type": "permission_answered", "request_id": request_id, "allow": False, "expired": True})

    # --- answering and stopping --------------------------------------------------------------

    def answer(self, request_id: str, allow: bool, message: str = "The owner declined this action.") -> bool:
        """Sends the owner's answer. False if the prompt is unknown or already answered."""
        waiting = self.pending.pop(request_id, None)
        if waiting is None:
            return False
        timer = self.timers.pop(request_id, None)
        if timer is not None:
            timer.cancel()
        self.send(protocol.permission_response_line(request_id, allow, waiting["input"], message))
        return True

    def decide(self, request_id: str, allow: bool) -> bool:
        """The route's entry point: answer, then tell the event stream (so the card updates and the
        decision is saved with the message)."""
        if not self.answer(request_id, allow):
            return False
        self.queue.put_nowait({"type": "permission_answered", "request_id": request_id, "allow": allow, "expired": False})
        return True

    def interrupt(self) -> None:
        self.send(protocol.interrupt_line(uuid4().hex))

    def close_stdin(self) -> None:
        try:
            self.process.stdin.close()
        except (BrokenPipeError, ConnectionResetError, RuntimeError):
            pass

    def kill(self) -> None:
        if self.process is not None:
            kill_group(self.process.pid, signal.SIGKILL)

    async def enforce_timeout(self, seconds: float) -> None:
        await asyncio.sleep(seconds)
        await self.fail("Claude Code took too long and was stopped.")
        await self.cancel()

    def release_if_unread(self) -> None:
        if not self.consumed:
            logger.warning("a Claude Code turn was never read; releasing it")
            self.release()

    def release(self) -> None:
        """Free the chat and stop the CLI. Safe to call twice, and from a `finally` block.

        This is synchronous on purpose. When a page closes, Starlette cancels the response with a
        scope that cancels every `await` that follows, so anything awaited in a `finally` may never
        run; the chat would stay registered as "still answering" for good. So everything that must
        happen now (leave the registry, deny waiting prompts, cancel timers) is done here without
        awaiting, and the slow part (stopping the process) is handed to a detached task."""
        if self.released:
            return
        self.released = True
        LIVE.pop(self, None)
        for handle in (self.orphan_timer, *self.timers.values()):
            if handle is not None:
                handle.cancel()
        self.timers.clear()
        if self.watchdog is not None:
            self.watchdog.cancel()
        for request_id in list(self.pending):
            self.answer(request_id, allow=False, message="The turn was stopped.")
        self.reap_task = asyncio.ensure_future(self.reap())
        REAPING.add(self.reap_task)
        self.reap_task.add_done_callback(REAPING.discard)

    async def reap(self) -> None:
        """Stop the process and everything it started, then let asyncio close the pipes."""
        process = self.process
        if process is not None:
            if self.saw_result and not self.failed and not self.cancelled:
                # A normal finish: stdin is closed, so let the CLI exit (and save its session) itself.
                try:
                    await asyncio.wait_for(process.wait(), REAP_SECONDS)
                except TimeoutError:
                    pass
            if process.returncode is None:
                kill_group(process.pid, signal.SIGTERM)
                try:
                    await asyncio.wait_for(process.wait(), GRACE_SECONDS)
                except TimeoutError:
                    pass
            # Always follow up: a child (a hook, a tool) may outlive the leader.
            kill_group(process.pid, signal.SIGKILL)
        # After the kill both pipes reach end-of-file. Let the readers see it so asyncio closes the
        # pipe transports itself (cancelling them first leaves the transports open); cancel only
        # what is still stuck.
        tasks = [task for task in (self.reader, self.stderr_task) if task is not None]
        if tasks:
            _, stuck = await asyncio.wait(tasks, timeout=GRACE_SECONDS)
            for task in stuck:
                task.cancel()
        if process is not None:
            try:
                await asyncio.wait_for(process.wait(), GRACE_SECONDS)
            except TimeoutError:
                pass

    async def cancel(self) -> None:
        """Stop the turn (the kill switch, the timeout, a test) and wait until the process is gone."""
        self.cancelled = True
        self.release()
        if self.reap_task is not None:
            await asyncio.shield(self.reap_task)

    # --- the event stream --------------------------------------------------------------------

    async def events(self):
        """Normalized events until the turn ends. Always releases the chat, even if the reader goes
        away (a closed page cancels this generator)."""
        self.consumed = True
        try:
            while True:
                event = await self.queue.get()
                if event is None:
                    break
                yield event
            if not self.saw_result and not self.failed and not self.cancelled:
                # The CLI ended without answering: not logged in, session missing, or a crash.
                logger.warning("claude ended without a result (exit %s): %s", await self.exit_code(), await self.stderr_text())
                yield {"type": "error", "detail": "Claude Code stopped before answering. Check that you are logged in (claude auth status) and try again."}
            if self.process is not None:
                # Let a finished CLI exit before the chat is free again, so a quick next message
                # can't resume a session that is still being written.
                await self.exit_code()
        finally:
            self.release()

    async def exit_code(self) -> int | None:
        try:
            return await asyncio.wait_for(self.process.wait(), GRACE_SECONDS)
        except TimeoutError:
            return None

    async def stderr_text(self) -> str:
        """The CLI's error output, shortened and scrubbed, for the server log only (never shown)."""
        if self.stderr_task is None:
            return ""
        try:
            raw = await asyncio.wait_for(asyncio.shield(self.stderr_task), GRACE_SECONDS)
        except (TimeoutError, asyncio.CancelledError):
            return ""
        return scrub(raw.decode("utf-8", "replace"))[:300]


# Live turns, so a route can answer a prompt, interrupt, or the kill switch can stop them.
LIVE: dict[Turn, str] = {}
# Detached cleanup tasks, kept so they are not garbage collected before they finish.
REAPING: set[asyncio.Task] = set()


def live_turn(chat_id: str) -> Turn | None:
    for turn, owner in LIVE.items():
        if owner == chat_id:
            return turn
    return None


async def begin(chat_id: str, workspace: Path, folder: Path, message: str, session_id: str, resume: bool,
                mode: str = DEFAULT_MODE, system_note: str | None = None) -> Turn:
    """Starts a turn for the chat. One live turn per chat."""
    if live_turn(chat_id) is not None:
        raise TurnError("This chat is still answering. Wait for it, or stop it first.", 409)
    turn = Turn(workspace, folder)
    LIVE[turn] = chat_id
    try:
        await turn.start(message, session_id, resume, mode, system_note)
    except TurnError:
        LIVE.pop(turn, None)
        raise
    return turn


async def cancel_workspace(workspace: Path) -> int:
    """The kill switch: stop every live turn in the workspace."""
    stopping = [turn for turn in LIVE if turn.workspace == workspace]
    await asyncio.gather(*(turn.cancel() for turn in stopping))
    return len(stopping)


# The kill switch (cli_adapters.registry.switch_off) also stops live Claude Code turns.
if cancel_workspace not in registry.CANCELLERS:
    registry.CANCELLERS.append(cancel_workspace)
