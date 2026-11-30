"""A project's workspaces (skills under .claude/skills/) and their chats' folders under icm/<workspace>/.

A workspace is a Draft while the validator finds errors in it (a new one has no stages yet) and Ready
once it has none. Its build and edit chats run Mula's harness (.mula/harness/) and keep their notes in
icm/<workspace>/builds/<chat>/; its run chats keep each stage's output in icm/<workspace>/<chat>/.
Runs live outside the workspace folder, so it can be copied or saved without anyone's work in it."""

from datetime import date
from pathlib import Path

from fastapi import HTTPException

from . import validator
from .files import CopyError, safe_parent, write_new
from .install import HARNESS, SKILLS

RUNS = Path("icm")
BUILDS = "builds"
# A chat folder's name: the day the chat started and the start of the chat id, e.g. 2026-11-28-3f9a01bc.
RUN_SLUG_CHARS = 8
# What the owner may type as a new workspace's "what it's for" line: one line, no frontmatter breaks.
MAX_DESCRIPTION = 300
DEFAULT_DESCRIPTION = "A workspace being built in Mula."
DRAFT = "draft"
READY = "ready"


def checked_name(name: str) -> str:
    if not isinstance(name, str) or not validator.NAME.fullmatch(name):
        raise HTTPException(404, "That workspace wasn't found.")
    return name


def workspace_folder(folder: Path, name: str) -> Path | None:
    """The workspace's folder in the project, if it is a real folder with a SKILL.md."""
    path = folder / SKILLS / checked_name(name)
    if path.is_symlink() or not path.is_dir() or not (path / "SKILL.md").is_file():
        return None
    return path


def require_workspace(folder: Path, name: str) -> Path:
    path = workspace_folder(folder, name)
    if path is None:
        raise HTTPException(404, "That workspace wasn't found in this project.")
    return path


def skill_info(path: Path) -> dict:
    """Name and description from SKILL.md, read with the validator's size cap."""
    skill = path / "SKILL.md"
    values: dict[str, str] = {}
    try:
        if skill.stat().st_size <= validator.MAX_FILE_BYTES:
            values = validator.frontmatter(skill.read_text(encoding="utf-8")) or {}
    except (OSError, UnicodeDecodeError):
        values = {}
    return {"name": path.name, "description": values.get("description", "")}


def stages(path: Path) -> list[str]:
    """The stage folders under `path`/stages in order (named like 01-collect)."""
    found = []
    stages_dir = path / "stages"
    if not stages_dir.is_dir() or stages_dir.is_symlink():
        return found
    for entry in sorted(stages_dir.iterdir()):
        if entry.is_dir() and not entry.is_symlink() and validator.STAGE.fullmatch(entry.name):
            found.append(entry.name)
    return found


def issue_counts(issues: list[validator.Issue]) -> dict:
    errors = sum(1 for issue in issues if issue.level == "error")
    return {"errors": errors, "warnings": len(issues) - errors}


def status_of(issues: list[validator.Issue]) -> str:
    if validator.has_errors(issues):
        return DRAFT
    return READY


def list_workspaces(folder: Path) -> list[dict]:
    """Every workspace in the project, Drafts included, by folder name."""
    root = folder / SKILLS
    if root.is_symlink() or not root.is_dir():
        return []
    found = []
    for entry in sorted(root.iterdir()):
        if not validator.NAME.fullmatch(entry.name):
            continue
        if workspace_folder(folder, entry.name) is None:
            continue
        issues = validator.validate_workspace(entry)
        found.append({**skill_info(entry), "stages": stages(entry), "issues": issue_counts(issues), "status": status_of(issues)})
    return found


def workspace_detail(path: Path) -> dict:
    issues = validator.validate_workspace(path)
    return {**skill_info(path), "stages": stages(path), "issues": [issue.to_json() for issue in issues],
            "status": status_of(issues)}


def clean_description(text: str | None) -> str:
    """The owner's one-line "what it's for", safe inside SKILL.md's frontmatter."""
    value = " ".join((text or "").split())
    if not value:
        return DEFAULT_DESCRIPTION
    if len(value) > MAX_DESCRIPTION:
        raise HTTPException(422, f"Keep the description under {MAX_DESCRIPTION} characters.")
    if value.startswith(("\"", "'")) or "---" in value:
        raise HTTPException(422, "The description can't start with a quote or contain ---.")
    return value


