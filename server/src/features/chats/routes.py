import re

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from ...common import config
from ..workspaces.access import current_project
from ..claude_code import runner
from . import live, service

router = APIRouter(prefix="/api/chats")

# Chat ids are 32 hex characters; anything else is not a chat, before any query runs.
CHAT_ID = re.compile(r"[0-9a-f]{32}")


def answering(chat_id: str) -> str | None:
    return live.answering(chat_id, runner.live_turn(chat_id) is not None)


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
    # `answering` names who is talking to Claude in this chat right now (None when nobody is).
    return {**found, "messages": service.messages(chat_id), "answering": answering(chat_id)}


@router.get("/{chat_id}/watch")
def watch(chat_id: str, project: dict = Depends(current_project)):
    """Teammates' turns in this chat as they happen (NDJSON, see live.py). Membership is checked
    once, when the page connects; a removed teammate's page loses access on its next request."""
    if not CHAT_ID.fullmatch(chat_id):
        raise HTTPException(404, "That chat wasn't found.")
    service.own_chat(project["id"], chat_id)
    try:
        queue = live.register(chat_id)
    except live.TooManyWatchers:
        raise HTTPException(429, "Too many pages have this chat open.") from None
    return StreamingResponse(live.watch(chat_id, queue, lambda: answering(chat_id)), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})
