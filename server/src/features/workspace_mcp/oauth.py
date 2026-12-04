"""OAuth 2.1 for the workspace MCP server: what lets an app that only takes a URL connect an agent.

The flow the MCP specification describes, kept small:
1. The app calls /workspace-mcp/ without a token and gets 401 pointing at the protected-resource
   metadata, which names this server as the authorization server (metadata at the site root).
2. It registers itself (dynamic client registration, `register`).
3. It sends the person's browser to the approval page with a PKCE challenge (S256 only). The person
   signs in with their Mula username and password, picks a project and approves (`approve`).
4. The app swaps the one-time code and its PKCE verifier for an access token (`exchange_code`).

The access token is an agent key (connect/keys.py): it opens only that project's workspace MCP
server, appears in the project's Connect a coding agent list, and Disconnect revokes it. It doesn't
expire on its own, so there is no refresh token.
"""
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import re
import secrets
from urllib.parse import urlencode, urlsplit, urlunsplit

from fastapi import HTTPException

from ...common import config
from ...common.database import Jsonb, act_as, system_database
from ..connect import keys

MCP_PATH = "/workspace-mcp/"
SCOPE = "workspaces"
# How long the person has to sign in and approve, and how long the app has to use the code.
APPROVAL_MINUTES = 15
CODE_MINUTES = 5
MAX_CLIENTS = 1000
MAX_REDIRECT_URIS = 20
MAX_URI_CHARS = 500
# The app's own value, sent back unchanged. Google's connectors send about 2,000 characters.
MAX_STATE_CHARS = 4_000
CLIENT_NAME_CHARS = 60
AUTH_METHODS = ("none", "client_secret_post", "client_secret_basic")
# RFC 7636: a verifier is 43–128 unreserved characters; its S256 challenge is 43 base64url characters.
VERIFIER = re.compile(r"[A-Za-z0-9._~-]{43,128}")
CHALLENGE = re.compile(r"[A-Za-z0-9_-]{43}")
LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "[::1]", "::1")


class OAuthError(Exception):
    """An OAuth error response: `code` is the RFC 6749 error, `message` safe to show."""

    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def now() -> datetime:
    return datetime.now(timezone.utc)


# --- addresses ---------------------------------------------------------------------------------

def base_url() -> str:
    """The issuer: the hosted HTTPS address once MULA_PUBLIC_URL is set, else this computer's API port."""
    return config.server_url()


# A project's own address: /workspace-mcp/<project id>/<project name>-mcp. The id decides the project
# (two projects may share a name); the name part is only there to be readable, so renaming a project
# never breaks a connection. The plain /workspace-mcp/ stays for keys that name their project otherwise.
PROJECT_PATH = re.compile(r"/workspace-mcp/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})(?:/([a-z0-9-]{1,60}))?/?")


def project_path(path: str | None) -> tuple[str, str] | None:
    """(project id, the path without a trailing slash) for a project's address, else None."""
    if not path:
        return None
    match = PROJECT_PATH.fullmatch(path)
    if match is None:
        return None
    return match.group(1), path.rstrip("/")


def project_url(project_id: str, name: str) -> str:
    return f"{base_url()}{MCP_PATH}{project_id}/{name}"


def resource_url(path: str | None = None) -> str:
    """The resource an access token is for: a project's address, or the plain server address."""
    found = project_path(path)
    if found is not None:
        return base_url() + found[1]
    return base_url() + MCP_PATH


def resource_metadata_url(path: str | None = None) -> str:
    found = project_path(path)
    suffix = MCP_PATH.rstrip("/")
    if found is not None:
        suffix = found[1]
    return base_url() + "/.well-known/oauth-protected-resource" + suffix


def protected_resource_metadata(path: str | None = None) -> dict:
    return {"resource": resource_url(path), "authorization_servers": [base_url()], "scopes_supported": [SCOPE],
            "bearer_methods_supported": ["header"], "resource_name": "Mula workspaces"}


def resource_project(resource) -> str | None:
    """The project an app's `resource` names (None for the plain address); OAuthError for another server."""
    if not resource:
        return None
    if not isinstance(resource, str) or len(resource) > MAX_URI_CHARS:
        raise OAuthError("invalid_target", "The app asked for a different server than this one.")
    base = base_url()
    if resource.rstrip("/") == (base + MCP_PATH).rstrip("/"):
        return None
    found = None
    if resource.startswith(base):
        found = project_path(resource[len(base):])
    if found is None:
        raise OAuthError("invalid_target", "The app asked for a different server than this one.")
    with system_database() as db:
        row = db.execute("SELECT id FROM projects WHERE id = %s AND archived_at IS NULL", (found[0],)).fetchone()
    if row is None:
        raise OAuthError("invalid_target", "The project in this connector's address wasn't found.")
    return found[0]


