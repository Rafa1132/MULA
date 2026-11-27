import re

from fastapi import APIRouter, Depends, HTTPException

from ...common import config
from ..workspaces.access import current_project
from . import service

router = APIRouter(prefix="/api/chats")

# Chat ids are 32 hex characters; anything else is not a chat, before any query runs.
CHAT_ID = re.compile(r"[0-9a-f]{32}")


@router.get("")
def chats(project: dict = Depends(current_project)):
    # `runtime` tells the page whether this project's chat is the Chats page (claude-code) or the
    # single conversation (hermes).
    return {"runtime": config.MULA_CHAT_RUNTIME, "chats": service.list_chats(project["id"])}


@router.get("/{chat_id}")
def chat(chat_id: str, project: dict = Depends(current_project)):
    if not CHAT_ID.fullmatch(chat_id):
        raise HTTPException(404, "That chat wasn't found.")
    found = service.own_chat(project["id"], chat_id)
    return {**found, "messages": service.messages(chat_id)}
