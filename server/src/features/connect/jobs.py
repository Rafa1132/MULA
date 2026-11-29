"""Turns that run on the sender's own computer: the job queue and RemoteTurn.

In a project with Connect on, a Claude Code turn is not run on the Mula server. It becomes a job
for the sender's Mula Connect helper (scripts/mula_connect.py), which long-polls `next_job`. The
helper runs Claude Code locally with that person's own login, posts the turn's events back
(`push_events`), reads Allow / Deny answers and interrupts from `next_commands`, uploads the files
Claude changed, and calls `finish`.

On the server the job is a RemoteTurn. It looks like runner.Turn to everything else (events(),
decide(), interrupt(), release(), cancel(), workspace) and is registered in runner.LIVE, so the
chat routes, the live hub, "still answering" and the kill switch work unchanged.

Two lifetimes, on purpose:
- The chat is busy until the reply ends (the page stops reading at the result, or release()).
- The job lives until the helper calls `finish` (after it has uploaded the files) or goes silent.
  The project's lease (lease.py) follows the job, not the page, so files are never uploaded by a
  turn that no longer holds the project.

All of this is in memory: one Mula server process, as for runner.LIVE and chats/live.py. A server
restart forgets queued jobs; their chats show "Reply interrupted." like any stopped turn.
"""
import asyncio
import json
import logging
import time
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException

from ..claude_code import runner
from . import lease, linking

logger = logging.getLogger(__name__)

# How long one long-poll waits before answering "nothing yet"; the helper polls again at once.
POLL_SECONDS = 25.0
# A helper that polled this recently counts as online.
ONLINE_SECONDS = 40.0
# A queued job nobody picked up in this time fails, so the sender isn't left waiting.
PICKUP_SECONDS = 30.0
# A picked-up job whose helper has been silent this long (no events, no command polls) fails.
SILENT_SECONDS = 90.0
WATCH_SECONDS = 5.0
MAX_EVENTS_PER_POST = 500
MAX_EVENT_BYTES = 1_000_000

# What a helper may send, and the fields each event must have for blocks.Blocks and the page.
# Anything else is refused, so a broken or hostile helper can't break the stream for teammates.
EVENT_FIELDS: dict[str, dict[str, type | tuple]] = {
    "token": {"content": str},
    "tool_use": {"id": str, "name": str, "summary": str},
    "tool_result": {"tool_use_id": str, "content": str, "is_error": bool},
    "permission_request": {"request_id": str, "tool": str, "summary": str, "tool_use_id": str},
    "permission_answered": {"request_id": str, "allow": bool, "expired": bool},
    "init": {"session_id": str},
    "reset": {"conversation_id": str},
    "compact": {"trigger": str},
    "result": {"denied_tools": list},
    "error": {"detail": str},
    "commands": {"commands": list},
    "control_response": {"request_id": str},
    # A model other than Claude answers (the Local agent); the page shows its name.
    "answered_by": {"model": str, "note": str},
}
# The coding agents a helper may say it can run (agents.py), and why a send can't use a missing one.
HELPER_AGENTS = ("claude", "codex", "local")
MISSING_AGENT = {
    "claude": "Claude Code isn't installed on your computer. Install it and run `claude auth login`, then send again.",
    "codex": "Codex isn't installed on your computer. Install it (npm install -g @openai/codex) or the ChatGPT app, run `codex login`, then restart Mula Connect.",
    "local": "Ollama isn't running on your computer. Start it, pull a model (for example `ollama pull qwen3`), then send again.",
}
# Present in these events, but of any JSON type.
EVENT_ANY_FIELDS = {"tool_use": ("input",), "permission_request": ("input",), "compact": ("before", "after"),
                    "result": ("turns", "tokens")}


class JobError(Exception):
    def __init__(self, message: str, status: int):
        super().__init__(message)
        self.status = status


class Helper:
    """One person's connected computers, as one queue: whichever polls first takes the job."""

    def __init__(self):
        self.jobs: asyncio.Queue = asyncio.Queue()
        self.last_seen = 0.0
        self.polling = 0
        # What the person's computer said it can run on its last poll. A helper from before coding
        # agents says nothing, and could only ever run Claude Code.
        self.agents: tuple[str, ...] = ("claude",)
        # Which Claude and ChatGPT logins the computer is signed in to (linking.checked_report): a
        # fingerprint and a masked label each, or why it can't tell. Empty until the helper reports.
        self.identities: dict = {}

    def online(self) -> bool:
        return self.polling > 0 or time.monotonic() - self.last_seen < ONLINE_SECONDS