def authorization_server_metadata() -> dict:
    base = base_url()
    return {
        "issuer": base,
        "authorization_endpoint": base + "/oauth/authorize",
        "token_endpoint": base + "/oauth/token",
        "registration_endpoint": base + "/oauth/register",
        "scopes_supported": [SCOPE],
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code"],
        "code_challenge_methods_supported": ["S256"],
        "token_endpoint_auth_methods_supported": list(AUTH_METHODS),
    }


# --- registration ------------------------------------------------------------------------------

# A desktop app's own address (RFC 8252 private-use scheme: cursor://…, vscode://…, com.example.app:/…).
APP_SCHEME = re.compile(r"[a-z][a-z0-9+.-]{1,63}")
# Schemes a browser would run or read locally instead of handing to an app: never a redirect.
UNSAFE_SCHEMES = {"javascript", "data", "file", "vbscript", "about", "blob", "filesystem", "view-source", "ws", "wss", "ftp"}


def checked_redirect_uri(raw) -> str:
    """HTTPS anywhere, plain HTTP to this computer (Claude Code and Codex listen on a local port), or a
    desktop app's own scheme (Cursor, VS Code and other native apps, RFC 8252). PKCE is required for
    every app, so a code sent to an address someone else registered is useless without its verifier."""
    if not isinstance(raw, str) or not raw or len(raw) > MAX_URI_CHARS:
        raise OAuthError("invalid_redirect_uri", "Each redirect URI must be a URL of at most 500 characters.")
    parts = urlsplit(raw)
    if parts.fragment or parts.username or parts.password:
        raise OAuthError("invalid_redirect_uri", "Redirect URIs can't hold a fragment or credentials.")
    # A web address needs a host; an app's own address (com.example.app:/callback) may have none.
    if parts.scheme in ("http", "https") and not parts.hostname:
        raise OAuthError("invalid_redirect_uri", "That redirect URI has no host.")
    if parts.scheme == "https":
        return raw
    if parts.scheme == "http" and parts.hostname in LOOPBACK_HOSTS:
        return raw
    if parts.scheme not in ("http", "https") and APP_SCHEME.fullmatch(parts.scheme) and parts.scheme not in UNSAFE_SCHEMES:
        return raw
    raise OAuthError("invalid_redirect_uri", "Redirect URIs must use HTTPS, HTTP to localhost, or the app's own scheme.")


def clean_client_name(raw) -> str:
    if not isinstance(raw, str):
        return "Coding agent"
    name = " ".join(raw.split())[:CLIENT_NAME_CHARS]
    if not name:
        return "Coding agent"
    return name


def register(body: dict) -> dict:
    """RFC 7591 dynamic registration. Returns the client as the RFC's response (with the secret, once)."""
    uris = body.get("redirect_uris")
    # Some apps (Google's connectors) register without a redirect URI. The first one they use at
    # /oauth/authorize is then fixed for good (`bind_redirect_uri`): registration is open to any app
    # anyway, so this gives nothing an app couldn't get by registering that URI itself.
    if uris is None:
        uris = []
    if not isinstance(uris, list) or len(uris) > MAX_REDIRECT_URIS:
        raise OAuthError("invalid_redirect_uri", f"Send at most {MAX_REDIRECT_URIS} redirect_uris.")
    uris = [checked_redirect_uri(uri) for uri in uris]
    method = body.get("token_endpoint_auth_method", "client_secret_basic")
    if method not in AUTH_METHODS:
        raise OAuthError("invalid_client_metadata", "token_endpoint_auth_method must be none, client_secret_post or client_secret_basic.")
    # Apps commonly ask for more than this server does (the Claude app asks for refresh_token too).
    # RFC 7591 lets the server register what it supports and say so in its reply, which always lists
    # only authorization_code and code; refused is only a list that doesn't include those at all.
    for field, required in (("grant_types", "authorization_code"), ("response_types", "code")):
        value = body.get(field)
        if value is not None and (not isinstance(value, list) or required not in value):
            raise OAuthError("invalid_client_metadata", f"{field} must include {required}.")
    name = clean_client_name(body.get("client_name"))
    client_id = secrets.token_urlsafe(24)
    secret = None
    secret_hash = None
    if method != "none":
        secret = secrets.token_urlsafe(32)
        secret_hash = digest(secret)
    with system_database() as db:
        # One lock for every registration, so the cap holds even when apps register at once.
        db.execute("SELECT pg_advisory_xact_lock(hashtext('oauth_clients'))")
        count = db.execute("SELECT count(*) AS n FROM oauth_clients").fetchone()["n"]
        if count >= MAX_CLIENTS:
            raise OAuthError("temporarily_unavailable", "Too many apps are registered with this server.", 503)
        db.execute("INSERT INTO oauth_clients (id, name, redirect_uris, auth_method, secret_hash) VALUES (%s, %s, %s, %s, %s)",
                   (client_id, name, Jsonb(uris), method, secret_hash))
    result = {"client_id": client_id, "client_id_issued_at": int(now().timestamp()), "client_name": name,
              "redirect_uris": uris, "token_endpoint_auth_method": method,
              "grant_types": ["authorization_code"], "response_types": ["code"], "scope": SCOPE}
    if secret is not None:
        result["client_secret"] = secret
        result["client_secret_expires_at"] = 0
    return result


