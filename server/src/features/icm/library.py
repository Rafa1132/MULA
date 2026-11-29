"""The personal inventory: workspaces an account has saved, to add to any of its projects.

Files live in <data>/library/<account id>/<workspace>/, one current copy per workspace; the database keeps
its version, which goes up each time it is saved or uploaded again (as Eduba's V1, V3)."""

import re
import shutil
import tempfile
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException

from ...common.database import database
from ..cli_adapters import service as cli_service
from . import archive, validator
from .workspaces import skill_info
from .files import CopyError, copy_folder
from .install import SKILLS

ACCOUNT_ID = re.compile(r"[A-Za-z0-9_-]{1,80}")


def library_root(account_id: str) -> Path:
    if not ACCOUNT_ID.fullmatch(account_id):
        raise HTTPException(400, "This account can't have an inventory.")
    root = cli_service.DATA_DIR / "library" / account_id
    for directory in (root.parent, root):
        if directory.is_symlink():
            raise HTTPException(409, "The inventory folder must not be a symbolic link.")
        directory.mkdir(mode=0o700, exist_ok=True)
    return root


def invalid(issues: list[validator.Issue], message: str) -> HTTPException:
    """A 422 whose detail lists the validator's findings, so the page can show them."""
    return HTTPException(422, {"message": message, "issues": [issue.to_json() for issue in issues]})


def require_valid(path: Path, name: str, message: str) -> None:
    issues = validator.validate_workspace(path, name)
    if validator.has_errors(issues):
        raise invalid(issues, message)


def list_library(account_id: str) -> list[dict]:
    with database() as db:
        rows = db.execute("""
            SELECT name, version, description, created_at, updated_at FROM library_workspaces
            WHERE account_id = %s ORDER BY updated_at DESC, name
        """, (account_id,)).fetchall()
    return [dict(row) for row in rows]


def versions(account_id: str) -> dict[str, int]:
    """Workspace name to version, for marking project workspaces that are also in the inventory."""
    return {row["name"]: row["version"] for row in list_library(account_id)}


def stored(account_id: str, name: str) -> Path:
    path = library_root(account_id) / inventory_name(name)
    with database() as db:
        row = db.execute("SELECT 1 FROM library_workspaces WHERE account_id = %s AND name = %s", (account_id, name)).fetchone()
    if row is None or path.is_symlink() or not path.is_dir():
        raise HTTPException(404, "That workspace isn't in your inventory.")
    return path


def inventory_name(name: str) -> str:
    if not isinstance(name, str) or not validator.NAME.fullmatch(name):
        raise HTTPException(404, "That workspace isn't in your inventory.")
    return name


def put(account_id: str, source: Path, name: str, description: str) -> dict:
    """Stores `source` as the inventory's copy of `name`, replacing an older copy, and bumps its version."""
    root = library_root(account_id)
    staging = Path(tempfile.mkdtemp(prefix=".incoming-", dir=root))
    old = root / f".old-{uuid4().hex}"
    try:
        copy_folder(source, staging, Path(name))
        current = root / name
        if current.is_symlink():
            raise HTTPException(409, "The inventory copy is a symbolic link; nothing was changed.")
        if current.exists():
            current.rename(old)
        (staging / name).rename(current)
    except CopyError as error:
        raise HTTPException(error.status, error.message) from error
    finally:
        shutil.rmtree(staging, ignore_errors=True)
        if old.exists():
            shutil.rmtree(old)
    with database() as db:
        row = db.execute("""
            INSERT INTO library_workspaces (id, account_id, name, version, description) VALUES (%s, %s, %s, 1, %s)
            ON CONFLICT (account_id, name) DO UPDATE
              SET version = library_workspaces.version + 1, description = EXCLUDED.description, updated_at = now()
            RETURNING name, version, description, created_at, updated_at
        """, (uuid4().hex, account_id, name, description)).fetchone()
    return dict(row)


def save_from_project(account_id: str, workspace_path: Path, description: str) -> dict:
    require_valid(workspace_path, workspace_path.name, "This workspace has problems to fix before it can be saved.")
    return put(account_id, workspace_path, workspace_path.name, description)


def upload(account_id: str, data: bytes) -> tuple[str, dict]:
    """Adds an uploaded workspace zip to the inventory. Returns its name and inventory row."""
    root = library_root(account_id)
    unpacked = Path(tempfile.mkdtemp(prefix=".upload-", dir=root))
    try:
        try:
            folder = archive.unpack(data, unpacked)
        except archive.ArchiveError as error:
            raise HTTPException(422, {"message": error.message, "issues": []}) from error
        except CopyError as error:
            raise HTTPException(422, {"message": error.message, "issues": []}) from error
        require_valid(folder, folder.name, "This workspace has problems, so it wasn't added.")
        description = skill_info(folder)["description"]
        return folder.name, put(account_id, folder, folder.name, description)
    finally:
        shutil.rmtree(unpacked, ignore_errors=True)


def add_to_project(account_id: str, name: str, project_folder: Path) -> Path:
    """Copies the inventory's workspace into the project. Never replaces a workspace already there."""
    source = stored(account_id, name)
    require_valid(source, name, "The inventory copy has problems, so it wasn't added.")
    try:
        return copy_folder(source, project_folder, SKILLS / name)
    except CopyError as error:
        raise HTTPException(error.status, error.message) from error


def download(account_id: str, name: str) -> bytes:
    return archive.export_workspace(stored(account_id, name))
