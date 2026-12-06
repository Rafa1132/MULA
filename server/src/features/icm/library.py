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
from . import archive, compose, tools, validator
from .workspaces import DRAFT, READY, skill_info
from .files import CopyError, copy_folder, source_files
from .install import ICM_SOURCE, SKILLS

ACCOUNT_ID = re.compile(r"[A-Za-z0-9_-]{1,80}")
# Agents the public Catalogue offers, shipped with Mula: one ICM workspace folder per agent.
CATALOGUE = ICM_SOURCE / "catalogue"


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


def is_draft(path: Path, name: str) -> bool:
    """A Draft has problems the validator calls errors: it is kept, but can't be added to a project."""
    return validator.has_errors(validator.validate_workspace(path, name))


def require_savable(current: Path, copy: Path, name: str, message: str) -> None:
    """A Draft may be saved again with problems still in it, a piece at a time; a Ready agent must stay
    Ready, so a change can't quietly take it out of the projects it could be added to."""
    if is_draft(current, current.name):
        return
    require_valid(copy, name, message)


def with_status(account_id: str, rows: list[dict]) -> list[dict]:
    """Inventory rows with each agent's status (workspaces.DRAFT or READY), read from its files."""
    root = library_root(account_id)
    found = []
    for row in rows:
        path = root / row["name"]
        status = DRAFT
        if path.is_dir() and not path.is_symlink() and not is_draft(path, row["name"]):
            status = READY
        found.append({**row, "status": status})
    return found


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
        # The setup steps are always Mula's, written from tools.json, so they can't drift from it.
        tools.write_guide(staging / name)
        current = root / name
        if current.is_symlink():
            raise HTTPException(409, "The inventory copy is a symbolic link; nothing was changed.")
        if current.exists():
            current.rename(old)
        (staging / name).rename(current)
    except CopyError as error:
        raise HTTPException(error.status, error.message) from error
    except tools.ToolsError as error:
        raise HTTPException(422, {"message": str(error), "issues": []}) from error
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


def catalogue_agent(name: str) -> Path:
    """The shipped folder of a Catalogue agent, or 404. The name is checked before it touches a path."""
    if not isinstance(name, str) or not validator.NAME.fullmatch(name):
        raise HTTPException(404, "That agent isn't in the Catalogue.")
    folder = CATALOGUE / name
    if folder.is_symlink() or not folder.is_dir():
        raise HTTPException(404, "That agent isn't in the Catalogue.")
    return folder


def add_from_catalogue(account_id: str, name: str) -> dict:
    """Copies a Catalogue agent into the account's inventory. Adding it again stores Mula's current copy
    as the next version, the same as saving a workspace again."""
    folder = catalogue_agent(name)
    require_valid(folder, name, "This Catalogue agent has problems, so it wasn't added.")
    return put(account_id, folder, name, skill_info(folder)["description"])


def in_library(account_id: str, name: str) -> bool:
    with database() as db:
        row = db.execute("SELECT 1 FROM library_workspaces WHERE account_id = %s AND name = %s", (account_id, name)).fetchone()
    return row is not None


def build_agent(spec: compose.AgentSpec, folder: Path) -> list[validator.Issue]:
    """Writes the builder's agent into `folder` (which must not exist yet) and returns the validator's findings."""
    try:
        files = compose.compose(spec)
    except compose.ComposeError as error:
        raise HTTPException(422, {"message": str(error), "issues": []}) from error
    for relative, text in files.items():
        path = folder / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return validator.validate_workspace(folder, spec.name)


def check_agent(account_id: str, spec: compose.AgentSpec) -> tuple[list[validator.Issue], dict[str, str]]:
    """What the validator would say and the files Mula would write, without saving anything. The
    configuration page shows both while an agent is new or has unsaved changes."""
    scratch = Path(tempfile.mkdtemp(prefix=".check-", dir=library_root(account_id)))
    try:
        issues = build_agent(spec, scratch / spec.name)
        return issues, compose.compose(spec)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def remove(account_id: str, name: str) -> None:
    """Takes an agent out of the account's inventory: its row and its stored folder. Projects keep their
    own copies (adding copies the folder), so agents already added to a project are not touched."""
    folder = stored(account_id, name)
    # Drop the row first: if deleting the folder then fails, the agent is gone from the list rather
    # than listed with files missing.
    with database() as db:
        db.execute("DELETE FROM library_workspaces WHERE account_id = %s AND name = %s", (account_id, name))
    shutil.rmtree(folder)


