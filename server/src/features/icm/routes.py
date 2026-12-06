"""HTTP for workspaces (/api/workspaces), the personal workspace inventory (/api/inventory) and the
ICM template in a chosen folder (/api/icm). Every route is project-scoped through `current_project`,
except `GET /api/inventory/mine` (the account's own inventory, for the Workspace page) and
`POST /api/inventory/catalogue/{name}` (adding a Catalogue agent to that inventory) and
`/api/inventory/agents` (the agent builder's save and `/check`, and each saved agent's dashboard:
`GET`/`PUT /agents/{name}`, `PUT /agents/{name}/identity`, `PUT /agents/{name}/stages` (stages and shared files), `PUT /agents/{name}/stages/{folder}` and `PUT /agents/{name}/file`); every project write is owner only.

Note: elsewhere in Mula's code "workspace" can also mean a project (`features/workspaces`,
`.runtime/workspaces/<project>`). Here it always means an ICM workspace inside a project."""

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from ..chats import service as chats
from ..chats.routes import CHAT_ID
from ..claude_code import commands
from ..claude_code import service as claude_service
from ..auth.service import current_account
from ..workspaces.access import current_project
from . import archive, compose, install, library, workspaces
from .files import CopyError

icm_workspaces_router = APIRouter(prefix="/api/workspaces")
inventory_router = APIRouter(prefix="/api/inventory")
icm_router = APIRouter(prefix="/api/icm")

ZIP_TYPE = "application/zip"