def client(client_id) -> dict | None:
    if not isinstance(client_id, str) or len(client_id) > 100:
        return None
    with system_database() as db:
        return db.execute("SELECT * FROM oauth_clients WHERE id = %s", (client_id,)).fetchone()


def bind_redirect_uri(found: dict, redirect_uri) -> dict:
    """For an app registered without a redirect URI: its first one becomes its only one. The update
    only applies while the list is still empty, so two requests at once can't both pick one."""
    uri = checked_redirect_uri(redirect_uri)
    with system_database() as db:
        db.execute("UPDATE oauth_clients SET redirect_uris = %s WHERE id = %s AND redirect_uris = '[]'::jsonb",
                   (Jsonb([uri]), found["id"]))
        row = db.execute("SELECT * FROM oauth_clients WHERE id = %s", (found["id"],)).fetchone()
    return row


# --- the approval page -------------------------------------------------------------------------

def start_approval(params: dict) -> dict:
    """Checks an /oauth/authorize request and stores it. Errors here are shown on the page, never sent
    to a redirect URI, since that URI may not be the client's own yet."""
    found = client(params.get("client_id"))
    if found is None:
        raise OAuthError("invalid_client", "This app isn't registered with Mula. Remove it and add it again.")
    redirect_uri = params.get("redirect_uri")
    if not found["redirect_uris"]:
        found = bind_redirect_uri(found, redirect_uri)
    if redirect_uri not in found["redirect_uris"]:
        raise OAuthError("invalid_request", "The app sent a redirect address it didn't register.")
    if params.get("response_type") != "code":
        raise OAuthError("unsupported_response_type", "Only response_type=code is supported.")
    challenge = params.get("code_challenge", "")
    if params.get("code_challenge_method") != "S256" or not CHALLENGE.fullmatch(challenge):
        raise OAuthError("invalid_request", "The app must use PKCE with S256.")
    # A connector added with a project's address may only be approved for that project.
    project_id = resource_project(params.get("resource"))
    state = params.get("state")
    if state is not None and len(state) > MAX_STATE_CHARS:
        raise OAuthError("invalid_request", "The app's state value is too long.")
    approval_id = secrets.token_urlsafe(32)
    with system_database() as db:
        db.execute("DELETE FROM oauth_authorizations WHERE expires_at < now() - interval '1 day'")
        db.execute("""INSERT INTO oauth_authorizations (id, client_id, redirect_uri, state, code_challenge, project_id, expires_at)
                      VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                   (approval_id, found["id"], redirect_uri, state, challenge, project_id,
                    now() + timedelta(minutes=APPROVAL_MINUTES)))
    return {"id": approval_id, "client_name": found["name"], "return_host": return_host(redirect_uri)}


def return_host(redirect_uri: str) -> str:
    """Where the browser goes after Allow, shown on the page so the person can tell which app it is."""
    parts = urlsplit(redirect_uri)
    if parts.hostname:
        return parts.hostname
    return parts.scheme + ":"


def pending(approval_id) -> dict:
    """An approval still waiting for the person, with its app's name."""
    if not isinstance(approval_id, str) or len(approval_id) > 100:
        raise OAuthError("invalid_request", "This sign-in link has expired. Start again from your app.")
    with system_database() as db:
        row = db.execute("""SELECT a.*, c.name AS client_name FROM oauth_authorizations a JOIN oauth_clients c ON c.id = a.client_id
                            WHERE a.id = %s AND a.code_hash IS NULL AND a.expires_at > now()""", (approval_id,)).fetchone()
    if row is None:
        raise OAuthError("invalid_request", "This sign-in link has expired. Start again from your app.")
    return row


def already_approved(approval_id) -> bool:
    """True when this approval was already granted: the page's Allow arrived twice (a double click, or
    pressed again while the browser was leaving), and the first one went through."""
    if not isinstance(approval_id, str) or len(approval_id) > 100:
        return False
    with system_database() as db:
        row = db.execute("SELECT 1 FROM oauth_authorizations WHERE id = %s AND code_hash IS NOT NULL", (approval_id,)).fetchone()
    return row is not None


def signed_in(approval_id: str, account_id: str) -> None:
    with system_database() as db:
        db.execute("UPDATE oauth_authorizations SET account_id = %s WHERE id = %s AND code_hash IS NULL", (account_id, approval_id))


def with_query(uri: str, values: dict) -> str:
    """`uri` with `values` added to its query, keeping what it already had."""
    parts = urlsplit(uri)
    extra = urlencode({key: value for key, value in values.items() if value is not None})
    query = extra
    if parts.query:
        query = parts.query + "&" + extra
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, ""))