def require_new_name(account_id: str, name: str) -> None:
    """An agent name the account can still take: not the builder's own address, not one it already has."""
    if name == "new":
        # The web app's builder lives at /agents/new, so a saved agent can't take that name.
        raise HTTPException(422, {"message": "“new” is reserved. Choose another folder name.", "issues": []})
    if in_library(account_id, name):
        raise HTTPException(409, f"You already have an agent called {name}. Choose another name.")


def save_as(account_id: str, old: str, folder: Path, new: str, description: str) -> dict:
    """Stores `folder` as agent `new`, the next version of `old`. When the name changes the inventory row
    is renamed (so the version carries on) and the old folder is removed."""
    if new == old:
        return put(account_id, folder, new, description)
    require_new_name(account_id, new)
    with database() as db:
        db.execute("UPDATE library_workspaces SET name = %s WHERE account_id = %s AND name = %s", (new, account_id, old))
    try:
        saved = put(account_id, folder, new, description)
    except Exception:
        with database() as db:
            db.execute("UPDATE library_workspaces SET name = %s WHERE account_id = %s AND name = %s", (old, account_id, new))
        raise
    old_folder = library_root(account_id) / inventory_name(old)
    if old_folder.is_dir() and not old_folder.is_symlink():
        shutil.rmtree(old_folder)
    return saved


def create_agent(account_id: str, spec: compose.AgentSpec) -> dict:
    """Saves a new agent from the builder straight into the inventory, with no project, never over one
    already there: the builder makes new agents, it doesn't replace them. An agent with parts left for
    later (no description, no stages) is saved as a Draft, which `add_to_project` refuses until it's Ready."""
    require_new_name(account_id, spec.name)
    scratch = Path(tempfile.mkdtemp(prefix=".build-", dir=library_root(account_id)))
    try:
        folder = scratch / spec.name
        build_agent(spec, folder)
        return put(account_id, folder, spec.name, compose.one_line(spec.description))
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


# --- the agent dashboard ----------------------------------------------------------------------------

def read_files(folder: Path) -> list[dict]:
    """Every file of an agent with its text, or text None for a file that isn't readable text."""
    try:
        relatives = source_files(folder)
    except CopyError as error:
        raise HTTPException(error.status, error.message) from error
    found = []
    for relative in relatives:
        path = folder / relative
        size = path.stat().st_size
        text = None
        readable = path.suffix.lower() in archive.TEXT_SUFFIXES or path.suffix.lower() in tools.CODE_SUFFIXES
        if readable and size <= validator.MAX_FILE_BYTES:
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                text = None
        found.append({"path": relative.as_posix(), "bytes": size, "text": text})
    return found


def library_row(account_id: str, name: str) -> dict:
    with database() as db:
        row = db.execute("""
            SELECT name, version, description, created_at, updated_at FROM library_workspaces
            WHERE account_id = %s AND name = %s
        """, (account_id, name)).fetchone()
    if row is None:
        raise HTTPException(404, "That workspace isn't in your inventory.")
    return dict(row)


def editable(files: list[dict]) -> compose.AgentSpec | None:
    """The builder's fields when the stage editor can change this agent without losing anything."""
    if any(file["text"] is None for file in files):
        return None
    return compose.editable_spec({file["path"]: file["text"] for file in files})


def agent_detail(account_id: str, name: str) -> dict:
    """Everything the dashboard shows: the inventory row, every file, the validator's findings and, when
    the agent is in the builder's shape, its stages as builder fields (`spec`, else None)."""
    folder = stored(account_id, name)
    files = read_files(folder)
    spec = editable(files)
    spec_json = None
    if spec is not None:
        spec_json = spec.model_dump()
    found = validator.validate_workspace(folder, name)
    issues = [issue.to_json() for issue in found]
    status = READY
    if validator.has_errors(found):
        status = DRAFT
    texts = text_files(files)
    stages = [{"folder": stage_folder, "stage": stage.model_dump() if stage is not None else None}
              for stage_folder, stage in compose.read_stages(texts)]
    shared = [item.file for item in compose.shared_files(texts)]
    return {**library_row(account_id, name), "files": files, "spec": spec_json, "stages": stages,
            "shared": shared, "other_files": compose.other_files(texts), "issues": issues, "status": status}


