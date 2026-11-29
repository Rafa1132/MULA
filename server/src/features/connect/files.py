"""The project's files as Mula Connect sees them: the master copy on the Mula server.

A helper keeps a local mirror of the project's working folder. Before a turn it reads the
`manifest` and downloads what differs; after a turn it uploads what Claude changed with
`apply_changes`. The manifest's `version` is a hash of every path and its content hash, so an
upload made against an older version (someone changed the files since) is refused with 409
instead of overwriting their work. Writes also need the project's lease (lease.py).

What is synced: regular files under the folder, up to MAX_FILES files of MAX_FILE_BYTES each.
Never synced: symbolic links (never followed either), and SKIPPED_DIRS such as `.git` and
`node_modules`, which are large, machine-specific or both.
"""
import base64
import binascii
import hashlib
import os
from pathlib import Path, PurePosixPath
import tempfile

from fastapi import HTTPException

from ..icm.files import CopyError, safe_parent

MAX_FILES = 5000
MAX_FILE_BYTES = 5_000_000
# One upload request at most; the helper splits a turn's changes into batches under it.
MAX_BATCH_BYTES = 10_000_000
MAX_PATH_CHARS = 512
SKIPPED_DIRS = {".git", "node_modules", "__pycache__", ".venv", ".next"}
SKIPPED_FILES = {".DS_Store"}


def relative_path(text: str) -> PurePosixPath:
    """A synced path: relative, forward slashes, no `..`, no empty or hidden-trick parts."""
    if not isinstance(text, str) or not text or len(text) > MAX_PATH_CHARS or "\x00" in text or "\\" in text:
        raise HTTPException(422, "That isn't a file path Mula Connect can sync.")
    path = PurePosixPath(text)
    if path.is_absolute() or any(part in ("", ".", "..") for part in text.split("/")):
        raise HTTPException(422, "That isn't a file path Mula Connect can sync.")
    if any(part in SKIPPED_DIRS for part in path.parts[:-1]) or path.name in SKIPPED_FILES:
        raise HTTPException(422, f"{text} is in a folder Mula Connect doesn't sync.")
    return path


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(65536), b""):
            digest.update(block)
    return digest.hexdigest()


def manifest(root: Path) -> dict:
    """Every synced file with its size and content hash, sorted by path, and the version."""
    if root.is_symlink() or not root.is_dir():
        raise HTTPException(409, "The project's folder isn't available.")
    files = []
    for directory, folders, names in os.walk(root):
        # Prune skipped and linked folders before walking into them; os.walk never follows links.
        folders[:] = sorted(name for name in folders if name not in SKIPPED_DIRS and not (Path(directory) / name).is_symlink())
        for name in sorted(names):
            path = Path(directory) / name
            if name in SKIPPED_FILES or path.is_symlink() or not path.is_file():
                continue
            size = path.stat().st_size
            if size > MAX_FILE_BYTES:
                continue
            files.append({"path": path.relative_to(root).as_posix(), "size": size, "sha256": file_hash(path)})
            if len(files) > MAX_FILES:
                raise HTTPException(413, f"This project has more than {MAX_FILES} files, more than Mula Connect syncs.")
    files.sort(key=lambda entry: entry["path"])
    return {"version": version_of(files), "files": files}


def version_of(files: list[dict]) -> str:
    digest = hashlib.sha256()
    for entry in files:
        digest.update(f"{entry['path']}\0{entry['sha256']}\n".encode("utf-8"))
    return digest.hexdigest()


def inside(root: Path, relative: PurePosixPath) -> Path:
    """The file's place under `root`, refusing any symbolic link on the way."""
    current = root
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise HTTPException(409, f"{relative} goes through a symbolic link; Mula Connect won't follow it.")
    return current


def read_file(root: Path, text: str) -> bytes:
    path = inside(root, relative_path(text))
    if not path.is_file():
        raise HTTPException(404, "That file isn't in the project.")
    if path.stat().st_size > MAX_FILE_BYTES:
        raise HTTPException(413, "That file is larger than Mula Connect syncs.")
    return path.read_bytes()


def decoded(item: dict) -> tuple[PurePosixPath, bytes]:
    path = relative_path(item.get("path"))
    content = item.get("content_b64")
    if not isinstance(content, str):
        raise HTTPException(422, f"{path} has no content.")
    try:
        data = base64.b64decode(content, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(422, f"{path} isn't valid base64.") from None
    if len(data) > MAX_FILE_BYTES:
        raise HTTPException(413, f"{path} is larger than Mula Connect syncs.")
    return path, data


def apply_changes(root: Path, base_version: str, put: list[dict], delete: list[str]) -> dict:
    """Writes and deletes files if nobody changed the project since `base_version`; returns the new
    manifest. Everything is checked before anything is written. Each file is written to a temporary
    file in its own folder and renamed into place, so a reader never sees half a file."""
    current = manifest(root)
    if current["version"] != base_version:
        raise HTTPException(409, "The project's files changed since this computer synced. Sync again, then retry.")
    writes = [decoded(item) for item in put]
    removals = [relative_path(text) for text in delete]
    if sum(len(data) for _, data in writes) > MAX_BATCH_BYTES:
        raise HTTPException(413, "Send these changes in smaller batches.")
    if len({str(path) for path, _ in writes} | {str(path) for path in removals}) != len(writes) + len(removals):
        raise HTTPException(422, "Each file may appear only once in a batch.")
    try:
        for path, data in writes:
            target = inside(root, path)
            if target.is_dir():
                raise HTTPException(409, f"{path} is a folder in the project.")
            folder = safe_parent(root, Path(*path.parts))
            handle, staging = tempfile.mkstemp(dir=folder, prefix=".mula-connect-")
            try:
                with os.fdopen(handle, "wb") as out:
                    out.write(data)
                os.replace(staging, target)
            except BaseException:
                Path(staging).unlink(missing_ok=True)
                raise
        for path in removals:
            target = inside(root, path)
            if target.is_file():
                target.unlink()
    except CopyError as error:
        raise HTTPException(error.status, error.message) from error
    return manifest(root)
