import re

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field

from ..chats import service as chats
from ..chats.routes import CHAT_ID
from ..workspaces import members
from ..workspaces.access import current_project
from . import commands, runner, service

router = APIRouter(prefix="/api/claude")

# A permission request's id as Claude Code makes it (a UUID, or a short token in tests).
REQUEST_ID = re.compile(r"[A-Za-z0-9_-]{1,80}")


class FolderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    # null goes back to the project's private folder.
    path: str | None = Field(default=None, max_length=1024)


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    allow: bool


def own_live_turn(project: dict, chat_id: str) -> runner.Turn:
    """The chat's running turn, if the chat is this project's. 404 for another project's chat."""
    if not CHAT_ID.fullmatch(chat_id):
        raise HTTPException(404, "That chat wasn't found.")
    chats.own_chat(project["id"], chat_id)
    turn = runner.live_turn(chat_id)
    if turn is None:
        raise HTTPException(409, "This chat isn't answering right now.")
    return turn


@router.get("/commands")
async def slash_commands(project: dict = Depends(current_project)):
    """The `/` menu: Claude Code's commands for this project's folder, its models and permission mode."""
    folder = service.working_folder(project["id"])
    info = await commands.load(folder)
    # `role` tells the page what to offer: Allow / Deny and the modes for owners and editors, the
    # folder control for the owner only.
    return {**info, "folder": service.folder_view(project["id"]), "role": project["role"]}


@router.get("/folder")
def get_folder(project: dict = Depends(current_project)):
    return {**service.folder_view(project["id"]), "role": project["role"]}


@router.put("/folder")
def put_folder(request: FolderRequest, project: dict = Depends(current_project)):
    view = service.set_folder(project, request.path)
    commands.forget()
    return {**view, "role": project["role"]}


@router.post("/chats/{chat_id}/permissions/{request_id}", status_code=204)
def answer_permission(chat_id: str, request_id: str, request: Answer, project: dict = Depends(current_project)):
    """Allow / Deny for an edit or command Claude Code asked to run: the owner's or an editor's."""
    if not members.can_change(project):
        raise HTTPException(403, "Only the owner or an editor can answer that.")
    turn = own_live_turn(project, chat_id)
    # A turn on someone's own computer (Mula Connect) is theirs to approve, nobody else's.
    if turn.account_id is not None and turn.account_id != project["account_id"]:
        raise HTTPException(403, "This turn runs on the sender's computer, so only they can answer it.")
    if not REQUEST_ID.fullmatch(request_id) or not turn.decide(request_id, request.allow):
        raise HTTPException(409, "That request isn't waiting any more.")
    return Response(status_code=204)


@router.post("/chats/{chat_id}/interrupt", status_code=204)
def interrupt(chat_id: str, project: dict = Depends(current_project)):
    """Stop the current reply (like Esc in Claude Code); the chat and its session stay."""
    own_live_turn(project, chat_id).interrupt()
    return Response(status_code=204)
