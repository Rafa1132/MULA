"""Linked coding agents: the Claude and ChatGPT logins a person added to their Mula account.

Nothing is linked by default. In Settings → Coding agents a person presses **Add** for Claude or
ChatGPT; Mula asks their Mula Connect helper which login that agent is signed in to on their computer
and remembers it. At most one of each per account (`linked_agents`, migration 0016).

A link is what lets an agent work for that person:
- **Chat turns** (jobs.precheck): a Claude or ChatGPT turn runs only while the helper's current login
  for that agent is the linked one.
- **The coding-agent picker** (agents.py): Claude and ChatGPT can be chosen only once linked.
- **MCP tools** (workspace_mcp/tools.py): a connection made for Claude (Claude Code, the Claude app)
  works only while Claude is linked, one for ChatGPT (Codex, ChatGPT) only while ChatGPT is; any other
  app needs at least one linked agent. Connections made before linking keep their keys and start
  working once the agent is linked.

Mula never sees the login itself. The helper reports a SHA-256 fingerprint of it and a masked label
(connect/identities.py); the server keeps only an HMAC of the fingerprint under MULA_SECRET_KEY (or a
per-install salt in local development), so the database holds nothing that can be matched to an email.
"""
import hashlib
import hmac
import os
from pathlib import Path
import re
import secrets
import tempfile

from fastapi import HTTPException

from ...common import config
from ...common.database import database
from ..memory import store

AGENTS = ("claude", "codex")
NAMES = {"claude": "Claude", "codex": "ChatGPT"}
FINGERPRINT = re.compile(r"[0-9a-f]{64}")
LABEL_LIMIT = 80
PROBLEM_LIMIT = 200
SALT_FILE = "linking.salt"
# What a helper reports when it can't see a login, in its own words; used when there is none.
NO_LOGIN = {
    "claude": "Claude Code isn't signed in on your computer. Run `claude auth login`, then press Add again.",
    "codex": "Codex isn't signed in with ChatGPT on your computer. Run `codex login`, then press Add again.",
}


def agent_for_client(name: str | None) -> str | None:
    """Which linked agent an MCP connection needs, from the app's name: Claude Code and the Claude app
    need Claude; Codex and ChatGPT need ChatGPT; any other app (Cursor, VS Code…) neither. The same rule
    fills in keys made before linking existed (migration 0016)."""
    text = (name or "").lower()
    if "claude" in text:
        return "claude"
    for word in ("chatgpt", "openai", "codex"):
        if word in text:
            return "codex"
    return None


def secret_key() -> bytes:
    """MULA_SECRET_KEY when it's set (it always is on a server), else a salt made once for this
    install, kept owner-only next to Mula's other data."""
    if config.MULA_SECRET_KEY:
        return bytes.fromhex(config.MULA_SECRET_KEY)
    path = Path(store.DATA_DIR) / SALT_FILE
    if path.is_symlink():
        raise HTTPException(409, "The linking salt must not be a symbolic link.")
    if not path.is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        handle, staging = tempfile.mkstemp(dir=path.parent, prefix=".salt-")
        try:
            with os.fdopen(handle, "w") as out:
                out.write(secrets.token_hex(32))
            os.chmod(staging, 0o600)
            os.replace(staging, path)
        except BaseException:
            Path(staging).unlink(missing_ok=True)
            raise
    return bytes.fromhex(path.read_text().strip())


def identity_hash(fingerprint: str) -> str:
    return hmac.new(secret_key(), fingerprint.encode("ascii"), hashlib.sha256).hexdigest()


def checked_report(report) -> dict:
    """A helper's report of its logins, kept only in a known shape: per agent either a fingerprint
    with a label, or a problem it can explain. Anything else is dropped."""
    checked = {}
    if not isinstance(report, dict):
        return checked
    for agent in AGENTS:
        entry = report.get(agent)
        if not isinstance(entry, dict):
            continue
        fingerprint = entry.get("fingerprint")
        label = entry.get("label")
        problem = entry.get("problem")
        if isinstance(fingerprint, str) and FINGERPRINT.fullmatch(fingerprint) and isinstance(label, str):
            checked[agent] = {"fingerprint": fingerprint, "label": " ".join(label.split())[:LABEL_LIMIT]}
        elif isinstance(problem, str) and problem.strip():
            checked[agent] = {"problem": " ".join(problem.split())[:PROBLEM_LIMIT]}
    return checked


