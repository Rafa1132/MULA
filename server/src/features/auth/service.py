"""Local accounts, opaque sessions and the visible chat history of each project's conversations.

Passwords live in `account_credentials`, which only the system login reads (sign-up and
sign-in); `accounts` holds the id, username and settings any signed-in account may see.

The tables (`accounts`, `account_credentials`, `sessions`, `messages`, `login_failures`) are defined by the Alembic
revisions under server/migrations; `database()` is the shared PostgreSQL transaction every
feature uses (see common/database.py).
"""
import hashlib
import hmac
import secrets
import time
from uuid import uuid4

from ..workspaces import service as workspaces
from ...common import database as db_access
from ...common.database import Jsonb, UniqueViolation, database, system_database  # noqa: F401  (database is shared through this module)

from fastapi import Cookie, HTTPException
from fastapi.concurrency import run_in_threadpool

COOKIE = "mula_session"
SESSION_SECONDS = 7 * 24 * 60 * 60


def password_hash(password, salt):
    return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def create_account(username, password):
    salt = secrets.token_hex(16)
    digest = password_hash(password, salt)
    account_id = str(uuid4())
    try:
        with system_database() as db:
            db.execute("INSERT INTO accounts (id, username, conversation_id) VALUES (%s, %s, %s)",
                       (account_id, username, str(uuid4())))
            db.execute("INSERT INTO account_credentials (account_id, salt, password_hash) VALUES (%s, %s, %s)",
                       (account_id, salt, digest))
            # The account's own workspace, in the same transaction; projects are added from it.
            workspaces.create_workspace(db, account_id)
    except UniqueViolation as error:
        raise HTTPException(409, "That username is already taken.") from error
    return authenticate(username, password)


def authenticate(username, password):
    account = verify_password(username, password)
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    with system_database() as db:
        db.execute("DELETE FROM sessions WHERE expires <= %s", (now,))
        db.execute("INSERT INTO sessions (token_hash, account_id, expires) VALUES (%s, %s, %s)",
                   (token_hash(token), account["id"], now + SESSION_SECONDS))
    return token, public_account(account)


def verify_password(username, password):
    """The account row for a correct username and password, without signing anyone in (the web app's
    sign-in, and the coding-agent approval page in features/workspace_mcp). Five failures for one
    username lock it for 15 minutes, whichever page they came from."""
    now = int(time.time())
    with system_database() as db:
        db.execute("DELETE FROM login_failures WHERE occurred < %s", (now - 900,))
        attempts = db.execute("SELECT count(*) AS attempts FROM login_failures WHERE username = %s", (username,)).fetchone()["attempts"]
        if attempts >= 5:
            raise HTTPException(429, "Too many attempts. Try again in 15 minutes.")
        account = db.execute("""SELECT a.*, c.salt, c.password_hash FROM accounts a
                                JOIN account_credentials c ON c.account_id = a.id WHERE a.username = %s""",
                             (username,)).fetchone()
    salt = "00" * 16
    expected = "00" * 64
    if account:
        salt = account["salt"]
        expected = account["password_hash"]
    valid = hmac.compare_digest(password_hash(password, salt), expected)
    if not valid or account is None:
        with system_database() as db:
            db.execute("INSERT INTO login_failures (username, occurred) VALUES (%s, %s)", (username, now))
        raise HTTPException(401, "Incorrect username or password.")
    with system_database() as db:
        db.execute("DELETE FROM login_failures WHERE username = %s", (username,))
    return account


def public_account(account):
    return {"id": account["id"], "username": account["username"], "conversation_id": account["conversation_id"]}


def account_for_session(mula_session: str | None) -> dict:
    """The signed-in account for a session cookie; 401 when there is none. The lookup runs before
    anyone is known, so it uses the system login."""
    if not mula_session or len(mula_session) > 128:
        raise HTTPException(401, "Please sign in.")
    with system_database() as db:
        account = db.execute('''SELECT accounts.* FROM accounts JOIN sessions
            ON accounts.id = sessions.account_id WHERE sessions.token_hash = %s AND sessions.expires > %s''',
            (token_hash(mula_session), int(time.time()))).fetchone()
    if account is None:
        raise HTTPException(401, "Please sign in.")
    return public_account(account)


async def current_account(mula_session: str | None = Cookie(default=None)):
    """The dependency every signed-in route uses. It is async on purpose: the account it acts as
    (common/database.py, `act_as`) must be set on the request's own context to reach the route,
    and a plain `def` dependency runs on a copy that is thrown away. The lookup itself is blocking
    database work, so it runs in a worker thread."""
    account = await run_in_threadpool(account_for_session, mula_session)
    db_access.act_as(account["id"])
    return account


def logout(token):
    if token and len(token) <= 128:
        with system_database() as db:
            db.execute("DELETE FROM sessions WHERE token_hash = %s", (token_hash(token),))


# The visible history of a project's conversations: the Operator's, and each agent's direct chat.
def add_message(project_id, role, text, note=None, agent_id="operator", chat_id=None, author_account_id=None):
    """`chat_id` names the chat (features/chats) the message belongs to; most messages have none.
    `author_account_id` is who sent a user message in a shared chat (features/workspaces/members)."""
    with database() as db:
        row = db.execute("""INSERT INTO messages (project_id, role, text, note, agent_id, chat_id, author_account_id)
                            VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                         (project_id, role, text, note, agent_id, chat_id, author_account_id)).fetchone()
        return row["id"]


def save_reply(message_id, text, note, blocks=None):
    """`blocks` is a Claude Code reply's saved activity (features/claude_code/blocks.py); other
    replies leave it unset."""
    with database() as db:
        if blocks is None:
            db.execute("UPDATE messages SET text = %s, note = %s WHERE id = %s", (text, note, message_id))
        else:
            db.execute("UPDATE messages SET text = %s, note = %s, blocks = %s WHERE id = %s", (text, note, Jsonb(blocks), message_id))


def history(project_id, agent_id="operator"):
    with database() as db:
        rows = db.execute("SELECT id, role, text, note FROM messages WHERE project_id = %s AND agent_id = %s ORDER BY id", (project_id, agent_id)).fetchall()
    return [dict(row) for row in rows]


def history_for_chat(chat_id):
    """One chat's messages, oldest first, with `author` (the sender's username, or None for replies and
    older messages). The caller has already checked the chat is the project's."""
    with database() as db:
        rows = db.execute("""SELECT m.id, m.role, m.text, m.note, m.blocks, a.username AS author FROM messages m
                             LEFT JOIN accounts a ON a.id = m.author_account_id
                             WHERE m.chat_id = %s ORDER BY m.id""", (chat_id,)).fetchall()
    return [dict(row) for row in rows]