def text_files(files: list[dict]) -> dict[str, str]:
    return {file["path"]: file["text"] for file in files if file["text"] is not None}


def update_stage(account_id: str, name: str, folder: str, stage: compose.Stage) -> dict:
    """Saves one stage's contract and references as the agent's next version; every other file stays as it
    is. For any agent whose stage reads back exactly (see compose.read_stages)."""
    current = stored(account_id, name)
    texts = text_files(read_files(current))
    if dict(compose.read_stages(texts)).get(folder) is None:
        raise HTTPException(409, "This stage can't be changed as a card. Edit its CONTEXT.md instead.")
    try:
        written = compose.stage_files(texts, folder, stage)
    except compose.ComposeError as error:
        raise HTTPException(422, {"message": str(error), "issues": []}) from error
    except compose.NotBuilderShaped as error:
        raise HTTPException(409, "An earlier stage this one reads can't be read as a card. Edit the files instead.") from error
    scratch = Path(tempfile.mkdtemp(prefix=".edit-", dir=library_root(account_id)))
    try:
        try:
            copy = copy_folder(current, scratch, Path(name))
        except CopyError as error:
            raise HTTPException(error.status, error.message) from error
        # The stage's references are replaced as a set: ones the owner removed go.
        shutil.rmtree(copy / "stages" / folder / "references", ignore_errors=True)
        for relative, text in written.items():
            # Every path here was built from a stage folder that exists and validated file names.
            path = copy / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        require_savable(current, copy, name, "This change has problems to fix before it can be saved.")
        return put(account_id, copy, name, skill_info(copy)["description"])
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def restructure_stages(account_id: str, name: str, plan: list[compose.StagePlan],
                       shared: list[compose.ReferenceFile] | None = None) -> dict:
    """Saves any agent's stages in a new order, with stages added, removed or changed, as its next version.
    Kept folders are renumbered (keeping their names) and every mention of them rewritten; see
    compose.restructure. `shared`, when given, replaces the agent's shared files as a set first, so the
    stages can read the new ones (see compose.with_shared)."""
    current = stored(account_id, name)
    texts = text_files(read_files(current))
    # The shared files the owner's list replaces, removed from the copy below before it is written.
    replaced: list[str] = []
    try:
        if shared is not None:
            replaced = [f"shared/{item.file}" for item in compose.shared_files(texts)]
            texts = compose.with_shared(texts, shared)
        written, moves = compose.restructure(texts, plan)
    except compose.ComposeError as error:
        raise HTTPException(422, {"message": str(error), "issues": []}) from error
    scratch = Path(tempfile.mkdtemp(prefix=".stages-", dir=library_root(account_id)))
    try:
        try:
            copy = copy_folder(current, scratch, Path(name))
        except CopyError as error:
            raise HTTPException(error.status, error.message) from error
        for relative in replaced:
            # Each path names a file shared_files found in this folder, so it is inside it.
            (copy / relative).unlink(missing_ok=True)
        stages = copy / "stages"
        # Every kept stage moves aside first, so 01-a becoming 02-a can't land on a folder still in use.
        for folder in compose.stage_folders_in(texts):
            if folder in moves:
                (stages / folder).rename(stages / f".move-{folder}")
            else:
                shutil.rmtree(stages / folder)
        for old, new in moves.items():
            (stages / f".move-{old}").rename(stages / new)
        changed = {moves[item.folder] for item in plan if item.folder and item.stage is not None}
        for folder in changed:
            shutil.rmtree(stages / folder / "references", ignore_errors=True)
        for relative, text in written.items():
            # Paths come from the agent's own files or from validated stage and file names.
            path = copy / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        require_savable(current, copy, name, "These stage changes have problems to fix before they can be saved.")
        return put(account_id, copy, name, skill_info(copy)["description"])
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def update_agent(account_id: str, name: str, spec: compose.AgentSpec) -> dict:
    """Saves the configuration page's changes as the agent's next version; a different `spec.name` renames
    it. Only for an agent the stage editor can read back whole (see `editable`), so nothing is dropped."""
    current = stored(account_id, name)
    if editable(read_files(current)) is None:
        raise HTTPException(409, "This agent has files the stage editor doesn't cover. Edit its files instead.")
    scratch = Path(tempfile.mkdtemp(prefix=".build-", dir=library_root(account_id)))
    try:
        folder = scratch / spec.name
        build_agent(spec, folder)
        require_savable(current, folder, spec.name, "These changes have problems to fix before they can be saved.")
        return save_as(account_id, name, folder, spec.name, compose.one_line(spec.description))
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def first_heading(text: str, heading: str, pattern: str = r"# .+") -> str:
    """`text` with its first line matching `pattern` replaced by `heading` (unchanged if there is none)."""
    lines = text.split("\n")
    for index, line in enumerate(lines):
        if re.fullmatch(pattern, line):
            lines[index] = heading
            break
    return "\n".join(lines)


