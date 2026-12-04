"""Device keys: what lets the Mula Connect helper on one of your computers act as you.

You make a key in Settings and give it to the helper on that computer (in its environment, never
on its command line). The key is shown once; only its SHA-256 hash is stored, as for client keys
(features/acp). A key acts as its account for the helper's routes only (features/connect/routes.py):
picking up that person's turns and syncing the files of projects they are on. It never signs
anyone in to the web app. Every project request still checks membership, so a teammate who is
removed from a project loses it on their helper at once too.

Agent keys (`purpose = 'agent'`, migration 0013) live in the same table. A person makes one with one
click on a project's Workspaces page, for a coding agent (Claude Code, Codex…). It opens only the
workspace MCP server, only for that project, and never the helper's routes. They are listed and
revoked on that page, not in Settings.
"""
import hashlib
import hmac
import secrets
from uuid import uuid4

from fastapi import HTTPException

from ...common.database import database, system_database
from . import linking

KEY_PREFIX = "mula_connect_"
AGENT_KEY_PREFIX = "mula_agent_"
COMPUTER = "computer"
AGENT = "agent"
# Computers one person may connect at once; revoke one to add another.
MAX_ACTIVE_KEYS = 10
# Coding agents one person may connect to one project at once.
MAX_AGENT_KEYS = 10
LABEL_LIMIT = 60


def key_hash(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def public_key(row) -> dict:
    """A key as Settings shows it: never the key itself, nor its hash."""
    result = {"id": row["id"], "label": row["label"], "created": row["created"].isoformat(), "last_used": None, "revoked_at": None}
    if row["last_used"] is not None:
        result["last_used"] = row["last_used"].isoformat()
    if row["revoked_at"] is not None:
        result["revoked_at"] = row["revoked_at"].isoformat()
    return result


def clean_label(label: str) -> str:
    label = " ".join(label.split())
    if not label:
        raise HTTPException(422, "Name the key after the computer it's for, for example \"Sari's laptop\".")
    if len(label) > LABEL_LIMIT:
        raise HTTPException(422, f"Keep the name to {LABEL_LIMIT} characters.")
    return label


def list_keys(account_id: str) -> list[dict]:
    """The person's computer keys (Settings). Agent keys are listed on each project's page."""
    with database() as db:
        rows = db.execute("SELECT * FROM connect_keys WHERE account_id = %s AND purpose = %s ORDER BY created DESC, id",
                          (account_id, COMPUTER)).fetchall()
    return [public_key(row) for row in rows]


def insert_key(account_id: str, label: str, purpose: str, project_id: str | None, limit: int, full: str,
               agent: str | None = None) -> tuple[dict, str]:
    """Stores a new key's hash, unless the person already has `limit` active keys of this kind
    (for this project, for an agent key). Returns (what the page shows, the key, shown this once)."""
    prefix = KEY_PREFIX
    if purpose == AGENT:
        prefix = AGENT_KEY_PREFIX
    key = prefix + secrets.token_urlsafe(32)
    with database() as db:
        # Serialise per account, so two tabs can't both pass the limit.
        db.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"connect_keys:{account_id}",))
        active = db.execute("""SELECT count(*) AS active FROM connect_keys WHERE account_id = %s AND revoked_at IS NULL
                               AND purpose = %s AND project_id IS NOT DISTINCT FROM %s""",
                            (account_id, purpose, project_id)).fetchone()["active"]
        if active >= limit:
            raise HTTPException(409, full)
        row = db.execute("""INSERT INTO connect_keys (id, account_id, key_hash, label, purpose, project_id, agent)
                            VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING *""",
                         (str(uuid4()), account_id, key_hash(key), label, purpose, project_id, agent)).fetchone()
    return public_key(row), key


def create_key(account_id: str, label: str) -> tuple[dict, str]:
    """A new computer key for the Mula Connect helper."""
    return insert_key(account_id, clean_label(label), COMPUTER, None, MAX_ACTIVE_KEYS,
                      f"You already have {MAX_ACTIVE_KEYS} connected computers. Revoke one first.")