class NewWorkspace(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")
    description: str = Field(default="", max_length=workspaces.MAX_DESCRIPTION)


def zip_response(data: bytes, name: str) -> Response:
    # `name` is a validated workspace name, so it is safe in the header.
    return Response(data, media_type=ZIP_TYPE, headers={"Content-Disposition": f"attachment; filename=\"{name}.zip\""})


def chat_view(folder, chat: dict, stage_names: list[str]) -> dict:
    return {
        "id": chat["id"], "title": chat["title"], "created_at": chat["created_at"], "updated_at": chat["updated_at"],
        "message_count": chat.get("message_count"), "kind": chat["kind"], "run_path": chat["run_path"],
        "stages": workspaces.run_status(folder, chat["run_path"], stage_names),
    }


# --- workspaces in this project -----------------------------------------------------------------

@icm_workspaces_router.get("")
def list_workspaces(project: dict = Depends(current_project)):
    folder = claude_service.working_folder(project["id"])
    counts = chats.chat_counts(project["id"])
    saved = library.versions(project["account_id"])
    found = [{**workspace, "chats": counts.get(workspace["name"], 0), "inventory_version": saved.get(workspace["name"])}
             for workspace in workspaces.list_workspaces(folder)]
    return {"workspaces": found, "role": project["role"], "template": install.is_installed(folder),
            "folder": claude_service.folder_view(project["id"])}


@icm_workspaces_router.post("", status_code=201)
def create_workspace(request: NewWorkspace, project: dict = Depends(current_project)):
    """Owner only: a new Draft workspace (SKILL.md only). Its build chat fills in the stages."""
    claude_service.require_owner(project)
    folder = claude_service.working_folder(project["id"])
    path = workspaces.create_draft(folder, request.name, request.description)
    commands.forget()
    return workspaces.workspace_detail(path)


@icm_workspaces_router.get("/chats/{chat_id}")
def workspace_chat(chat_id: str, project: dict = Depends(current_project)):
    """A workspace chat's stages (the workspace's for a run, the harness's for a build) and the
    workspace's Draft or Ready status."""
    if not CHAT_ID.fullmatch(chat_id):
        raise HTTPException(404, "That chat wasn't found.")
    chat = chats.own_chat(project["id"], chat_id)
    if chat["workspace"] is None:
        raise HTTPException(404, "That chat doesn't belong to a workspace.")
    folder = claude_service.working_folder(project["id"])
    path = workspaces.require_workspace(folder, chat["workspace"])
    detail = workspaces.workspace_detail(path)
    stage_names = detail["stages"]
    if chat["kind"] == "build":
        stage_names = workspaces.harness_stages(folder)
    return {
        "workspace": chat["workspace"], "kind": chat["kind"], "run_path": chat["run_path"],
        "stages": workspaces.run_status(folder, chat["run_path"], stage_names),
        "status": detail["status"], "role": project["role"],
    }


@icm_workspaces_router.get("/{name}")
def get_workspace(name: str, project: dict = Depends(current_project)):
    folder = claude_service.working_folder(project["id"])
    path = workspaces.require_workspace(folder, name)
    detail = workspaces.workspace_detail(path)
    runs = [chat_view(folder, chat, detail["stages"]) for chat in chats.list_chats(project["id"], workspace=name, kind="run")]
    harness = workspaces.harness_stages(folder)
    builds = [chat_view(folder, chat, harness) for chat in chats.list_chats(project["id"], workspace=name, kind="build")]
    saved = library.versions(project["account_id"])
    return {**detail, "chats": runs, "builds": builds, "role": project["role"], "inventory_version": saved.get(name)}


@icm_workspaces_router.get("/{name}/download")
def download_workspace(name: str, project: dict = Depends(current_project)):
    path = workspaces.require_workspace(claude_service.working_folder(project["id"]), name)
    return zip_response(archive.export_workspace(path), name)


@icm_workspaces_router.post("/{name}/save")
def save_workspace(name: str, project: dict = Depends(current_project)):
    claude_service.require_owner(project)
    path = workspaces.require_workspace(claude_service.working_folder(project["id"]), name)
    description = workspaces.skill_info(path)["description"]
    return library.save_from_project(project["account_id"], path, description)


# --- the personal inventory ---------------------------------------------------------------------

@inventory_router.get("/mine")
def my_inventory(account: dict = Depends(current_account)):
    """The signed-in account's own inventory, for the Workspace page's Agents section, which has no
    project. Read only; adding, uploading and downloading stay on the project-scoped routes below."""
    return {"workspaces": library.with_status(account["id"], library.list_library(account["id"]))}


@inventory_router.post("/catalogue/{name}", status_code=201)
def add_catalogue_agent(name: str, account: dict = Depends(current_account)):
    """Adds a Catalogue agent to the signed-in account's own inventory. Like `/mine`, it needs no project:
    the Catalogue is outside any project, and the inventory belongs to the account."""
    return library.add_from_catalogue(account["id"], name)


@inventory_router.post("/agents/check")
def check_new_agent(spec: compose.AgentSpec, account: dict = Depends(current_account)):
    """The agent builder's Review step: the validator's findings for what the owner wrote. Saves nothing."""
    issues, files = library.check_agent(account["id"], spec)
    return {"issues": [issue.to_json() for issue in issues], "files": files}


@inventory_router.post("/agents", status_code=201)
def create_new_agent(spec: compose.AgentSpec, account: dict = Depends(current_account)):
    """Saves a new agent from the agent builder into the signed-in account's inventory. No project: an
    agent belongs to the account and is added to projects later. Parts left for later make it a Draft."""
    return library.create_agent(account["id"], spec)


class Identity(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: str = Field(pattern=compose.NAME_PATTERN)
    title: str = Field(min_length=1, max_length=80)
    # Empty only for a Draft: saving it keeps it a Draft (library.require_savable).
    description: str = Field(max_length=1024)


class FileEdit(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    path: str = Field(min_length=1, max_length=300)
    text: str = Field(max_length=300_000)


@inventory_router.get("/agents/{name}")
def agent_dashboard(name: str, account: dict = Depends(current_account)):
    """One saved agent for its dashboard: its files, the validator's findings, and its stages as the
    builder's fields when the stage editor can change it (`spec`, else null)."""
    return library.agent_detail(account["id"], name)


@inventory_router.get("/agents/{name}/download")
def download_agent(name: str, account: dict = Depends(current_account)):
    """A saved agent's folder as a .zip, for the agent's page, which has no project. The same zip as the
    project-scoped inventory download: what upload takes back, without tools installed on someone's computer."""
    return zip_response(library.download(account["id"], name), name)


@inventory_router.delete("/agents/{name}", status_code=204)
def remove_agent(name: str, account: dict = Depends(current_account)):
    """Removes a saved agent from the account's inventory. Copies already added to projects stay."""
    library.remove(account["id"], name)
    return Response(status_code=204)


@inventory_router.put("/agents/{name}")
def update_agent(name: str, spec: compose.AgentSpec, account: dict = Depends(current_account)):
    """Saves the dashboard's stage changes as the agent's next version."""
    return library.update_agent(account["id"], name, spec)


@inventory_router.put("/agents/{name}/identity")
def update_agent_identity(name: str, identity: Identity, account: dict = Depends(current_account)):
    """Renames any agent (folder name and display name) and changes its description; other files stay."""
    return library.update_identity(account["id"], name, identity.name, identity.title, identity.description)


class StageOrder(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    stages: list[compose.StagePlan] = Field(min_length=1, max_length=20)
    # The agent's shared files as the configuration page lists them; left out, they stay as they are.
    shared: list[compose.ReferenceFile] | None = Field(default=None, max_length=20)


@inventory_router.put("/agents/{name}/stages")
def restructure_agent_stages(name: str, order: StageOrder, account: dict = Depends(current_account)):
    """Saves any agent's stages in a new order, with stages added, removed or changed, and its shared files
    when they are sent, as its next version. Folders are renumbered and every mention of them rewritten."""
    return library.restructure_stages(account["id"], name, order.stages, order.shared)


@inventory_router.put("/agents/{name}/stages/{folder}")
def update_agent_stage(name: str, folder: str, stage: compose.Stage, account: dict = Depends(current_account)):
    """Saves one stage (its contract and references) as the agent's next version; other files stay."""
    return library.update_stage(account["id"], name, folder, stage)


@inventory_router.put("/agents/{name}/file")
def edit_agent_file(name: str, edit: FileEdit, account: dict = Depends(current_account)):
    """Replaces one existing text file of the agent and saves it as the next version."""
    return library.edit_file(account["id"], name, edit.path, edit.text)


@inventory_router.get("/workspaces")
def inventory(project: dict = Depends(current_project)):
    rows = library.with_status(project["account_id"], library.list_library(project["account_id"]))
    return {"workspaces": rows, "role": project["role"]}


@inventory_router.post("/workspaces", status_code=201)
async def upload_workspace(request: Request, add: bool = False, project: dict = Depends(current_project)):
    """A raw application/zip body. With ?add=true the workspace is also added to this project."""
    claude_service.require_owner(project)
    if request.headers.get("content-type", "").split(";")[0].strip() != ZIP_TYPE:
        raise HTTPException(415, "Upload the workspace as a .zip file.")
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > archive.MAX_ZIP_BYTES:
            raise HTTPException(413, f"The zip is too big; workspaces are at most {archive.MAX_ZIP_BYTES // 1_000_000} MB.")
    name, row = library.upload(project["account_id"], bytes(data))
    added = False
    if add:
        library.add_to_project(project["account_id"], name, claude_service.working_folder(project["id"]))
        commands.forget()
        added = True
    return {**row, "added": added}


@inventory_router.post("/workspaces/{name}/add", status_code=201)
def add_workspace(name: str, project: dict = Depends(current_project)):
    claude_service.require_owner(project)
    folder = claude_service.working_folder(project["id"])
    path = library.add_to_project(project["account_id"], name, folder)
    commands.forget()
    return workspaces.workspace_detail(path)


@inventory_router.get("/workspaces/{name}/download")
def download_inventory_workspace(name: str, project: dict = Depends(current_project)):
    return zip_response(library.download(project["account_id"], name), name)


# --- the template in a chosen folder ------------------------------------------------------------

@icm_router.post("/template", status_code=201)
def set_up_template(project: dict = Depends(current_project)):
    """Owner only: writes AGENTS.md, CLAUDE.md and the harness into the chosen folder. Private
    folders get them automatically. 409 with the clashes if AGENTS.md or CLAUDE.md already exists."""
    claude_service.require_owner(project)
    folder = claude_service.working_folder(project["id"])
    try:
        install.install_template(folder)
    except install.TemplateClash as clash:
        raise HTTPException(409, {"message": "Some of the template's files are already in this folder; nothing was written.",
                                  "clashes": clash.clashes}) from clash
    except (CopyError, OSError) as error:
        raise HTTPException(409, f"The template couldn't be written: {error}") from error
    commands.forget()
    return {"template": True}
