from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel, ConfigDict, Field

from ..auth import accounts
from . import members, service
from .access import current_project

router = APIRouter(prefix="/api")


class ProjectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    # Optional: a project without a name shows as "Untitled project" until it is renamed.
    name: str | None = Field(default=None, max_length=service.MAX_NAME * 2)


class NewProjectRequest(ProjectRequest):
    description: str | None = Field(default=None, max_length=service.MAX_DESCRIPTION * 2)


@router.get("/workspace")
def workspace(account: dict = Depends(accounts.current_account)):
    with service.database() as db:
        row = service.workspace_of(db, account["id"])
    return {"id": row["id"], "name": row["name"], "projects": service.projects_for(account["id"]), "max_projects": service.MAX_PROJECTS}


@router.get("/projects")
def list_projects(account: dict = Depends(accounts.current_account)):
    return service.projects_for(account["id"])


@router.post("/projects", status_code=201)
def create_project(request: NewProjectRequest, account: dict = Depends(accounts.current_account)):
    return service.create_project(account["id"], request.name, request.description)


@router.patch("/projects/{project_id}")
def rename_project(project_id: str, request: ProjectRequest, account: dict = Depends(accounts.current_account)):
    return service.rename_project(account["id"], project_id, request.name)


@router.get("/project")
def project(project: dict = Depends(current_project)):
    """The project this request is for (from the X-Mula-Project header)."""
    return {"id": project["id"], "name": project["name"], "display_name": project["display_name"], "role": project["role"]}


class NewMember(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    username: str = Field(min_length=1, max_length=members.MAX_USERNAME * 2)
    role: str = Field(max_length=20)


class MemberChange(BaseModel):
    """A new role, whether they may use the owner's OpenRouter credit, or both."""
    model_config = ConfigDict(extra="forbid", strict=True)
    role: str | None = Field(default=None, max_length=20)
    openrouter_allowed: bool | None = None


# Account ids are uuid4 text (features/auth); checked so a bad id is a 422, not a lookup.
ACCOUNT_ID = r"^[0-9a-f-]{36}$"


@router.get("/project/members")
def list_members(project: dict = Depends(current_project)):
    return {"members": members.list_members(project), "role": project["role"]}


@router.post("/project/members", status_code=201)
def add_member(request: NewMember, project: dict = Depends(current_project)):
    return members.add_member(project, request.username, request.role)


@router.patch("/project/members/{account_id}")
def change_member(request: MemberChange, account_id: str = Path(pattern=ACCOUNT_ID), project: dict = Depends(current_project)):
    if request.role is None and request.openrouter_allowed is None:
        raise HTTPException(422, "Send a role, openrouter_allowed, or both.")
    member = None
    if request.role is not None:
        member = members.change_role(project, account_id, request.role)
    if request.openrouter_allowed is not None:
        member = members.set_openrouter(project, account_id, request.openrouter_allowed)
    return member


@router.delete("/project/members/{account_id}", status_code=204)
def remove_member(account_id: str = Path(pattern=ACCOUNT_ID), project: dict = Depends(current_project)):
    members.remove_member(project, account_id)