def revoke_row(where: str, values: tuple) -> dict:
    with database() as db:
        row = db.execute(f"SELECT * FROM connect_keys WHERE {where} FOR UPDATE", values).fetchone()
        if row is None:
            raise HTTPException(404, "This key was not found.")
        if row["revoked_at"] is None:
            row = db.execute("UPDATE connect_keys SET revoked_at = now() WHERE id = %s RETURNING *", (row["id"],)).fetchone()
    return public_key(row)


def revoke_key(account_id: str, key_id: str) -> dict:
    return revoke_row("id = %s AND account_id = %s AND purpose = 'computer'", (key_id, account_id))


# --- agent keys (one project's workspace MCP server) ---------------------------------------------

def list_agent_keys(account_id: str, project_id: str) -> list[dict]:
    """This person's active coding-agent connections to this project."""
    with database() as db:
        rows = db.execute("""SELECT * FROM connect_keys WHERE account_id = %s AND project_id = %s AND purpose = %s
                             AND revoked_at IS NULL ORDER BY created DESC, id""", (account_id, project_id, AGENT)).fetchall()
    return [public_key(row) for row in rows]


def create_agent_key(account_id: str, project_id: str, label: str) -> tuple[dict, str]:
    """A connection for an MCP client. One for Claude or ChatGPT (from the app's name) is refused until
    that agent is linked to the account (linking.py), and remembers its agent so its tools stop if the
    link is removed. Any other app's key needs no particular agent."""
    label = clean_label(label)
    agent = linking.agent_for_client(label)
    if agent is not None and not linking.is_linked(account_id, agent):
        raise HTTPException(409, linking.not_linked_reason(agent))
    return insert_key(account_id, label, AGENT, project_id, MAX_AGENT_KEYS,
                      f"You already have {MAX_AGENT_KEYS} coding agents connected to this project. Disconnect one first.", agent)


def revoke_agent_key(account_id: str, project_id: str, key_id: str) -> dict:
    return revoke_row("id = %s AND account_id = %s AND project_id = %s AND purpose = 'agent'", (key_id, account_id, project_id))


def resolve_key(authorization: str | None, allow_agent: bool = False) -> dict:
    """The account a key acts as, from an `Authorization: Bearer <key>` header. Agent keys count only
    where `allow_agent` (the workspace MCP server); `project_id` is then the one project they open.
    Every failure is the same 401, so a caller learns nothing about which keys exist."""
    refused = HTTPException(401, "This Mula Connect key isn't valid. Make a new one in Settings.")
    prefixes = (KEY_PREFIX,)
    if allow_agent:
        refused = HTTPException(401, "This Mula key isn't valid. Connect the agent again from the project's Workspaces page.")
        prefixes = (KEY_PREFIX, AGENT_KEY_PREFIX)
    if not authorization or len(authorization) > 200:
        raise refused
    scheme, _, key = authorization.partition(" ")
    if scheme != "Bearer" or not key.startswith(prefixes):
        raise refused
    digest = key_hash(key)
    with system_database() as db:
        row = db.execute("""SELECT k.id, k.key_hash, k.revoked_at, k.purpose, k.project_id, k.agent, a.id AS account_id, a.username
                            FROM connect_keys k JOIN accounts a ON a.id = k.account_id WHERE k.key_hash = %s""", (digest,)).fetchone()
        # The lookup is by hash; compare again in constant time so timing never confirms a near miss.
        if row is None or not hmac.compare_digest(row["key_hash"], digest) or row["revoked_at"] is not None:
            raise refused
        if row["purpose"] == AGENT and not allow_agent:
            raise refused
        db.execute("UPDATE connect_keys SET last_used = now() WHERE id = %s", (row["id"],))
    return {"key_id": row["id"], "id": row["account_id"], "username": row["username"], "purpose": row["purpose"],
            "project_id": row["project_id"], "agent": row["agent"]}
