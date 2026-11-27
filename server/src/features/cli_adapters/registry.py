"""Where the rest of Mula gets an adapter. Callers ask for a backend by name and use only the
Adapter interface (start / stream / cancel / result)."""

import asyncio
from pathlib import Path

from .adapter import RUNS, Adapter, ClaudeCodeAdapter, CliAdapter, CodexAdapter, GenericAdapter
from .backends import CONFIG_PATH, load_backends
from .safety import AdapterError, check_workspace, set_disabled

# Which class handles which backend name. Anything else in backends.json is a generic command.
SPECIAL = {"claude-code": ClaudeCodeAdapter, "claude-session": ClaudeCodeAdapter, "codex": CodexAdapter}


def build_adapters(path: Path = CONFIG_PATH) -> dict[str, CliAdapter]:
    adapters = {}
    for name, backend in load_backends(path).items():
        adapters[name] = SPECIAL.get(name, GenericAdapter)(backend)
    return adapters


ADAPTERS: dict[str, CliAdapter] = build_adapters()
# Other features with live CLI processes add a function here (async, takes the workspace, returns how
# many it stopped), so the kill switch reaches them too.
CANCELLERS: list = []


def get_adapter(name: str) -> Adapter:
    adapter = ADAPTERS.get(name)
    if adapter is None:
        raise AdapterError("unknown_backend", "Choose one of the listed backends.")
    return adapter


def adapter_for_run(run_id: str) -> CliAdapter:
    run = RUNS.get(run_id)
    if run is None:
        raise AdapterError("unknown_run", "That run wasn't found.")
    return ADAPTERS[run.backend]


async def switch_off(workspace: Path) -> int:
    """The kill switch: block new runs for the workspace and cancel the ones in flight. Returns how
    many runs were cancelled."""
    resolved = check_workspace(workspace)
    set_disabled(resolved, True)
    live = [run for run in RUNS.values() if run.workspace == resolved and not run.done]
    await asyncio.gather(*(ADAPTERS[run.backend].cancel(run.run_id) for run in live))
    stopped = len(live)
    for canceller in CANCELLERS:
        stopped += await canceller(resolved)
    return stopped


def switch_on(workspace: Path) -> None:
    set_disabled(check_workspace(workspace), False)
