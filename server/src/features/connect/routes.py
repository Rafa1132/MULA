"""Mula Connect's HTTP routes.

Two kinds of caller:
- The web app, signed in as usual: making and revoking device keys (`/api/connect/keys`), and the
  owner's switch for a project (`/api/project/connect`).
- The helper on someone's computer, with a device key (`Authorization: Bearer mula_connect_…`):
  picking up that person's turns and syncing the files and sessions of projects they are on. A
  project request names the project in `X-Mula-Project` and is checked for membership every time,
  so a teammate removed from a project loses it on their helper at once. A device key never opens
  the web app's own routes.
"""
import ipaddress
import json
from typing import Literal
from pathlib import Path as FilePath

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field

from ...common import config
from ...common import database
from ..auth import accounts
from ..chats import service as chats
from ..chats.routes import CHAT_ID
from ..claude_code import service as claude_service
from ..workspaces import service as workspaces
from ..workspaces.access import HEADER, current_project
from . import agents, computer_setup, files, jobs, keys, linking, projects, sessions, setup_codes

router = APIRouter(prefix="/api")

KEY_ID = r"^[0-9a-f-]{36}$"
JOB_ID = r"^[0-9a-f]{32}$"
# A batch of changed files as JSON: base64 makes MAX_BATCH_BYTES about a third larger.
MAX_CHANGES_BODY = files.MAX_BATCH_BYTES * 3 // 2
MAX_PUT_ITEMS = 1000
MAX_DELETE_ITEMS = files.MAX_FILES