HELPERS: dict[str, Helper] = {}
JOBS: dict[str, "RemoteTurn"] = {}


def helper_for(account_id: str) -> Helper:
    helper = HELPERS.get(account_id)
    if helper is None:
        helper = Helper()
        HELPERS[account_id] = helper
    return helper


def is_online(account_id: str) -> bool:
    helper = HELPERS.get(account_id)
    return helper is not None and helper.online()


class RemoteTurn:
    def __init__(self, workspace: Path, project_id: str, account_id: str, chat_id: str, job: dict, holds_lease: bool):
        self.id = job["id"]
        # The cli workspace, so the kill switch (runner.cancel_workspace) stops this turn too.
        self.workspace = workspace
        self.project_id = project_id
        self.account_id = account_id
        self.chat_id = chat_id
        self.job = job
        self.holds_lease = holds_lease
        self.queue: asyncio.Queue = asyncio.Queue()
        self.commands: asyncio.Queue = asyncio.Queue()
        self.pending: dict[str, str] = {}
        self.created = time.monotonic()
        self.picked_up = False
        self.last_heard = self.created
        self.saw_result = False
        self.ended = False
        self.released = False
        self.finished = False
        self.watchdog: asyncio.Task | None = None
        # The loop the chat's stream runs on. Sync routes (Allow / Deny, the helper's posts) run in
        # worker threads, and an asyncio.Queue may only be touched from its own loop's thread.
        self.loop = asyncio.get_running_loop()

    def on_loop(self, callback, *args) -> None:
        """Runs `callback` on the turn's loop: now when already there, else as soon as it can."""
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is self.loop:
            callback(*args)
        else:
            self.loop.call_soon_threadsafe(callback, *args)

    def deliver(self, queue: asyncio.Queue, item) -> None:
        self.on_loop(queue.put_nowait, item)

    def stop_watchdog(self) -> None:
        if self.watchdog is not None and self.watchdog is not asyncio.current_task():
            self.watchdog.cancel()

    # --- what the chat routes use, as for runner.Turn ----------------------------------------

    async def events(self):
        try:
            while True:
                event = await self.queue.get()
                if event is None:
                    break
                yield event
        finally:
            self.release()

    def decide(self, request_id: str, allow: bool) -> bool:
        """Sends an answer to the helper. False if the prompt is unknown or was already answered."""
        if self.pending.pop(request_id, None) is None:
            return False
        self.deliver(self.commands, {"type": "answer", "request_id": request_id, "allow": allow})
        self.deliver(self.queue, {"type": "permission_answered", "request_id": request_id, "allow": allow, "expired": False})
        return True

    def interrupt(self) -> None:
        self.deliver(self.commands, {"type": "interrupt"})

    def release(self) -> None:
        """Frees the chat. The job itself carries on until the helper finishes uploading. Safe to repeat."""
        if self.released:
            return
        self.released = True
        runner.LIVE.pop(self, None)
        if not self.saw_result:
            # The page left or the turn was stopped before the reply ended: stop Claude on the helper.
            self.deliver(self.commands, {"type": "stop"})
        self.pending.clear()

    async def cancel(self) -> None:
        """The kill switch: stop now, end the stream and forget the job."""
        self.fail("The turn was stopped.")
        self.release()
        self.close()

    # --- the job's own lifetime --------------------------------------------------------------

    def end_stream(self) -> None:
        if not self.ended:
            self.ended = True
            self.deliver(self.queue, None)

    def fail(self, detail: str) -> None:
        if not self.ended:
            self.deliver(self.queue, {"type": "error", "detail": detail})
        self.end_stream()

    def close(self) -> None:
        """Forget the job and let go of the project. Called by finish, a silent helper or cancel."""
        if self.finished:
            return
        self.finished = True
        self.end_stream()
        JOBS.pop(self.id, None)
        self.on_loop(self.stop_watchdog)
        if self.holds_lease:
            lease.release(self.project_id, self.id)

    def heard(self) -> None:
        self.last_heard = time.monotonic()
        if self.holds_lease:
            lease.renew(self.project_id, self.account_id, self.id)

    def accept(self, events: list) -> None:
        """Events the helper posted, checked one by one before anything is passed on."""
        checked = [checked_event(event) for event in events]
        self.heard()
        for event in checked:
            if self.ended:
                return
            kind = event["type"]
            if kind == "permission_request":
                self.pending[event["request_id"]] = event["tool"]
            if kind == "permission_answered":
                # Answered on the helper itself (or it expired there).
                self.pending.pop(event["request_id"], None)
            if kind == "result":
                self.saw_result = True
            self.deliver(self.queue, event)

    async def watch(self) -> None:
        """Fails a job nobody picked up, or whose helper went silent."""
        while not self.finished:
            await asyncio.sleep(WATCH_SECONDS)
            now = time.monotonic()
            if not self.picked_up and now - self.created > PICKUP_SECONDS:
                self.fail("Mula Connect on your computer didn't pick up this turn. Check that it is running, then send again.")
                self.release()
                self.close()
                return
            if self.picked_up and now - self.last_heard > SILENT_SECONDS:
                self.fail("Lost touch with Mula Connect on your computer, so this turn stopped.")
                self.release()
                self.close()
                return