def approve(approval: dict, project_id: str) -> str:
    """Issues the one-time code for the chosen project; returns where to send the browser."""
    code = secrets.token_urlsafe(32)
    with system_database() as db:
        updated = db.execute("""UPDATE oauth_authorizations SET project_id = %s, code_hash = %s, expires_at = %s
                                WHERE id = %s AND code_hash IS NULL AND account_id = %s RETURNING id""",
                             (project_id, digest(code), now() + timedelta(minutes=CODE_MINUTES), approval["id"],
                              approval["account_id"])).fetchone()
    if updated is None:
        raise OAuthError("invalid_request", "This sign-in link has expired. Start again from your app.")
    return with_query(approval["redirect_uri"], {"code": code, "state": approval["state"], "iss": base_url()})


def deny(approval: dict) -> str:
    with system_database() as db:
        db.execute("DELETE FROM oauth_authorizations WHERE id = %s", (approval["id"],))
    return with_query(approval["redirect_uri"], {"error": "access_denied", "state": approval["state"], "iss": base_url()})


# --- the token endpoint ------------------------------------------------------------------------

def authenticated_client(form: dict, authorization: str | None) -> dict:
    """The client making a token request, checked the way it registered (RFC 6749 section 2.3)."""
    client_id = form.get("client_id")
    secret = form.get("client_secret")
    if authorization and authorization.startswith("Basic "):
        try:
            decoded = base64.b64decode(authorization[6:], validate=True).decode("utf-8")
        except (ValueError, UnicodeDecodeError) as error:
            raise OAuthError("invalid_client", "The client credentials can't be read.", 401) from error
        client_id, _, secret = decoded.partition(":")
    found = client(client_id)
    if found is None:
        raise OAuthError("invalid_client", "This app isn't registered with Mula.", 401)
    if found["auth_method"] == "none":
        return found
    if not secret or not hmac.compare_digest(digest(secret), found["secret_hash"]):
        raise OAuthError("invalid_client", "The client secret is wrong.", 401)
    return found


def pkce_matches(verifier, challenge: str) -> bool:
    if not isinstance(verifier, str) or not VERIFIER.fullmatch(verifier):
        return False
    computed = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
    return hmac.compare_digest(computed, challenge)


def exchange_code(form: dict, authorization: str | None) -> dict:
    """grant_type=authorization_code → an agent key for the approved project."""
    if form.get("grant_type") != "authorization_code":
        raise OAuthError("unsupported_grant_type", "Only authorization_code is supported.")
    found = authenticated_client(form, authorization)
    code = form.get("code")
    if not isinstance(code, str) or len(code) > 100:
        raise OAuthError("invalid_grant", "That code isn't valid.")
    with system_database() as db:
        # Marked used in the same statement that finds it, so a code can never be spent twice.
        row = db.execute("""UPDATE oauth_authorizations SET used_at = now()
                            WHERE code_hash = %s AND used_at IS NULL AND expires_at > now()
                            RETURNING client_id, redirect_uri, code_challenge, account_id, project_id""",
                         (digest(code),)).fetchone()
    if row is None or row["client_id"] != found["id"]:
        raise OAuthError("invalid_grant", "That code isn't valid, has expired or was already used.")
    if form.get("redirect_uri") != row["redirect_uri"]:
        raise OAuthError("invalid_grant", "The redirect URI doesn't match the one the code was issued for.")
    if not pkce_matches(form.get("code_verifier"), row["code_challenge"]):
        raise OAuthError("invalid_grant", "The PKCE verifier doesn't match.")
    # The code checks out: the key is made as the account that approved it (its links, its keys).
    act_as(row["account_id"])
    try:
        _, secret = keys.create_agent_key(row["account_id"], row["project_id"], found["name"])
    except HTTPException as error:
        # Ten agents already connected to this project (keys.create_agent_key).
        raise OAuthError("invalid_grant", str(error.detail)) from error
    return {"access_token": secret, "token_type": "Bearer", "scope": SCOPE}