def renamed_files(folder: Path, old: str, new: str, title: str, description: str) -> None:
    """Writes a new agent name, title and description into an agent's own files: SKILL.md's frontmatter and
    heading, AGENTS.md's heading and folder map, and CONTEXT.md's routing heading. Anything else is left."""
    skill_path = folder / "SKILL.md"
    skill = skill_path.read_text(encoding="utf-8").split("\n")
    if len(skill) < 3 or skill[0] != "---" or "---" not in skill[1:]:
        raise HTTPException(409, "This agent's SKILL.md has no frontmatter to rename. Edit SKILL.md instead.")
    end = skill.index("---", 1)
    found = set()
    for index in range(1, end):
        if skill[index].startswith("name:"):
            skill[index] = f"name: {new}"
            found.add("name")
        elif skill[index].startswith("description:"):
            skill[index] = f"description: {description}"
            found.add("description")
    if found != {"name", "description"}:
        raise HTTPException(409, "This agent's SKILL.md frontmatter isn't one name and one description line. Edit SKILL.md instead.")
    body = first_heading("\n".join(skill[end + 1:]), f"# {title}")
    skill_path.write_text("\n".join(skill[:end + 1]) + "\n" + body, encoding="utf-8")
    agents_path = folder / "AGENTS.md"
    if agents_path.is_file():
        text = first_heading(agents_path.read_text(encoding="utf-8"), f"# {title}")
        # The folder map's first line names the folder.
        text = "\n".join(f"{new}/" if line == f"{old}/" else line for line in text.split("\n"))
        agents_path.write_text(text, encoding="utf-8")
    routing_path = folder / "CONTEXT.md"
    if routing_path.is_file():
        routing_path.write_text(first_heading(routing_path.read_text(encoding="utf-8"), f"# {title}: Routing", r"# .+: Routing"), encoding="utf-8")


def update_identity(account_id: str, name: str, new: str, title: str, description: str) -> dict:
    """Changes any agent's folder name, display name and description, keeping everything else. For agents
    the configuration page can't rewrite whole (a Catalogue agent); builder agents save these with the rest."""
    current = stored(account_id, name)
    scratch = Path(tempfile.mkdtemp(prefix=".rename-", dir=library_root(account_id)))
    try:
        try:
            folder = copy_folder(current, scratch, Path(new))
        except CopyError as error:
            raise HTTPException(error.status, error.message) from error
        renamed_files(folder, name, new, compose.one_line(title), compose.one_line(description))
        require_savable(current, folder, new, "This change has problems to fix before it can be saved.")
        return save_as(account_id, name, folder, new, compose.one_line(description))
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def edit_file(account_id: str, name: str, relative: str, text: str) -> dict:
    """Replaces the text of one file the agent already has and saves the result as the next version, if
    the validator finds no errors. New files and binary files aren't written here."""
    current = stored(account_id, name)
    known = {file["path"]: file for file in read_files(current)}
    file = known.get(relative)
    if file is None or file["text"] is None:
        raise HTTPException(404, "That file isn't one of this agent's text files.")
    if len(text.encode("utf-8")) > validator.MAX_FILE_BYTES:
        raise HTTPException(413, f"A file can be at most {validator.MAX_FILE_BYTES // 1000} KB.")
    scratch = Path(tempfile.mkdtemp(prefix=".edit-", dir=library_root(account_id)))
    try:
        try:
            folder = copy_folder(current, scratch, Path(name))
        except CopyError as error:
            raise HTTPException(error.status, error.message) from error
        # `relative` is one of the agent's own paths (checked above), never one the request made up.
        (folder / relative).write_text(text, encoding="utf-8")
        require_savable(current, folder, name, "This change has problems to fix before it can be saved.")
        return put(account_id, folder, name, skill_info(folder)["description"])
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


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
