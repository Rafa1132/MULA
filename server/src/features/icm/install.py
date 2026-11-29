"""The ICM template in a project folder: AGENTS.md, a one-line CLAUDE.md that imports it, and Mula's
workspace harness in .mula/harness/. Installed automatically into private folders, and by the owner's
button into a chosen folder.

AGENTS.md and CLAUDE.md are the owner's once written: never overwritten. The harness is Mula's own
(AGENTS.md says so) and is replaced whenever Mula's copy changes, so build chats always use the
current one."""

import hashlib
import logging
import shutil
from pathlib import Path
from uuid import uuid4

from ...common.paths import PROJECT_ROOT
from .files import CopyError, copy_folder, safe_parent, write_new

ICM_SOURCE = PROJECT_ROOT / "server" / "icm"
PROJECT_FILES = ICM_SOURCE / "project"
HARNESS_SOURCE = ICM_SOURCE / "harness"
HARNESS = Path(".mula") / "harness"
SKILLS = Path(".claude") / "skills"
MARKER = ".mula-icm"
ROOT_FILES = ("AGENTS.md", "CLAUDE.md")
# The Agent Builder that earlier Mula builds installed as a skill, recorded as "<sha256>  <path>" lines.
LEGACY_BUILDER = SKILLS / "agent-builder"
LEGACY_MANIFEST = ICM_SOURCE / "legacy" / "agent-builder.sha256"

log = logging.getLogger(__name__)


class TemplateClash(Exception):
    def __init__(self, clashes: list[str]):
        super().__init__(", ".join(clashes))
        self.clashes = clashes


def targets() -> list[Path]:
    return [Path(name) for name in ROOT_FILES]


def clashes(folder: Path) -> list[str]:
    """Which of the template's owner files already exist in `folder`."""
    return [str(path) for path in targets() if (folder / path).exists() or (folder / path).is_symlink()]


def is_installed(folder: Path) -> bool:
    return (folder / MARKER).is_file()


def install_template(folder: Path) -> None:
    """Writes the template into `folder`. Raises TemplateClash, writing nothing, if AGENTS.md or
    CLAUDE.md exists."""
    found = clashes(folder)
    if found:
        raise TemplateClash(found)
    for name in ROOT_FILES:
        write_new(folder, Path(name), (PROJECT_FILES / name).read_bytes())
    marker = folder / MARKER
    if not marker.exists():
        write_new(folder, Path(MARKER), b"The ICM template was installed here by Mula. Delete this file to have it offered again.\n")
    refresh_harness(folder)


# --- the harness --------------------------------------------------------------------------------

def file_hashes(root: Path) -> dict[str, str] | None:
    """Relative path -> sha256 for every file under `root`; None if `root` is missing or holds a link."""
    if root.is_symlink() or not root.is_dir():
        return None
    hashes = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            return None
        if path.is_file():
            hashes[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashes


def refresh_harness(folder: Path) -> bool:
    """Makes `.mula/harness/` an exact copy of Mula's harness. True if it changed anything.

    The new copy is assembled beside the old one and swapped in by renames, so a build chat never sees
    half a harness. Raises CopyError if `.mula` or the harness is a link."""
    target = folder / HARNESS
    if file_hashes(target) == file_hashes(HARNESS_SOURCE):
        return False
    if target.is_symlink():
        raise CopyError(f"{HARNESS} is a link; Mula won't replace it.")
    staging = HARNESS.parent / f"harness-new-{uuid4().hex[:8]}"
    copy_folder(HARNESS_SOURCE, folder, staging)
    old = None
    if target.exists():
        old = target.parent / f"harness-old-{uuid4().hex[:8]}"
        target.rename(old)
    (folder / staging).rename(target)
    if old is not None:
        shutil.rmtree(old)
    return True


# --- the old Agent Builder ----------------------------------------------------------------------

def legacy_hashes() -> dict[str, str]:
    hashes = {}
    for line in LEGACY_MANIFEST.read_text(encoding="utf-8").splitlines():
        if line.strip():
            digest, path = line.split("  ", 1)
            hashes[path] = digest
    return hashes


def remove_legacy_builder(folder: Path) -> bool:
    """Removes `.claude/skills/agent-builder/` when it is exactly the copy Mula once shipped (the harness
    replaces it). A copy the owner changed, or one holding a link, is left alone and logged."""
    path = folder / LEGACY_BUILDER
    if not path.exists() and not path.is_symlink():
        return False
    if file_hashes(path) != legacy_hashes():
        log.warning("Old Agent Builder kept in %s: it differs from the copy Mula shipped.", path)
        return False
    safe_parent(folder, LEGACY_BUILDER)
    shutil.rmtree(path)
    return True


def ensure_project_template(folder: Path) -> bool:
    """For a project's private folder: installs the template once, then keeps the harness current and
    clears the old Agent Builder. True if anything changed (Claude Code's command list is then stale).

    The marker means "done once": a template the owner deleted on purpose stays deleted. A clash or
    a failed write is logged (paths only) and never stops the chat that triggered it."""
    changed = False
    if not is_installed(folder):
        try:
            install_template(folder)
            changed = True
        except TemplateClash as clash:
            log.warning("ICM template not installed in %s: already there: %s", folder, ", ".join(clash.clashes))
            return False
        except (CopyError, OSError) as error:
            log.warning("ICM template not installed in %s: %s", folder, error)
            return False
    return keep_current(folder) or changed


def keep_current(folder: Path) -> bool:
    """Refreshes the harness and removes the old Agent Builder in an installed folder. Logs and returns
    False on failure instead of raising."""
    changed = False
    try:
        changed = refresh_harness(folder)
    except (CopyError, OSError) as error:
        log.warning("Harness not refreshed in %s: %s", folder, error)
    try:
        changed = remove_legacy_builder(folder) or changed
    except (CopyError, OSError, ValueError) as error:
        log.warning("Old Agent Builder not removed from %s: %s", folder, error)
    return changed