def checked_event(event) -> dict:
    if not isinstance(event, dict) or not isinstance(event.get("type"), str):
        raise JobError("Each event needs a type.", 422)
    fields = EVENT_FIELDS.get(event["type"])
    if fields is None:
        raise JobError(f"Mula doesn't accept {event['type'][:40]!r} events from Mula Connect.", 422)
    for name, kind in fields.items():
        if not isinstance(event.get(name), kind):
            raise JobError(f"A {event['type']} event needs {name}.", 422)
    for name in EVENT_ANY_FIELDS.get(event["type"], ()):
        if name not in event:
            raise JobError(f"A {event['type']} event needs {name}.", 422)
    if len(json.dumps(event, ensure_ascii=False)) > MAX_EVENT_BYTES:
        raise JobError("That event is too large.", 413)
    # The raw tool input stays on the helper; only its preview (`input`) is shown and saved.
    event.pop("raw_input", None)
    return event


def changes_files(agent: str, mode: str) -> bool:
    """Whether a turn may change the project's files. Claude may outside Plan (it asks before each
    change in Manual). Codex can't ask, so it may only in Accept edits and Auto; Plan and Manual run
    it read-only (codex.SANDBOX_FOR_MODE). The Local agent only chats, so it never needs the
    project's lease and uploads nothing."""
    if agent == "claude":
        return mode != "plan"
    if agent == "codex":
        return mode in ("acceptEdits", "auto")
    return False


def precheck(project: dict, chat_id: str | None, mode: str, agent: str = "claude") -> None:
    """What a send checks before anything is saved: the sender's helper is online and can run their
    coding agent, the chat isn't answering, and (for a turn that may change files) nobody holds the project."""
    if not is_online(project["account_id"]):
        raise JobError("Open Mula Connect on your computer to send. This project runs Claude on each person's own computer.", 409)
    helper = helper_for(project["account_id"])
    if agent not in helper.agents:
        raise JobError(MISSING_AGENT[agent], 409)
    if agent in linking.AGENTS:
        # Claude and ChatGPT answer only with the login linked to this Mula account.
        problem = linking.same_login_problem(project["account_id"], agent, helper.identities)
        if problem is not None:
            raise JobError(problem, 409)
    if chat_id is not None and runner.live_turn(chat_id) is not None:
        raise JobError("This chat is still answering. Wait for it, or stop it first.", 409)
    if changes_files(agent, mode):
        try:
            lease.require_free(project["id"])
        except HTTPException as error:
            raise JobError(error.detail, error.status_code) from error


