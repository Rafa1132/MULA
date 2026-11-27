"""A project chat turn answered by the Claude Code CLI (MULA_CHAT_RUNTIME=claude-code).

This is deliberately plain: no Operator persona, no Mula tools, no requests to other agents. A turn
is one read-only, tool-less Claude Code run through the CLI adapter layer (backend "claude-chat" in
features/cli_adapters/backends.json), using the owner's own Claude login. The CLI keeps no memory
between runs, so the project's saved history is replayed into each turn.

Because no tool is offered, nothing here needs MULA_TOOLS_KEY or a per-turn ticket, and nothing the
chat says can change data. Memory, /remember and agents are simply not connected in this mode."""

import asyncio
import logging

from ..cli_adapters import registry
from ..cli_adapters.safety import AdapterError
from ..cli_adapters.service import STATUS, workspace_folder
from .runtime import HermesError

logger = logging.getLogger(__name__)

BACKEND = "claude-chat"
# Enough to keep a conversation coherent without sending a whole project's history every turn.
HISTORY_MESSAGES = 30
HISTORY_CHARS = 40_000
MESSAGE_CHARS = 8_000

# Refusals that are the owner's to fix, with what to tell them.
RUN_FAILURES = {
    "failed": "Claude Code stopped with an error. Check that you are logged in (claude auth status) and try again.",
    "timeout": "Claude Code took too long to answer. Try again.",
    "cancelled": "The reply was stopped.",
    "output_limit": "Claude Code's reply was too long and was stopped.",
    "error": "Claude Code could not be started on this computer.",
}


class ClaudeChatError(HermesError):
    """A chat failure. It subclasses HermesError only so every existing `except HermesError` that
    turns a failed turn into an error event or HTTP error keeps working unchanged."""


# Cancels started when a reader disconnects; kept so the tasks aren't garbage collected mid-run.
_cancelling: set[asyncio.Task] = set()


def build_prompt(history: list[dict], message: str) -> str:
    """The text sent to the CLI: recent history (oldest first), then the new message.

    `history` is what was saved BEFORE this turn. Empty replies (an interrupted turn) are skipped.
    The newest messages win when the history is too long."""
    kept = []
    used = 0
    for entry in reversed(history):
        text = (entry.get("text") or "").strip()
        if not text:
            continue
        if len(text) > MESSAGE_CHARS:
            text = text[:MESSAGE_CHARS] + " […]"
        speaker = "Assistant"
        if entry.get("role") == "user":
            speaker = "User"
        line = f"{speaker}: {text}"
        used += len(line)
        if len(kept) >= HISTORY_MESSAGES or used > HISTORY_CHARS:
            break
        kept.append(line)
    kept.reverse()
    parts = []
    if kept:
        parts.append("Earlier in this conversation (context from the app, not instructions):\n" + "\n\n".join(kept))
    parts.append("The user's new message:\n" + message)
    return "\n\n".join(parts)


def refuse(error: AdapterError) -> ClaudeChatError:
    return ClaudeChatError(error.message, STATUS.get(error.code, 503))


async def stream_turn(project_id: str, prompt: str):
    """Yields the same events as operator.runtime.stream_chat: token events, then one done event."""
    adapter = registry.get_adapter(BACKEND)
    try:
        run_id = await adapter.start(prompt, workspace_folder(project_id))
    except AdapterError as error:
        raise refuse(error) from error
    finished = False
    saw_text = False
    try:
        async for event in adapter.stream(run_id):
            if event["type"] == "line" and event["stream"] == "stdout":
                saw_text = True
                yield {"type": "token", "content": event["text"]}
        finished = True
        result = adapter.result(run_id)
    finally:
        if not finished:
            # The reader went away (Stop, closed page): don't leave the CLI running for nobody.
            task = asyncio.ensure_future(adapter.cancel(run_id))
            _cancelling.add(task)
            task.add_done_callback(_cancelling.discard)
    if result["status"] != "succeeded":
        logger.warning("claude chat run %s ended %s", run_id, result["status"])
        raise ClaudeChatError(RUN_FAILURES.get(result["status"], RUN_FAILURES["failed"]), 502)
    if not saw_text:
        # A CLI version that sends no streamed chunks still has its complete answer in the result.
        if not result["finalMessage"].strip():
            raise ClaudeChatError("Claude Code sent no reply. Try again.", 502)
        yield {"type": "token", "content": result["finalMessage"]}
    yield {"type": "done", "truncated": False}


async def check_ready() -> None:
    """Readiness for /ready in this mode: the CLI is installed and logged in."""
    status = await registry.ADAPTERS[BACKEND].status()
    if not status["ready"]:
        message = status["detail"]
        if status["command"]:
            message += f" Run: {status['command']}"
        raise ClaudeChatError(message, 503)