def linked(account_id: str) -> dict[str, dict]:
    with database() as db:
        rows = db.execute("SELECT agent, identity_hash, label, linked_at FROM linked_agents WHERE account_id = %s",
                          (account_id,)).fetchall()
    return {row["agent"]: row for row in rows}


def is_linked(account_id: str, agent: str) -> bool:
    return agent in linked(account_id)


def view(account_id: str, online: bool) -> dict:
    """Settings → Coding agents: each agent, linked or not, and whether the helper is there to add one."""
    rows = linked(account_id)
    agents = []
    for agent in AGENTS:
        row = rows.get(agent)
        entry = {"id": agent, "name": NAMES[agent], "linked": row is not None, "login": None, "linked_at": None}
        if row is not None:
            entry["login"] = row["label"]
            entry["linked_at"] = row["linked_at"].isoformat()
        agents.append(entry)
    return {"agents": agents, "online": online}


def require_agent(agent: str) -> None:
    if agent not in AGENTS:
        raise HTTPException(404, "Mula links Claude and ChatGPT.")


def link(account_id: str, agent: str, online: bool, report: dict) -> None:
    """Links the login the person's helper last reported for `agent`. 409 with what to do when there's
    no helper, no login on it, or a link already (Remove it first: one of each per account)."""
    require_agent(agent)
    name = NAMES[agent]
    if is_linked(account_id, agent):
        raise HTTPException(409, f"{name} is already linked. Remove it first to link another {name} login.")
    if not online:
        raise HTTPException(409, f"Open Mula Connect on your computer first, so Mula can see which {name} login it's signed in to.")
    entry = report.get(agent)
    if entry is None:
        raise HTTPException(409, NO_LOGIN[agent])
    if "problem" in entry:
        raise HTTPException(409, entry["problem"])
    with database() as db:
        # ON CONFLICT: two presses at once link once.
        db.execute("""INSERT INTO linked_agents (account_id, agent, identity_hash, label) VALUES (%s, %s, %s, %s)
                      ON CONFLICT (account_id, agent) DO NOTHING""",
                   (account_id, agent, identity_hash(entry["fingerprint"]), entry["label"]))


def unlink(account_id: str, agent: str) -> None:
    require_agent(agent)
    with database() as db:
        removed = db.execute("DELETE FROM linked_agents WHERE account_id = %s AND agent = %s RETURNING agent",
                             (account_id, agent)).fetchone()
    if removed is None:
        raise HTTPException(404, f"{NAMES[agent]} isn't linked.")


def not_linked_reason(agent: str) -> str:
    return f"Add {NAMES[agent]} in Settings → Coding agents first."


def same_login_problem(account_id: str, agent: str, report: dict) -> str | None:
    """Why the helper can't run `agent` for this person now, or None: it must be linked, and the
    helper's current login must be the linked one."""
    name = NAMES[agent]
    row = linked(account_id).get(agent)
    if row is None:
        return not_linked_reason(agent)
    entry = report.get(agent)
    if entry is None or "fingerprint" not in entry:
        if entry is not None:
            return entry["problem"]
        return f"Mula Connect hasn't said which {name} login your computer uses yet. Update Mula Connect (git pull) and restart it."
    if not hmac.compare_digest(identity_hash(entry["fingerprint"]), row["identity_hash"]):
        return (f"Your computer is signed in to a different {name} account than the one linked to your Mula account. "
                f"Sign in with it, or change the link in Settings → Coding agents.")
    return None


def require_mcp_access(account_id: str, key_agent: str | None) -> None:
    """MCP tools for a connection: its own agent must be linked; a connection from any other app
    needs at least one linked agent. 403 says what to link."""
    rows = linked(account_id)
    if key_agent is not None:
        if key_agent not in rows:
            raise HTTPException(403, f"Link {NAMES[key_agent]} to your Mula account (Settings → Coding agents) to use these tools.")
        return
    if not rows:
        raise HTTPException(403, "Link Claude or ChatGPT to your Mula account (Settings → Coding agents) to use these tools.")
