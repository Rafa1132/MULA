"""Copying workspace folders without ever overwriting anything or following symbolic links."""

import os
import shutil
import tempfile
from pathlib import Path


class CopyError(Exception):
    """A copy that couldn't happen. `message` is safe to show the owner."""

    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.message = message
        self.status = status


def safe_parent(root: Path, relative: Path) -> Path:
    """Creates the folders from `root` down to `relative`'s parent, refusing any symbolic link on the way.
    `root` itself must already exist (a project folder, a staging folder)."""
    if root.is_symlink() or not root.is_dir():
        raise CopyError(f"{root} isn't a folder Mula can write into.")
    current = root
    for part in relative.parent.parts:
        current = current / part
        if current.is_symlink():
            raise CopyError(f"{current} is a symbolic link; Mula won't write through it.")
        current.mkdir(exist_ok=True)
    return current


def write_new(root: Path, relative: Path, data: bytes) -> None:
    """Writes a file that must not exist yet ("x" mode), under folders that aren't links."""
    safe_parent(root, relative)
    with open(root / relative, "xb") as handle:
        handle.write(data)


def source_files(source: Path) -> list[Path]:
    """Every file under `source`, relative and sorted. Links are refused, never followed."""
    found: list[Path] = []
    for directory, folders, names in os.walk(source, followlinks=False):
        base = Path(directory)
        for entry in [*folders, *names]:
            if (base / entry).is_symlink():
                raise CopyError(f"{(base / entry).relative_to(source)} is a symbolic link; workspaces can't contain links.", 422)
        for name in names:
            found.append((base / name).relative_to(source))
    return sorted(found)


def copy_folder(source: Path, root: Path, relative: Path) -> Path:
    """Copies `source` to `root/relative`, which must not exist, and returns that path. The folders
    between `root` and it must not be links. Files land in a hidden folder next to the destination
    first and are renamed into place at the end, so a failed copy leaves nothing behind."""
    destination = root / relative
    if destination.exists() or destination.is_symlink():
        raise CopyError(f"\"{destination.name}\" already exists here; nothing was changed.")
    parent = safe_parent(root, relative)
    staging = Path(tempfile.mkdtemp(prefix=".incoming-", dir=parent))
    try:
        for relative in source_files(source):
            write_new(staging, relative, (source / relative).read_bytes())
        if destination.exists() or destination.is_symlink():
            raise CopyError(f"\"{destination.name}\" already exists here; nothing was changed.")
        os.rename(staging, destination)
    finally:
        if staging.exists():
            shutil.rmtree(staging)
    return destination