def begin(chat_id: str, workspace: Path, project: dict, message: str, session_id: str, resume: bool,
          mode: str, system_note: str | None, agent: str = "claude", messages: list[dict] | None = None) -> RemoteTurn:
    """Queues a turn for the sender's helper. 409 if the chat is busy or the helper is offline, or
    (for a turn that may change files) while someone else holds the project.

    `agent` says what the helper runs: Claude Code, Codex, or the Local model. Local and a new Codex
    thread get the whole prompt in `messages` (chat_models.model_messages), since the chat's history
    lives here."""
    if runner.live_turn(chat_id) is not None:
        raise JobError("This chat is still answering. Wait for it, or stop it first.", 409)
    if not is_online(project["account_id"]):
        raise JobError("Open Mula Connect on your computer to send. This project runs Claude on each person's own computer.", 409)
    if not isinstance(message, str) or not message.strip() or "\x00" in message or len(message) > runner.MAX_MESSAGE_CHARS:
        raise JobError(f"Use a message of 1-{runner.MAX_MESSAGE_CHARS} characters.", 422)
    if mode not in runner.PERMISSION_MODES:
        raise JobError("Choose a permission mode: manual, acceptEdits, auto or plan.", 422)
    if agent not in HELPER_AGENTS:
        raise JobError("That coding agent doesn't run on your computer.", 422)
    # Plan only turns and Local answers change nothing, so they need no lease and upload no files.
    may_change = changes_files(agent, mode)
    job_id = uuid4().hex
    if may_change:
        try:
            lease.acquire(project["id"], project["account_id"], job_id)
        except HTTPException as error:
            raise JobError(error.detail, error.status_code) from error
    job = {"id": job_id, "project_id": project["id"], "project_name": project["display_name"], "chat_id": chat_id,
           "message": message, "session_id": session_id, "resume": resume, "mode": mode, "system_note": system_note,
           "push_files": may_change, "agent": agent}
    if messages is not None:
        job["messages"] = messages
    turn = RemoteTurn(workspace, project["id"], project["account_id"], chat_id, job, may_change)
    JOBS[turn.id] = turn
    runner.LIVE[turn] = chat_id
    turn.watchdog = asyncio.ensure_future(turn.watch())
    helper_for(project["account_id"]).jobs.put_nowait(turn)
    return turn


async def next_job(account_id: str, connected=None, agents: tuple[str, ...] | None = None) -> dict | None:
    """The helper's long-poll: the next job for this person, or None after POLL_SECONDS.

    `connected` (an async callable) says whether the polling helper is still there. A helper that
    quit mid-poll leaves its request waiting here; without this check that dead request would take
    the next job, which would then hold the project until it timed out."""
    helper = helper_for(account_id)
    if agents is not None:
        helper.agents = agents
    helper.polling += 1
    helper.last_seen = time.monotonic()
    try:
        deadline = time.monotonic() + POLL_SECONDS
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return None
            try:
                turn = await asyncio.wait_for(helper.jobs.get(), remaining)
            except TimeoutError:
                return None
            # A job stopped while it waited in the queue is skipped.
            if turn.finished or turn.released:
                turn.close()
                continue
            if connected is not None and not await connected():
                # Back in the queue for the next helper that polls; nobody got it.
                helper.jobs.put_nowait(turn)
                return None
            turn.picked_up = True
            turn.heard()
            return turn.job
    finally:
        helper.polling -= 1
        helper.last_seen = time.monotonic()


def own_job(account_id: str, job_id: str) -> RemoteTurn:
    """A job of this person's. Another person's job is a 404, the same as one that doesn't exist."""
    turn = JOBS.get(job_id)
    if turn is None or turn.account_id != account_id:
        raise JobError("That job isn't running.", 404)
    return turn


def push_events(account_id: str, job_id: str, events: list) -> None:
    if not isinstance(events, list) or len(events) > MAX_EVENTS_PER_POST:
        raise JobError(f"Send 0-{MAX_EVENTS_PER_POST} events at a time.", 422)
    own_job(account_id, job_id).accept(events)


async def next_commands(account_id: str, job_id: str) -> list[dict]:
    """The helper's other long-poll: answers, interrupts and stop, as they happen."""
    turn = own_job(account_id, job_id)
    turn.heard()
    commands = []
    try:
        commands.append(await asyncio.wait_for(turn.commands.get(), POLL_SECONDS))
    except TimeoutError:
        return []
    while not turn.commands.empty():
        commands.append(turn.commands.get_nowait())
    turn.heard()
    return commands


def finish(account_id: str, job_id: str) -> None:
    turn = own_job(account_id, job_id)
    if not turn.saw_result and not turn.ended:
        turn.fail("Claude Code on your computer stopped before answering.")
    turn.close()


def may_upload(account_id: str, project_id: str) -> bool:
    """Whether this person has a running job that may change this project's files and holds the
    project now. Renews first, so a lease that lapsed while nobody else wanted it is taken back."""
    for turn in list(JOBS.values()):
        if turn.account_id == account_id and turn.project_id == project_id and turn.holds_lease and not turn.finished:
            turn.heard()
            if lease.holds(project_id, turn.id):
                return True
    return False
