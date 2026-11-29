"""Storage and rules around a project's Claude Code chats: which folder they work in, which Claude
session a chat resumes, and who may approve what."""

from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException

from ...common.database import database
from ...common.paths import PROJECT_ROOT
from ..cli_adapters.safety import AdapterError, check_write_dirs
from ..cli_adapters.service import workspace_folder
from ..icm import install as icm_install
from . import commands

PRIVATE_FOLDER = "files"


def require_owner(project: dict) -> None:
    if project["role"] != "owner":
        raise HTTPException(403, "Only the project owner can do that.")


def private_folder(project_id: str) -> Path:
    """The project's own working folder under Mula's workspace, created owner-only. Every chat path
    comes through here, so this is also where a project first gets the ICM template (AGENTS.md,
    CLAUDE.md and the Agent Builder agent): new projects on first use, existing ones on their next."""
    folder = workspace_folder(project_id) / PRIVATE_FOLDER
    if folder.is_symlink():
        raise HTTPException(409, "The project's folder must not be a symbolic link.")
    folder.mkdir(mode=0o700, exist_ok=True)
    resolved = folder.resolve()
    if icm_install.ensure_project_template(resolved):
        # The `/` menu lists skills, and Agent Builder is a new one.
        commands.forget()
    return resolved


def chosen_folder(project_id: str) -> str | None:
    with database() as db:
        row = db.execute("SELECT working_dir FROM projects WHERE id = %s", (project_id,)).fetchone()
    if row is None:
        return None
    return row["working_dir"]


def working_folder(project_id: str) -> Path:
    """Where this project's chats run: the owner's chosen folder, else the private one. A chosen
    folder that has since disappeared is an error, not a silent fallback: edits must never land
    somewhere the owner didn't pick."""
    chosen = chosen_folder(project_id)
    if chosen is None:
        return private_folder(project_id)
    folder = Path(chosen)
    if not folder.is_dir():
        raise HTTPException(409, "The folder chosen for this project's chats no longer exists. Choose another in Chats, or use the private folder.")
    return folder


def folder_view(project_id: str) -> dict:
    chosen = chosen_folder(project_id)
    if chosen is None:
        return {"path": str(private_folder(project_id)), "private": True}
    return {"path": chosen, "private": False}


def set_folder(project: dict, path: str | None) -> dict:
    """Owner only. `None` goes back to the private folder."""
    require_owner(project)
    if path is None:
        value = None
    else:
        value = checked_folder(path, workspace_folder(project["id"]))
    with database() as db:
        db.execute("UPDATE projects SET working_dir = %s WHERE id = %s", (value, project["id"]))
    return folder_view(project["id"])


def checked_folder(path: str, workspace: Path) -> str:
    """An absolute, existing folder that isn't home, `/`, the Mula repository, or Mula's own data."""
    text = path.strip()
    if not text.startswith(("/", "~")):
        raise HTTPException(422, "Give the folder's full path, starting with / or ~.")
    try:
        (resolved,) = check_write_dirs([text], workspace)
    except AdapterError as error:
        raise HTTPException(422, error.message) from error
    folder = Path(resolved)
    runtime = (PROJECT_ROOT / ".runtime").resolve()
    if folder == runtime or runtime in folder.parents:
        raise HTTPException(422, "Mula's own data folder can't be a chat's working folder.")
    return str(folder)


def session_for(chat_id: str) -> tuple[str, bool]:
    """The Claude session a chat's next turn uses and whether it already exists (resume). A chat that
    has never had a turn gets a new id, which is stored only once Claude confirms it started."""
    with database() as db:
        row = db.execute("SELECT claude_session_id FROM chats WHERE id = %s", (chat_id,)).fetchone()
    if row is None or row["claude_session_id"] is None:
        return str(uuid4()), False
    return row["claude_session_id"], True


def record_session(chat_id: str, session_id: str) -> None:
    """Remember the session (after its first init, or after /clear starts a new conversation)."""
    with database() as db:
        db.execute("UPDATE chats SET claude_session_id = %s WHERE id = %s", (session_id, chat_id))


async def readiness() -> None:
    """For /ready: Claude Code is installed and logged in."""
    from ..cli_adapters import registry
    from .runner import BACKEND, TurnError
    status = await registry.ADAPTERS[BACKEND].status()
    if not status["ready"]:
        message = status["detail"]
        if status["command"]:
            message += f" Run: {status['command']}"
        raise TurnError(message, 503)
