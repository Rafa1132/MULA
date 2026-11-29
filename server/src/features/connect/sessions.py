"""Claude's memory of a chat, carried between computers.

Claude Code keeps a conversation in a session file on the computer that ran it
(~/.claude/projects/<folder name>/<session id>.jsonl). In a Connect project the next message may be
sent by a teammate, so the next turn runs on another computer. After each turn the helper uploads
the chat's session file here; before resuming, the next helper downloads it and puts it where its
own Claude Code looks.

A chat that last ran on the Mula server itself (before the owner turned Connect on) has no copy
here yet, so the server's own session file is offered instead.
"""
import os
from pathlib import Path
import re
import tempfile

from fastapi import HTTPException

from ..claude_code import service as claude_service
# Read at call time, so tests (and MULA_DATA_DIR) decide where sessions go.
from ..memory import store

MAX_SESSION_BYTES = 20_000_000
SESSION_ID = re.compile(r"[0-9A-Za-z-]{1,64}")


def store_folder(project_id: str) -> Path:
    root = store.DATA_DIR / "connect_sessions"
    folder = root / project_id
    for directory in (root, folder):
        if directory.is_symlink():
            raise HTTPException(409, "Session folders must not be symbolic links.")
        directory.mkdir(mode=0o700, exist_ok=True)
    return folder


def claude_folder_name(folder: Path) -> str:
    """The folder name Claude Code files a working folder's sessions under: every character that
    isn't a letter or digit becomes `-`."""
    return re.sub(r"[^A-Za-z0-9]", "-", str(folder))


def server_session_file(project_id: str, session_id: str) -> Path:
    folder = claude_service.working_folder(project_id)
    return Path.home() / ".claude" / "projects" / claude_folder_name(folder) / f"{session_id}.jsonl"


def save(project_id: str, chat_id: str, data: bytes) -> None:
    if len(data) > MAX_SESSION_BYTES:
        raise HTTPException(413, "That session is larger than Mula keeps.")
    folder = store_folder(project_id)
    target = folder / f"{chat_id}.jsonl"
    if target.is_symlink():
        raise HTTPException(409, "Session files must not be symbolic links.")
    handle, staging = tempfile.mkstemp(dir=folder, prefix=".session-")
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(data)
        os.replace(staging, target)
    except BaseException:
        Path(staging).unlink(missing_ok=True)
        raise


def load(project_id: str, chat_id: str) -> bytes:
    """The chat's session file: the last upload, else the server's own. 404 when there is neither."""
    stored = store_folder(project_id) / f"{chat_id}.jsonl"
    candidates = [stored]
    session_id, resume = claude_service.session_for(chat_id)
    if resume and SESSION_ID.fullmatch(session_id):
        candidates.append(server_session_file(project_id, session_id))
    for path in candidates:
        if path.is_file() and not path.is_symlink():
            if path.stat().st_size > MAX_SESSION_BYTES:
                raise HTTPException(413, "That session is larger than Mula keeps.")
            return path.read_bytes()
    raise HTTPException(404, "There is no saved session for this chat yet.")
