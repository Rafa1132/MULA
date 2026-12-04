"""HTTP for the workspace MCP server's OAuth (logic in oauth.py).

The approval page is plain HTML served by the API itself, not the web app: on the hosted server only
the API is public (docker/Caddyfile.public), and the page must open in whatever browser the app uses.
Every value on it is escaped; it can't be framed; the approval it belongs to is named by a random id
that only this browser got.
"""
import html
import json
import logging

from fastapi import APIRouter, Form, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from ...common.database import act_as
from ..auth import service as accounts
from ..connect import linking
from ..workspaces import service as projects
from . import oauth

router = APIRouter()
logger = logging.getLogger(__name__)

MAX_REGISTRATION_BYTES = 8_000
ROLE_NOTES = {"owner": "can read, run and build", "editor": "can read, run and build", "member": "can read"}
# The page never runs scripts and can't be put in a frame by another site.
PAGE_HEADERS = {"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'",
                "X-Frame-Options": "DENY", "Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}

STYLE = """
body{margin:0;min-height:100vh;display:grid;place-items:center;background:#0b0b0c;color:#f2eee8;
font:15px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
main{width:min(400px,calc(100vw - 32px));padding:28px;border:1px solid #2a2a2a;border-radius:18px;background:#121212}
h1{margin:0 0 6px;font-size:20px}p{margin:0 0 16px;color:#a8a29a}label{display:block;margin:0 0 12px;font-size:13px;color:#a8a29a}
input,select{box-sizing:border-box;width:100%;margin-top:4px;padding:10px 12px;border:1px solid #3a3a3a;border-radius:10px;
background:#000;color:#f2eee8;font:inherit}
.row{display:flex;gap:8px;margin-top:8px}button{flex:1;padding:10px 14px;border-radius:999px;border:1px solid #f2eee8;
background:#f2eee8;color:#000;font:inherit;font-weight:600;cursor:pointer}button.quiet{background:transparent;color:#f2eee8;border-color:#3a3a3a}
.error{padding:10px 12px;border-radius:10px;background:#2a1414;color:#ffb4a8}strong{color:#f2eee8}
"""


def page(title: str, body: str, status: int = 200) -> HTMLResponse:
    document = (f"<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" "
                f"content=\"width=device-width,initial-scale=1\"><title>{html.escape(title)} · Mula</title>"
                f"<style>{STYLE}</style></head><body><main>{body}</main></body></html>")
    return HTMLResponse(document, status_code=status, headers=PAGE_HEADERS)


def error_page(message: str, status: int = 400) -> HTMLResponse:
    return page("Can't connect", f"<h1>Can't connect</h1><p class=\"error\">{html.escape(message)}</p>", status)


def sign_in_page(approval_id: str, client_name: str, problem: str = "", return_host: str = "") -> HTMLResponse:
    returns = ""
    if return_host:
        returns = f"<p>After you allow it, you&#x27;ll go back to <strong>{html.escape(return_host)}</strong>.</p>"
    notice = ""
    if problem:
        notice = f"<p class=\"error\" role=\"alert\">{html.escape(problem)}</p>"
    return page("Sign in", f"""
<h1>Connect {html.escape(client_name)} to Mula</h1>
<p><strong>{html.escape(client_name)}</strong> wants to use the workspaces of one of your projects. Sign in to choose which.</p>
{returns}{notice}
<form method="post" action="/oauth/approvals/{html.escape(approval_id)}/sign-in">
<label>Username<input name="username" autocomplete="username" required maxlength="64" autofocus></label>
<label>Password<input name="password" type="password" autocomplete="current-password" required maxlength="256"></label>
<div class="row"><button type="submit">Sign in</button></div>
</form>""")


def project_page(approval_id: str, client_name: str, username: str, found: list[dict]) -> HTMLResponse:
    if not found:
        return error_page("Your account isn't on any project yet. Create one in Mula first.")
    options = "".join(
        f"<option value=\"{html.escape(item['id'])}\">{html.escape(item['display_name'])} "
        f"({html.escape(ROLE_NOTES.get(item['role'], 'can read'))})</option>" for item in found)
    return page("Choose a project", f"""
<h1>Connect {html.escape(client_name)}</h1>
<p>Signed in as <strong>{html.escape(username)}</strong>. Choose the project whose workspaces {html.escape(client_name)} may use. You can disconnect it any time on that project's Workspaces page.</p>
<form method="post" action="/oauth/approvals/{html.escape(approval_id)}/decide">
<label>Project<select name="project_id">{options}</select></label>
<div class="row"><button class="quiet" type="submit" name="decision" value="deny">Cancel</button>
<button type="submit" name="decision" value="approve">Allow</button></div>
</form>""")


def stale_page(approval_id: str, error: oauth.OAuthError) -> HTMLResponse:
    """For a sign-in link that can't be used any more: a link already approved says so (the app has its
    answer), anything else is the expiry message."""
    if oauth.already_approved(approval_id):
        return page("Already approved", "<h1>Already approved</h1><p>This connection went through. "
                    "Go back to your app; there's nothing more to do here.</p>")
    return error_page(error.message)


def oauth_error(error: oauth.OAuthError) -> JSONResponse:
    return JSONResponse({"error": error.code, "error_description": error.message}, status_code=error.status,
                        headers={"Cache-Control": "no-store"})


# --- discovery -----------------------------------------------------------------------------------

@router.get("/.well-known/oauth-protected-resource")
@router.get("/.well-known/oauth-protected-resource/workspace-mcp")
@router.get("/.well-known/oauth-protected-resource/workspace-mcp/")
def protected_resource():
    return oauth.protected_resource_metadata()


@router.get("/.well-known/oauth-protected-resource/workspace-mcp/{rest:path}")
def project_resource(rest: str):
    """A project's address (/workspace-mcp/<id>/<name>-mcp): the same document, naming that address."""
    path = "/workspace-mcp/" + rest
    if oauth.project_path(path) is None:
        return JSONResponse({"detail": "Not found"}, status_code=404)
    return oauth.protected_resource_metadata(path)


# Clients look for this in different places: at the root (RFC 8414), with the MCP path appended (the
# MCP spec's path-aware lookup), or as OpenID configuration. All get the same document.
@router.get("/.well-known/oauth-authorization-server")
@router.get("/.well-known/oauth-authorization-server/workspace-mcp")
@router.get("/.well-known/oauth-authorization-server/workspace-mcp/")
@router.get("/.well-known/openid-configuration")
@router.get("/.well-known/openid-configuration/workspace-mcp")
@router.get("/.well-known/oauth-authorization-server/workspace-mcp/{rest:path}")
@router.get("/.well-known/openid-configuration/workspace-mcp/{rest:path}")
def authorization_server(rest: str = ""):
    return oauth.authorization_server_metadata()


# --- registration and tokens ------------------------------------------------------------------------

@router.post("/oauth/register", status_code=201)
async def register(request: Request):
    data = await request.body()
    if len(data) > MAX_REGISTRATION_BYTES:
        return oauth_error(oauth.OAuthError("invalid_client_metadata", "That registration is too large.", 413))
    try:
        body = json.loads(data)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return oauth_error(oauth.OAuthError("invalid_client_metadata", "Send the registration as JSON."))
    if not isinstance(body, dict):
        return oauth_error(oauth.OAuthError("invalid_client_metadata", "Send the registration as a JSON object."))
    try:
        return JSONResponse(oauth.register(body), status_code=201, headers={"Cache-Control": "no-store"})
    except oauth.OAuthError as error:
        # Why an app couldn't register, without its request (only Mula's own message).
        # The shape of what was sent helps tell what an unfamiliar app expects (no secrets in it).
        uris = body.get("redirect_uris")
        count = "none"
        if isinstance(uris, list):
            count = str(len(uris))
        logger.warning("OAuth registration refused: %s (redirect_uris: %s, fields: %s)", error.message, count,
                       ", ".join(sorted(str(key)[:40] for key in list(body)[:20])))
        return oauth_error(error)


@router.post("/oauth/token")
async def token(request: Request, authorization: str | None = Header(default=None)):
    form = await request.form()
    values = {key: value for key, value in form.items() if isinstance(value, str)}
    try:
        return JSONResponse(oauth.exchange_code(values, authorization), headers={"Cache-Control": "no-store", "Pragma": "no-cache"})
    except oauth.OAuthError as error:
        return oauth_error(error)


# --- the approval page ---------------------------------------------------------------------------

@router.get("/oauth/authorize")
def authorize(request: Request):
    params = dict(request.query_params)
    try:
        started = oauth.start_approval(params)
    except oauth.OAuthError as error:
        return error_page(error.message)
    return sign_in_page(started["id"], started["client_name"], return_host=started["return_host"])


@router.post("/oauth/approvals/{approval_id}/sign-in")
def sign_in(approval_id: str, username: str = Form(max_length=64), password: str = Form(max_length=256)):
    try:
        approval = oauth.pending(approval_id)
    except oauth.OAuthError as error:
        return stale_page(approval_id, error)
    try:
        account = accounts.verify_password(username.strip(), password)
    except HTTPException as error:
        return sign_in_page(approval_id, approval["client_name"], str(error.detail))
    oauth.signed_in(approval_id, account["id"])
    # Signed in with their password: the project list is read as them.
    act_as(account["id"])
    found = projects.projects_for(account["id"])
    if approval["project_id"] is not None:
        # The connector was added with one project's address: only that project can be chosen.
        found = [item for item in found if item["id"] == approval["project_id"]]
        if not found:
            return error_page("This connector is for a project you aren't on. Ask its owner to add you as a teammate.", 403)
    # Membership first, as on tool calls: someone off the project learns nothing about links.
    refused = unlinked_agent_page(account["id"], approval["client_name"])
    if refused is not None:
        return refused
    return project_page(approval_id, approval["client_name"], account["username"], found)


def unlinked_agent_page(account_id: str, client_name: str) -> HTMLResponse | None:
    """A Claude or ChatGPT app may connect only once that agent is linked to the account
    (connect/linking.py); the page says what to do. Other apps go on to Allow."""
    agent = linking.agent_for_client(client_name)
    if agent is None or linking.is_linked(account_id, agent):
        return None
    return error_page(f"{linking.not_linked_reason(agent)} Then add this connector again.", 403)


@router.post("/oauth/approvals/{approval_id}/decide")
def decide(approval_id: str, project_id: str = Form(max_length=64), decision: str = Form(max_length=10)):
    try:
        approval = oauth.pending(approval_id)
    except oauth.OAuthError as error:
        return stale_page(approval_id, error)
    if approval["account_id"] is None:
        return sign_in_page(approval_id, approval["client_name"], "Sign in first.")
    if decision != "approve":
        return RedirectResponse(oauth.deny(approval), status_code=303)
    # The approval was signed in by this account (sign_in above); the checks below read as them.
    act_as(approval["account_id"])
    if approval["project_id"] is not None and project_id != approval["project_id"]:
        return error_page("This connector is for a different project.", 403)
    # The project must still be one this person is on (they may have been removed meanwhile).
    if projects.member_project(approval["account_id"], project_id) is None:
        return error_page("That project wasn't found, or you aren't on it.", 404)
    refused = unlinked_agent_page(approval["account_id"], approval["client_name"])
    if refused is not None:
        return refused
    try:
        target = oauth.approve(approval, project_id)
    except oauth.OAuthError as error:
        return error_page(error.message)
    return RedirectResponse(target, status_code=303)
