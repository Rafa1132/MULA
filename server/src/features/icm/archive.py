"""Workspaces as .zip files: export one, and unpack an uploaded one safely.

An uploaded zip is untrusted. It is limited in size and file count, may hold only text files (and a tool's source
files, see tools.py) in one top-level folder, and is unpacked into a fresh folder without trusting any path, size or file type
the zip claims. The caller validates the result before anything reaches a project or the inventory."""

import io
import stat
import zipfile
from pathlib import Path, PurePosixPath

from . import tools, validator
from .files import source_files, write_new

MAX_ZIP_BYTES = 5_000_000
MAX_UNPACKED_BYTES = 20_000_000
MAX_ENTRIES = 300
TEXT_SUFFIXES = {".md", ".txt", ".json", ".csv", ".yaml", ".yml"}
ALLOWED_NAMES = {".gitkeep", "LICENSE"}
# What macOS's Finder adds to zips it makes; skipped rather than refused.
IGNORED = {"__MACOSX", ".DS_Store"}
# What running an agent locally adds to its folder (installed tools and the record of them); skipped, so an
# agent that was set up on someone's computer can still be zipped and uploaded.
IGNORED |= tools.LOCAL_ONLY


class ArchiveError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def export_workspace(path: Path) -> bytes:
    """The workspace folder as a zip whose single top-level folder is the workspace's name."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for relative in source_files(path):
            archive.writestr(f"{path.name}/{relative.as_posix()}", (path / relative).read_bytes())
    return buffer.getvalue()


def entry_path(name: str) -> PurePosixPath:
    if "\\" in name or name.startswith("/") or "\x00" in name:
        raise ArchiveError(f"\"{name}\" isn't a safe path inside a zip.")
    path = PurePosixPath(name)
    if any(part in ("..", "") for part in path.parts) or (path.parts and ":" in path.parts[0]):
        raise ArchiveError(f"\"{name}\" isn't a safe path inside a zip.")
    return path


def is_link(info: zipfile.ZipInfo) -> bool:
    return stat.S_ISLNK(info.external_attr >> 16)


def allowed_file(path: PurePosixPath) -> bool:
    """`path` includes the workspace's folder. Source files are allowed only in a tool's project (tools/<name>/)."""
    if path.name in ALLOWED_NAMES or path.suffix.lower() in TEXT_SUFFIXES:
        return True
    return path.suffix.lower() in tools.CODE_SUFFIXES and len(path.parts) > 3 and path.parts[1] == "tools"


def unpack(data: bytes, destination: Path) -> Path:
    """Unpacks a workspace zip into the empty folder `destination` and returns the workspace's folder in it."""
    if len(data) > MAX_ZIP_BYTES:
        raise ArchiveError(f"The zip is too big; workspaces are at most {MAX_ZIP_BYTES // 1_000_000} MB.")
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as error:
        raise ArchiveError("That file isn't a readable .zip.") from error
    with archive:
        entries = [info for info in archive.infolist() if not ignored(info.filename)]
        if not entries:
            raise ArchiveError("The zip is empty.")
        if len(entries) > MAX_ENTRIES:
            raise ArchiveError(f"The zip holds too many files; workspaces have at most {MAX_ENTRIES}.")
        tops = set()
        files = []
        for info in entries:
            path = entry_path(info.filename)
            if is_link(info):
                raise ArchiveError(f"\"{info.filename}\" is a symbolic link; workspaces can't contain links.")
            tops.add(path.parts[0])
            if info.is_dir():
                continue
            if len(path.parts) < 2:
                raise ArchiveError("Put the workspace's files inside one folder named after the workspace.")
            if not allowed_file(path):
                raise ArchiveError(f"\"{info.filename}\" isn't a text file. Workspaces may only contain .md, .txt, .json, .csv, .yaml and .yml files, plus .ts and .tsx inside tools/<name>/.")
            files.append((info, path))
        if len(tops) != 1:
            raise ArchiveError("The zip must hold exactly one folder: the workspace.")
        (name,) = tops
        if not validator.NAME.fullmatch(name):
            raise ArchiveError(f"\"{name}\" isn't a valid workspace name: use lowercase letters, digits and hyphens.")
        written = 0
        for info, path in files:
            body = read_limited(archive, info, MAX_UNPACKED_BYTES - written)
            written += len(body)
            write_new(destination, Path(*path.parts), body)
    folder = destination / name
    folder.mkdir(exist_ok=True)
    return folder


def ignored(name: str) -> bool:
    return any(part in IGNORED for part in name.split("/")) or name.split("/")[-1].startswith("._")


def read_limited(archive: zipfile.ZipFile, info: zipfile.ZipInfo, allowance: int) -> bytes:
    """A member's real bytes, stopping once the unpacked total would pass the limit (the size a zip
    claims for a member can be a lie)."""
    with archive.open(info) as member:
        body = member.read(allowance + 1)
    if len(body) > allowance:
        raise ArchiveError(f"The workspace is too big unpacked; workspaces are at most {MAX_UNPACKED_BYTES // 1_000_000} MB.")
    return body
