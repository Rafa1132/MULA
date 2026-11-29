"""The slash commands the chat's `/` menu offers.

Claude Code's own list comes from its `initialize` answer, which needs no model call: Mula starts a
throwaway process in the chat's folder (so the user's and the folder's custom commands and skills
are included), asks, and stops it. The answer is cached briefly per folder. If the CLI can't be
asked, a short built-in list is shown instead, marked as such."""

import asyncio
from pathlib import Path
import shutil
import signal
import time
from uuid import uuid4

from ..cli_adapters.safety import build_environment
from . import protocol, runner

CACHE_SECONDS = 300
PROBE_SECONDS = 25

# Commands that are terminal-only: Claude Code answers them with "isn't available in this
# environment" (seen with /help and in the init message's terminal_slash_commands) or they need
# an interactive screen. Shown, but marked unavailable.
TERMINAL_ONLY = frozenset({"help", "login", "logout", "theme", "terminal-setup", "doctor", "color", "focus", "reload-plugins"})

FALLBACK = [
    {"name": "compact", "description": "Summarize the conversation to free up context", "argument_hint": "[instructions]", "builtin": True},
    {"name": "clear", "description": "Start a new conversation in this chat", "argument_hint": "", "builtin": True},
    {"name": "context", "description": "Show how much context is used", "argument_hint": "", "builtin": True},
    {"name": "cost", "description": "Show usage", "argument_hint": "", "builtin": True},
    {"name": "model", "description": "Switch the model", "argument_hint": "[model]", "builtin": True},
]

_cache: dict[str, tuple[float, dict]] = {}


def mark(commands: list[dict]) -> list[dict]:
    """Adds `available`: False for terminal-only commands. Names are shown without the slash."""
    return [{**command, "available": command["name"] not in TERMINAL_ONLY} for command in commands]


def fallback() -> dict:
    return {"commands": mark(FALLBACK), "models": [], "permission_mode": "", "source": "built-in"}


async def probe(folder: Path) -> dict | None:
    """Ask a throwaway Claude Code process for its commands. None if it can't be asked."""
    config = runner.backend()
    environment = build_environment(config)
    binary = shutil.which(config.binary, path=environment.get("PATH"))
    if binary is None or not folder.is_dir():
        return None
    # --no-session-persistence: this process never takes a turn, so it must leave no session behind.
    argv = [binary, *config.read_only_args, "--permission-mode", runner.DEFAULT_MODE, "--no-session-persistence"]
    try:
        process = await asyncio.create_subprocess_exec(
            *argv, cwd=folder, env=environment, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL, start_new_session=True, limit=runner.LINE_LIMIT)
    except OSError:
        return None
    request_id = uuid4().hex
    answer = None
    try:
        process.stdin.write(protocol.initialize_line(request_id).encode("utf-8"))
        parser = protocol.Parser()
        deadline = time.monotonic() + PROBE_SECONDS
        while time.monotonic() < deadline and answer is None:
            raw = await asyncio.wait_for(process.stdout.readline(), max(0.1, deadline - time.monotonic()))
            if not raw:
                break
            for event in parser.feed(raw.decode("utf-8", "replace")):
                if event["type"] == "control_response" and event["request_id"] == request_id and event["ok"]:
                    answer = event["payload"]
    except (TimeoutError, ValueError, OSError):
        answer = None
    finally:
        runner.kill_group(process.pid, signal.SIGKILL)
        try:
            await asyncio.wait_for(process.wait(), runner.GRACE_SECONDS)
        except TimeoutError:
            pass
    if answer is None:
        return None
    return protocol.initialize_info(answer)


async def load(folder: Path) -> dict:
    """Commands, models and permission mode for a chat in `folder`: cached, else probed, else built-in."""
    key = str(folder)
    cached = _cache.get(key)
    if cached is not None and time.monotonic() - cached[0] < CACHE_SECONDS:
        return cached[1]
    info = await probe(folder)
    if info is None or not info["commands"]:
        return fallback()
    loaded = {**info, "commands": mark(info["commands"]), "source": "claude"}
    _cache[key] = (time.monotonic(), loaded)
    return loaded


def forget() -> None:
    _cache.clear()
