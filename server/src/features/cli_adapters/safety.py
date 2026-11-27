"""Guards shared by every adapter: the child's environment, secret scrubbing, where a run may live,
the write approval, and the per-workspace kill switch."""

from dataclasses import dataclass
from datetime import datetime, timezone
import os
from pathlib import Path
import re

from ...common.paths import PROJECT_ROOT
from .backends import Backend

# Variable names that never reach a CLI, even if someone adds them to an env_allow list. The
# OpenRouter key, the Anthropic API key (it would silently switch Claude Code from the owner's
# login to metered API billing) and Mula's own keys are the ones that matter here.
SECRET_NAME = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|OPENROUTER|ANTHROPIC|OPENAI|HERMES|MULA_)", re.IGNORECASE)
# CLAUDE_CONFIG_DIR / CODEX_HOME are directory paths, not secrets; the name rule above would not match them.

# Things that look like secrets inside output we are about to write to disk.
SECRET_TEXT = re.compile(
    r"(sk-[A-Za-z0-9_\-]{16,}|Bearer\s+[A-Za-z0-9._\-]{16,}|"
    r"(?i:(?:api[_-]?key|token|secret|password)\s*[=:]\s*)[^\s'\"]{6,})"
)

KILL_SWITCH_FILE = "cli_adapters_disabled"
RUN_ID = re.compile(r"[0-9a-f]{32}")


class AdapterError(Exception):
    """A refusal the caller can show the owner. `code` is stable for tests and the UI."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class WriteApproval:
    """The owner's yes for ONE run to write. It is recorded in the run log, never reused."""

    approved_by: str
    approved_at: str


def approve_write(approved_by: str) -> WriteApproval:
    return WriteApproval(approved_by=approved_by, approved_at=datetime.now(timezone.utc).isoformat())


def build_environment(backend: Backend, source: dict[str, str] | None = None) -> dict[str, str]:
    """A fresh environment holding only what this CLI needs. Starting from nothing (not from a copy
    of ours) is the point: a variable added to the server later cannot leak into a CLI."""
    if source is None:
        source = dict(os.environ)
    environment = {}
    for name in backend.env_allow:
        if name in source and not SECRET_NAME.search(name):
            environment[name] = source[name]
    return environment


def scrub(text: str) -> str:
    return SECRET_TEXT.sub("[redacted]", text)


def summarize_task(task: str, limit: int = 120) -> str:
    """One short line for the log. The full task text is not stored in run.json."""
    single_line = " ".join(task.split())
    return scrub(single_line)[:limit]


def check_workspace(workdir: Path) -> Path:
    """The folder that holds `runs/`. Never the repository root, the home directory or `/`."""
    resolved = Path(workdir).expanduser().resolve()
    for forbidden in (PROJECT_ROOT.resolve(), Path.home().resolve(), Path(resolved.anchor)):
        if resolved == forbidden:
            raise AdapterError("bad_workdir", "A run must live in the workspace's runs folder, not here.")
    if not resolved.is_dir():
        raise AdapterError("bad_workdir", "The workspace folder doesn't exist.")
    return resolved


def run_folder(workspace: Path, run_id: str) -> Path:
    """runs/<run_id>/ inside the workspace; the id is checked so it can't climb out."""
    if not RUN_ID.fullmatch(run_id):
        raise AdapterError("bad_run_id", "That run id is not valid.")
    folder = (workspace / "runs" / run_id).resolve()
    if workspace not in folder.parents:
        raise AdapterError("bad_workdir", "A run folder must stay inside the workspace.")
    return folder


def check_write_dirs(directories: list[str], workspace: Path) -> list[str]:
    """Extra folders an approved write run may touch. Each must exist and must not be broad enough
    to be dangerous (home, `/`, the repository root)."""
    checked = []
    for entry in directories:
        resolved = Path(entry).expanduser().resolve()
        if not resolved.is_dir():
            raise AdapterError("bad_write_dir", "A folder the run may write to doesn't exist.")
        for forbidden in (PROJECT_ROOT.resolve(), Path.home().resolve(), Path(resolved.anchor)):
            if resolved == forbidden:
                raise AdapterError("bad_write_dir", "That folder is too broad to give a CLI write access.")
        checked.append(str(resolved))
    return checked


def kill_switch_path(workspace: Path) -> Path:
    return workspace / KILL_SWITCH_FILE


def is_disabled(workspace: Path) -> bool:
    return kill_switch_path(workspace).exists()


def set_disabled(workspace: Path, disabled: bool) -> None:
    path = kill_switch_path(workspace)
    if disabled:
        path.write_text(datetime.now(timezone.utc).isoformat(), encoding="utf-8")
    else:
        path.unlink(missing_ok=True)
