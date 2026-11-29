"""Reading and writing text files under one root folder for the workspace MCP server.

Every path comes from a coding agent, so it is untrusted: it must be relative, without `..`, and no
folder or file on the way may be a symbolic link (a link could point anywhere on this computer).
Writes go to a temporary file next to the target first and are renamed into place, so a reader
never sees half a file."""

import os
from pathlib import Path, PurePosixPath
import tempfile

from ..icm import validator
from ..icm.files import CopyError, safe_parent

MAX_PATH_CHARS = 300
# Workspace files follow the validator's cap, so everything written can also be checked.
MAX_WORKSPACE_FILE_BYTES = validator.MAX_FILE_BYTES
# A stage's output (a report, a table) may be larger than a contract, but stays text.
MAX_OUTPUT_FILE_BYTES = 1_000_000
MAX_LISTED_FILES = validator.MAX_FILES


class FileRefused(Exception):
    """A file request that can't be done. The message is safe to show the agent."""


def relative(raw: str) -> PurePosixPath:
    """A safe relative path from an agent's text, or FileRefused."""
    if not isinstance(raw, str) or len(raw) > MAX_PATH_CHARS or "\x00" in raw or "\\" in raw:
        raise FileRefused("Give a relative path with forward slashes, like stages/01-collect/CONTEXT.md.")
    path = validator.checked_path(raw)
    if path is None or not path.parts:
        raise FileRefused("Give a relative path inside the folder, without .. or a leading /.")
    return path


def existing_file(root: Path, raw: str) -> Path:
    """The file at `raw` under `root`, refusing links on the way and anything that isn't a file."""
    current = root
    for part in relative(raw).parts:
        current = current / part
        if current.is_symlink():
            raise FileRefused(f"{raw} goes through a symbolic link; Mula won't follow it.")
    if not current.is_file():
        raise FileRefused(f"There is no file {raw} here.")
    return current


def read_text(root: Path, raw: str, limit: int) -> str:
    file = existing_file(root, raw)
    if file.stat().st_size > limit:
        raise FileRefused(f"{raw} is larger than {limit // 1000} KB, too large to read here.")
    try:
        return file.read_text(encoding="utf-8")
    except UnicodeDecodeError as error:
        raise FileRefused(f"{raw} isn't a text file.") from error


def write_text(root: Path, raw: str, content: str, limit: int) -> None:
    """Creates or replaces the text file at `raw` under `root`."""
    path = relative(raw)
    data = content.encode("utf-8")
    if len(data) > limit:
        raise FileRefused(f"Keep each file under {limit // 1000} KB.")
    try:
        parent = safe_parent(root, Path(path))
    except CopyError as error:
        raise FileRefused(error.message) from error
    target = parent / path.name
    if target.is_symlink() or target.is_dir():
        raise FileRefused(f"{raw} is a folder or a link, not a file Mula can write.")
    handle, temporary = tempfile.mkstemp(prefix=".mcp-", dir=parent)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def delete_file(root: Path, raw: str) -> None:
    """Deletes the file, then any folders that are left empty, up to (not including) `root`.

    An empty folder still counts in a workspace: an empty stages/01-old/ is a stage without a
    contract, and the agent has no tool to remove folders. rmdir only removes an empty folder."""
    target = existing_file(root, raw)
    target.unlink()
    remove_empty_folders(root, target.parent)


def remove_empty_folders(root: Path, folder: Path) -> None:
    top = root.resolve()
    current = folder
    while current.resolve() != top and top in current.resolve().parents:
        if current.is_symlink() or any(current.iterdir()):
            return
        current.rmdir()
        current = current.parent


def list_files(root: Path) -> list[str]:
    """Every file under `root` as a relative path, sorted; links are skipped, never followed."""
    found: list[str] = []
    if root.is_symlink() or not root.is_dir():
        return found
    for directory, folders, names in os.walk(root, followlinks=False):
        base = Path(directory)
        # Pruning here stops os.walk from descending into linked folders.
        folders[:] = sorted(name for name in folders if not (base / name).is_symlink())
        for name in sorted(names):
            if (base / name).is_symlink() or name.startswith(".mcp-"):
                continue
            found.append((base / name).relative_to(root).as_posix())
            if len(found) >= MAX_LISTED_FILES:
                return sorted(found)
    return sorted(found)
