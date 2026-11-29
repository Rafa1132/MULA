"""One-click coding-agent connections for a project (the Workspaces page's Connect a coding agent).

Each connection is an agent key (features/connect/keys.py) that opens only this project's workspace
MCP server. Creating one returns the key once, with the server's address, so the page can show a
setup to paste straight into Claude Code, Codex or another MCP client. Anyone on the project may
connect their own agents; what the agent may do still follows their role (members read only)."""
from typing import Literal

from fastapi import APIRouter, Depends, Path
from pydantic import BaseModel, ConfigDict

from ...common import config
from ..connect import keys
from ..workspaces.access import current_project

router = APIRouter(prefix="/api/project/agent-connections")

KEY_ID = r"^[0-9a-f-]{36}$"
LOCAL_URL = "http://127.0.0.1:8000"
MCP_PATH = "/workspace-mcp/"
CLIENT_LABELS = {"claude-code": "Claude Code", "codex": "Codex", "other": "MCP client"}


class NewConnection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    client: Literal["claude-code", "codex", "other"]


def server_url() -> str:
    """Where agents reach the server: the hosted HTTPS address once MULA_PUBLIC_URL is set (Caddy passes
    /workspace-mcp/ on), else this computer's own API port."""
    base = LOCAL_URL
    if config.MULA_PUBLIC_URL:
        base = config.MULA_PUBLIC_URL
    return base + MCP_PATH


@router.get("")
def list_connections(project: dict = Depends(current_project)):
    return {"connections": keys.list_agent_keys(project["account_id"], project["id"]), "url": server_url(),
            "role": project["role"]}


@router.post("", status_code=201)
def connect_agent(request: NewConnection, project: dict = Depends(current_project)):
    """A new connection. The key is in this one response and never again."""
    public, secret = keys.create_agent_key(project["account_id"], project["id"], CLIENT_LABELS[request.client])
    return {"connection": public, "secret": secret, "url": server_url(), "client": request.client}


@router.delete("/{key_id}")
def disconnect_agent(key_id: str = Path(pattern=KEY_ID), project: dict = Depends(current_project)):
    return keys.revoke_agent_key(project["account_id"], project["id"], key_id)