def draft_skill(name: str, description: str) -> str:
    title = " ".join(word.capitalize() for word in name.split("-"))
    return (f"---\nname: {name}\ndescription: {description}\n---\n\n# {title}\n\n"
            "Draft: this workspace is being built in Mula. Its build chat writes the stages here.\n")


def create_draft(folder: Path, name: str, description: str | None) -> Path:
    """Creates a new Draft workspace holding only SKILL.md. Never replaces anything (409)."""
    checked_name(name)
    text = draft_skill(name, clean_description(description))
    target = folder / SKILLS / name
    if target.exists() or target.is_symlink():
        raise HTTPException(409, f"A workspace named \"{name}\" already exists in this project.")
    try:
        write_new(folder, SKILLS / name / "SKILL.md", text.encode("utf-8"))
    except FileExistsError as error:
        raise HTTPException(409, f"A workspace named \"{name}\" already exists in this project.") from error
    except CopyError as error:
        raise HTTPException(error.status, error.message) from error
    return target


# --- chat folders -------------------------------------------------------------------------------

def chat_slug(chat_id: str, today: date | None) -> str:
    day = today or date.today()
    return f"{day.isoformat()}-{chat_id[:RUN_SLUG_CHARS]}"


def run_path_for(name: str, chat_id: str, today: date | None = None) -> str:
    """A run chat's folder, relative to the project folder."""
    return f"{RUNS.as_posix()}/{checked_name(name)}/{chat_slug(chat_id, today)}"


def build_path_for(name: str, chat_id: str, today: date | None = None) -> str:
    """A build or edit chat's notes folder, relative to the project folder."""
    return f"{RUNS.as_posix()}/{checked_name(name)}/{BUILDS}/{chat_slug(chat_id, today)}"


def harness_stages(folder: Path) -> list[str]:
    """The harness's stages as installed in this project (01-discovery to 05-validation)."""
    return stages(folder / HARNESS)


def prepare_run(folder: Path, run_path: str, stage_names: list[str]) -> None:
    """Creates the chat's folder with an empty output/ per stage, refusing links on the way."""
    for stage in stage_names:
        safe_parent(folder, Path(run_path) / stage / "output" / "x")


def run_folder(folder: Path, run_path: str | None) -> Path | None:
    """The chat's folder, if it exists and nothing on the way is a link."""
    if not run_path:
        return None
    current = folder
    for part in Path(run_path).parts:
        current = current / part
        if current.is_symlink():
            return None
    if not current.is_dir():
        return None
    return current


def output_files(output: Path) -> list[str]:
    """File names in a stage's output/, without .gitkeep (the ICM `status` rule)."""
    if output.is_symlink() or not output.is_dir():
        return []
    return sorted(entry.name for entry in output.iterdir() if entry.name != ".gitkeep" and not entry.is_symlink())


def run_status(folder: Path, run_path: str | None, stage_names: list[str]) -> list[dict]:
    """Each stage: COMPLETE when its output/ holds files other than .gitkeep."""
    run = run_folder(folder, run_path)
    status = []
    for stage in stage_names:
        files: list[str] = []
        if run is not None:
            files = output_files(run / stage / "output")
        status.append({"stage": stage, "complete": bool(files), "files": files})
    return status


# --- what Mula tells Claude Code ----------------------------------------------------------------
# Both notes are built only from a validated workspace name and a path Mula made, never from user text.

def system_note(name: str, run_path: str) -> str:
    """For a run chat."""
    checked_name(name)
    return (f"This chat runs the Mula workspace \"{name}\". Start with .claude/skills/{name}/AGENTS.md "
            f"(Layer 0; SKILL.md if it has none), then its CONTEXT.md and stage CONTEXT.md files. This chat's run folder is {run_path}/ ; write stage outputs "
            f"only into {run_path}/<stage>/output/ and nowhere else.")


def build_note(name: str, build_path: str) -> str:
    """For a build or edit chat."""
    checked_name(name)
    return (f"This chat builds or edits the Mula workspace \"{name}\". Follow {HARNESS.as_posix()}/SKILL.md "
            f"and its stage CONTEXT.md files. The workspace folder is .claude/skills/{name}/ ; write the "
            f"workspace's files only there. This chat's build folder is {build_path}/ ; write stage notes "
            f"only into {build_path}/<stage>/output/. Never edit {HARNESS.as_posix()}/.")
