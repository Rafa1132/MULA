"""One-click coding-agent connections for a project (the Workspaces page's Connect a coding agent).

Each connection is an agent key (features/connect/keys.py) that opens only this project's workspace
MCP server. Creating one returns the key once, with the server's address, so the page can show a
setup to paste straight into Claude Code, Codex or another MCP client. Anyone on the project may
connect their own agents; what the agent may do still follows their role (members read only)."""
import re
import unicodedata
from typing import Literal

from fastapi import APIRouter, Depends, Path
from pydantic import BaseModel, ConfigDict

from ..connect import keys
from ..workspaces.access import current_project
from . import oauth

router = APIRouter(prefix="/api/project/agent-connections")

KEY_ID = r"^[0-9a-f-]{36}$"
# Apps that take a key in their settings. Apps with their own sign-in (the Claude app, ChatGPT) need no
# key from here: they connect with the project's address and Mula's sign-in page (oauth.py).
CLIENT_LABELS = {"claude-code": "Claude Code", "codex": "Codex", "cursor": "Cursor", "vscode": "VS Code",
                 "gemini-cli": "Gemini CLI", "windsurf": "Windsurf", "other": "MCP client"}
FALLBACK_NAME = "mula-mcp"
NAME_CHARS = 40


class NewConnection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    client: Literal["claude-code", "codex", "cursor", "vscode", "gemini-cli", "windsurf", "other"]


def server_url(project: dict) -> str:
    """This project's own address, /workspace-mcp/<id>/<name>-mcp, on the hosted HTTPS address once
    MULA_PUBLIC_URL is set (Caddy passes /workspace-mcp/* on), else this computer's own API port. The id
    keeps it unique when two projects share a name."""
    return oauth.project_url(project["id"], mcp_name(project))


def mcp_name(project: dict) -> str:
    """What the agent calls this server: the project's name as a slug plus -mcp ("mula" → "mula-mcp").
    Letters, digits and dashes only, so it is safe in a shell command and a TOML key; an Untitled or
    all-symbol name falls back to mula-mcp."""
    text = unicodedata.normalize("NFKD", project.get("name") or "").encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:NAME_CHARS].strip("-")
    if not slug:
        return FALLBACK_NAME
    if slug.endswith("-mcp") or slug == "mcp":
        return slug
    return f"{slug}-mcp"


@router.get("")
def list_connections(project: dict = Depends(current_project)):
    return {"connections": keys.list_agent_keys(project["account_id"], project["id"]), "url": server_url(project),
            "name": mcp_name(project), "role": project["role"]}


@router.post("", status_code=201)
def connect_agent(request: NewConnection, project: dict = Depends(current_project)):
    """A new connection. The key is in this one response and never again."""
    public, secret = keys.create_agent_key(project["account_id"], project["id"], CLIENT_LABELS[request.client])
    return {"connection": public, "secret": secret, "url": server_url(project), "name": mcp_name(project), "client": request.client}


@router.delete("/{key_id}")
def disconnect_agent(key_id: str = Path(pattern=KEY_ID), project: dict = Depends(current_project)):
    return keys.revoke_agent_key(project["account_id"], project["id"], key_id)
