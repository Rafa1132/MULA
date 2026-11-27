"""A project's chats: the conversations listed on the Chats page.

A chat is created when its first message is sent (the page's "Start New Chat" is a draft until
then), and its title is that first message, shortened. The title comes from what the owner typed,
never from a model's output. Messages are saved by the Operator route with a `chat_id`
(features/operator/routes.py); this module only creates, lists and checks chats."""

from uuid import uuid4

from fastapi import HTTPException

from ...common.database import database
from ..auth import accounts

TITLE_CHARS = 60
DEFAULT_TITLE = "New chat"


def title_from(text: str) -> str:
    """The first message on one line, cut to TITLE_CHARS with an ellipsis when it was longer."""
    single_line = " ".join(text.split())
    if not single_line:
        return DEFAULT_TITLE
    if len(single_line) > TITLE_CHARS:
        return single_line[:TITLE_CHARS - 1].rstrip() + "…"
    return single_line


def create(project_id: str, title: str = DEFAULT_TITLE) -> str:
    chat_id = uuid4().hex
    with database() as db:
        db.execute("INSERT INTO chats (id, project_id, title) VALUES (%s, %s, %s)", (chat_id, project_id, title))
    return chat_id


def own_chat(project_id: str, chat_id: str) -> dict:
    """The chat, if it is this project's. Another project's chat is simply not found."""
    with database() as db:
        row = db.execute("SELECT id, title, created_at, updated_at FROM chats WHERE id = %s AND project_id = %s",
                         (chat_id, project_id)).fetchone()
    if row is None:
        raise HTTPException(404, "That chat wasn't found.")
    return dict(row)


def list_chats(project_id: str) -> list[dict]:
    """Newest activity first, with how many messages each holds."""
    with database() as db:
        rows = db.execute("""
            SELECT c.id, c.title, c.created_at, c.updated_at,
                   (SELECT count(*) FROM messages m WHERE m.chat_id = c.id) AS message_count
            FROM chats c WHERE c.project_id = %s ORDER BY c.updated_at DESC, c.created_at DESC
        """, (project_id,)).fetchall()
    return [dict(row) for row in rows]


def start_turn(project_id: str, chat_id: str | None, first_message: str) -> tuple[str, list[dict]]:
    """The chat a turn belongs to and its history so far. With no `chat_id` a new chat is created;
    otherwise the chat must be the project's (404 if not). Titles an untitled chat from its first
    message and marks the chat as active now."""
    if chat_id is None:
        chat_id = create(project_id)
    else:
        own_chat(project_id, chat_id)
    history = accounts.history_for_chat(chat_id)
    with database() as db:
        if not history:
            db.execute("UPDATE chats SET title = %s WHERE id = %s AND title = %s", (title_from(first_message), chat_id, DEFAULT_TITLE))
        db.execute("UPDATE chats SET updated_at = now() WHERE id = %s", (chat_id,))
    return chat_id, history


def messages(chat_id: str) -> list[dict]:
    return accounts.history_for_chat(chat_id)