class NewKey(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    label: str = Field(max_length=keys.LABEL_LIMIT * 2)


class ConnectSwitch(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    enabled: bool


class AgentChoice(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    agent: str = Field(max_length=20)


class IdentityReport(BaseModel):
    """Which Claude and ChatGPT logins the helper's computer is signed in to; checked further in
    linking.checked_report."""
    model_config = ConfigDict(extra="forbid", strict=True)
    claude: dict | None = None
    codex: dict | None = None


class SetupCodeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    agent: Literal["claude", "codex"]


class RedeemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    code: str = Field(max_length=20)
    label: str = Field(max_length=keys.LABEL_LIMIT * 2)


class SetupRequest(BaseModel):
    """One-click Connect from a computer: which agents to connect, and the logins it is signed in to."""
    model_config = ConfigDict(extra="forbid", strict=True)
    agents: list[Literal["claude", "codex"]] = Field(min_length=1, max_length=2)
    identities: IdentityReport


class EventBatch(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    events: list = Field(max_length=jobs.MAX_EVENTS_PER_POST)


# --- the web app ---------------------------------------------------------------------------------


@router.get("/connect/keys")
def list_keys(account: dict = Depends(accounts.current_account)):
    # `server` is the address to give the helper (MULA_URL); the web app's own address isn't it.
    return {"keys": keys.list_keys(account["id"]), "max_keys": keys.MAX_ACTIVE_KEYS, "online": jobs.is_online(account["id"]),
            "server": config.server_url()}


@router.post("/connect/keys", status_code=201)
def create_key(request: NewKey, account: dict = Depends(accounts.current_account)):
    """The key is in this one response and never again."""
    public, secret = keys.create_key(account["id"], request.label)
    return {"key": public, "secret": secret}


@router.delete("/connect/keys/{key_id}")
def revoke_key(key_id: str = Path(pattern=KEY_ID), account: dict = Depends(accounts.current_account)):
    return keys.revoke_key(account["id"], key_id)


@router.get("/project/connect")
def project_connect(project: dict = Depends(current_project)):
    """Whether this project runs Claude on each person's computer, and whether yours is connected."""
    return {"enabled": projects.connect_enabled(project["id"]), "online": jobs.is_online(project["account_id"]), "role": project["role"]}


@router.patch("/project/connect")
def switch_connect(request: ConnectSwitch, project: dict = Depends(current_project)):
    if project["role"] != "owner":
        raise HTTPException(403, "Only the project owner can change where Claude runs.")
    projects.set_connect(project["id"], request.enabled)
    return project_connect(project)


@router.get("/project/coding-agent")
def coding_agent(project: dict = Depends(current_project)):
    """Your coding agent (saved on your account) and which ones you can use in this project."""
    return agents.view(project)


@router.put("/project/coding-agent")
def choose_coding_agent(request: AgentChoice, project: dict = Depends(current_project)):
    return agents.choose(project, request.agent)


@router.get("/me/linked-agents")
def linked_agents(account: dict = Depends(accounts.current_account)):
    """Settings → Coding agents: your linked Claude and ChatGPT logins."""
    return linking.view(account["id"], jobs.is_online(account["id"]))


@router.post("/me/linked-agents/{agent}")
def link_agent(agent: str = Path(max_length=20), account: dict = Depends(accounts.current_account)):
    """Links the login your Mula Connect helper reports for this agent (Claude or ChatGPT)."""
    helper = jobs.helper_for(account["id"])
    linking.link(account["id"], agent, jobs.is_online(account["id"]), helper.identities)
    return linking.view(account["id"], jobs.is_online(account["id"]))


@router.post("/me/setup-codes", status_code=201)
def make_setup_code(request: SetupCodeRequest, account: dict = Depends(accounts.current_account)):
    """For the hosted web app, which can't reach the person's computer: a one-line command with a
    one-time code that connects this agent there (setup_codes.py, scripts/connect.sh)."""
    code = setup_codes.new_code(account["id"])
    return {"code": code, "command": setup_codes.command(code, request.agent), "expires_in": setup_codes.CODE_SECONDS}


@router.delete("/me/linked-agents/{agent}")
def unlink_agent(agent: str = Path(max_length=20), account: dict = Depends(accounts.current_account)):
    linking.unlink(account["id"], agent)
    return linking.view(account["id"], jobs.is_online(account["id"]))


# --- the helper ----------------------------------------------------------------------------------


async def device(authorization: str | None = Header(default=None)) -> dict:
    """The account a Connect key acts as. Async, like accounts.current_account, so `act_as` reaches
    the route; the key lookup itself runs in a worker thread."""
    account = await run_in_threadpool(keys.resolve_key, authorization)
    database.act_as(account["id"])
    return account


def device_project(account: dict = Depends(device), x_mula_project: str | None = Header(default=None, alias=HEADER)) -> dict:
    """A project the key's account is on and whose owner turned Connect on; 404 otherwise."""
    if not x_mula_project:
        raise HTTPException(400, "Name the project in X-Mula-Project.")
    row = workspaces.member_project(account["id"], x_mula_project)
    if row is None or not row["connect_enabled"]:
        raise HTTPException(404, "This project was not found, or it doesn't use Mula Connect.")
    return {"id": row["id"], "role": row["role"], "account_id": account["id"], "username": account["username"]}


def job_errors(action):
    try:
        return action()
    except jobs.JobError as error:
        raise HTTPException(error.status, str(error)) from error


@router.get("/connect/me")
def me(account: dict = Depends(device)):
    """The helper's start-up check: whose key this is."""
    return {"username": account["username"]}


def helper_agents(header: str | None) -> tuple[str, ...] | None:
    """The coding agents a helper says its computer can run, from `X-Mula-Agents: claude,local`.
    Unknown names are dropped; no header (a helper from before coding agents) means no change."""
    if header is None:
        return None
    named = {part.strip() for part in header[:200].split(",")}
    return tuple(agent for agent in jobs.HELPER_AGENTS if agent in named)


@router.get("/connect/jobs")
async def next_job(request: Request, account: dict = Depends(device),
                   x_mula_agents: str | None = Header(default=None, alias="X-Mula-Agents")):
    """Long-poll: the next turn this person sent, or {"job": null} after a while."""

    async def connected() -> bool:
        return not await request.is_disconnected()

    return {"job": await jobs.next_job(account["id"], connected, helper_agents(x_mula_agents))}


@router.post("/connect/jobs/{job_id}/events", status_code=204)
def post_events(request: EventBatch, job_id: str = Path(pattern=JOB_ID), account: dict = Depends(device)):
    job_errors(lambda: jobs.push_events(account["id"], job_id, request.events))
    return Response(status_code=204)


@router.get("/connect/jobs/{job_id}/commands")
async def next_commands(job_id: str = Path(pattern=JOB_ID), account: dict = Depends(device)):
    """Long-poll: Allow / Deny answers, interrupt and stop for this job."""
    try:
        commands = await jobs.next_commands(account["id"], job_id)
    except jobs.JobError as error:
        raise HTTPException(error.status, str(error)) from error
    return {"commands": commands}


@router.post("/connect/jobs/{job_id}/finish", status_code=204)
def finish_job(job_id: str = Path(pattern=JOB_ID), account: dict = Depends(device)):
    """The helper is done, files uploaded: the project is free for the next change."""
    job_errors(lambda: jobs.finish(account["id"], job_id))
    return Response(status_code=204)


@router.get("/connect/files/manifest")
def manifest(project: dict = Depends(device_project)):
    return files.manifest(claude_service.working_folder(project["id"]))


@router.get("/connect/files/content")
def file_content(path: str = Query(max_length=files.MAX_PATH_CHARS), project: dict = Depends(device_project)):
    data = files.read_file(claude_service.working_folder(project["id"]), path)
    return Response(content=data, media_type="application/octet-stream")


async def capped_body(request: Request, limit: int) -> bytes:
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        raise HTTPException(413, "That upload is too large.")
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > limit:
            raise HTTPException(413, "That upload is too large.")
    return bytes(data)


def changes_from(body: bytes) -> tuple[str, list, list]:
    try:
        value = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise HTTPException(422, "Send the changes as JSON.") from None
    if not isinstance(value, dict) or set(value) - {"base_version", "put", "delete"}:
        raise HTTPException(422, "Send base_version, put and delete.")
    base_version = value.get("base_version")
    put = value.get("put", [])
    delete = value.get("delete", [])
    if not isinstance(base_version, str) or not isinstance(put, list) or not isinstance(delete, list):
        raise HTTPException(422, "Send base_version, put and delete.")
    if len(put) > MAX_PUT_ITEMS or len(delete) > MAX_DELETE_ITEMS:
        raise HTTPException(413, "Send these changes in smaller batches.")
    if not all(isinstance(item, dict) for item in put):
        raise HTTPException(422, "Each file to put needs a path and content_b64.")
    return base_version, put, delete


@router.post("/connect/files/changes")
async def apply_changes(request: Request, project: dict = Depends(device_project)):
    """What Claude changed on the helper, applied to the master copy if nobody changed it since."""
    base_version, put, delete = changes_from(await capped_body(request, MAX_CHANGES_BODY))
    # Only during this person's own turn that may change files, and while the lease is still theirs.
    if not jobs.may_upload(project["account_id"], project["id"]):
        raise HTTPException(409, "Files can only be uploaded during your own turn in this project.")
    return files.apply_changes(claude_service.working_folder(project["id"]), base_version, put, delete)


def own_chat_id(project: dict, chat_id: str) -> str:
    if not CHAT_ID.fullmatch(chat_id):
        raise HTTPException(404, "That chat wasn't found.")
    chats.own_chat(project["id"], chat_id)
    return chat_id


@router.get("/connect/sessions/{chat_id}")
def get_session(chat_id: str, project: dict = Depends(device_project)):
    data = sessions.load(project["id"], own_chat_id(project, chat_id))
    return Response(content=data, media_type="application/octet-stream")


@router.put("/connect/sessions/{chat_id}", status_code=204)
async def put_session(chat_id: str, request: Request, project: dict = Depends(device_project)):
    own_chat_id(project, chat_id)
    # Only the person whose turn just ran in this chat may replace its session.
    if not any(turn.account_id == project["account_id"] and turn.chat_id == chat_id for turn in jobs.JOBS.values()):
        raise HTTPException(409, "A chat's session can only be uploaded by the turn that ran it.")
    sessions.save(project["id"], chat_id, await capped_body(request, sessions.MAX_SESSION_BYTES))
    return Response(status_code=204)


@router.post("/connect/identities", status_code=204)
def report_identities(request: IdentityReport, account: dict = Depends(device)):
    """The helper says which Claude and ChatGPT logins its computer is signed in to: fingerprints and
    masked labels only (connect/identities.py), never an email or a token."""
    jobs.helper_for(account["id"]).identities = linking.checked_report(request.model_dump())
    return Response(status_code=204)


# --- one-click Connect ---------------------------------------------------------------------------

CONNECT_SCRIPT = FilePath(__file__).resolve().parents[3] / "scripts" / "connect.sh"
SCRIPT_SERVER = "__MULA_SERVER__"


def client_address(request: Request) -> str:
    """Who is asking, for the redeem limit. Behind Caddy every request comes from the loopback, so the
    address Caddy forwarded counts then, and only then."""
    peer = ""
    if request.client is not None:
        peer = request.client.host
    try:
        loopback = ipaddress.ip_address(peer).is_loopback
    except ValueError:
        loopback = False
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    if loopback and forwarded:
        return forwarded[:64]
    return peer or "unknown"


@router.post("/connect/setup-codes/redeem", status_code=201)
def redeem_setup_code(request: RedeemRequest, http: Request):
    """The pasted command trades its one-time code for this computer's key (connect.sh). No sign-in:
    the code is the proof, and it works once."""
    return setup_codes.redeem(request.code, request.label, client_address(http))


@router.post("/connect/setup")
def set_up_computer(request: SetupRequest, account: dict = Depends(device)):
    """One-click Connect: link the logins this computer reports and hand it one MCP key per project
    (computer_setup.py). The helper adds them to Claude Code or Codex itself."""
    report = linking.checked_report(request.identities.model_dump())
    agents_wanted = list(dict.fromkeys(request.agents))
    return computer_setup.set_up(account, agents_wanted, report)


@router.get("/connect/connect.sh", response_class=PlainTextResponse)
def connect_script():
    """The script the hosted Settings page's one-line command runs (scripts/connect.sh), with this
    server's own address filled in from config, never from the request."""
    script = CONNECT_SCRIPT.read_text(encoding="utf-8").replace(SCRIPT_SERVER, config.server_url())
    return PlainTextResponse(script, media_type="text/plain; charset=utf-8")
