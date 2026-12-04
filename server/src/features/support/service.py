"""Customer conversations, handoff tickets and the owner's inbox.

Channel-agnostic: a channel (features/channels/whatsapp) records inbound messages here and gives
this module a way to send. Tables `support_conversations`, `support_messages` and `support_tickets`
are defined in server/migrations.

No AI answers customers. Every inbound message is untrusted text from the public: it is stored,
and a conversation without an open ticket gets one, so the owner sees it in the inbox and replies
by hand. STOP and START are still handled automatically.

Processing runs in a background task after the webhook answered. Messages of one conversation are
handled one at a time, in order, by an in-process lock: the API runs as one process (one uvicorn
worker); with several workers this would need a database lock instead.
"""
import asyncio
import logging
import time
import uuid
from uuid import uuid4

from fastapi import HTTPException

from ..auth import accounts

logger = logging.getLogger(__name__)

# Meta's customer service window: free-form messages only within 24 hours of the customer's last one.
WINDOW_SECONDS = 24 * 60 * 60
INBOX_MESSAGES = 200
# The longest reply the owner can send from the inbox.
REPLY_MAX = 1500
STOP_WORDS = {"stop", "unsubscribe", "stop all", "berhenti", "cancel"}
START_WORDS = {"start", "unstop", "mulai"}

OPT_IN_REPLY = "You're subscribed again. How can we help?"
NEW_MESSAGE_REASON = "A customer wrote."
UNSUPPORTED_NOTE = "(The customer sent something other than text; open it in WhatsApp.)"

# Senders a channel can send with; registered by each channel module (see channels/whatsapp/routes.py).
SENDERS = {}
_locks: dict[str, asyncio.Lock] = {}


class OutsideWindow(Exception):
    """A free-form message outside the 24-hour customer service window."""


def now() -> int:
    return int(time.time())


def require_id(value: str, what: str) -> str:
    try:
        return uuid.UUID(value).hex
    except (ValueError, AttributeError, TypeError) as error:
        raise HTTPException(404, f"That {what} isn't in this inbox.") from error


# --- Recording -------------------------------------------------------------------------------

def record_inbound(project_id: str, channel: str, contact: str, contact_name: str, external_id: str, body: str,
                   sent_at: int | None, supported: bool = True):
    """Store one inbound message. Returns (conversation_id, message_id), or None when this external
    id was already stored: the duplicate check that makes a retried webhook harmless."""
    received = now()
    # The window starts at the customer's message, but never in the future (a skewed clock).
    inbound_at = received
    if isinstance(sent_at, int) and 0 < sent_at < received:
        inbound_at = sent_at
    status = "received"
    if not supported:
        status = "unsupported"
    with accounts.database() as db:
        conversation = db.execute("""INSERT INTO support_conversations (id, project_id, channel, contact, contact_name, last_inbound_at, created_at)
                                     VALUES (%s, %s, %s, %s, %s, %s, %s)
                                     ON CONFLICT (project_id, channel, contact) DO UPDATE SET
                                       contact_name = CASE WHEN excluded.contact_name <> '' THEN excluded.contact_name ELSE support_conversations.contact_name END
                                     RETURNING id""",
                                  (uuid4().hex, project_id, channel, contact, contact_name[:120], inbound_at, received)).fetchone()
        message = db.execute("""INSERT INTO support_messages (conversation_id, direction, author, body, external_id, status, created_at)
                                VALUES (%s, 'in', 'customer', %s, %s, %s, %s) ON CONFLICT (external_id) DO NOTHING RETURNING id""",
                             (conversation["id"], body[:4000], external_id, status, received)).fetchone()
        if message is None:
            return None
        db.execute("UPDATE support_conversations SET last_inbound_at = GREATEST(COALESCE(last_inbound_at, 0), %s) WHERE id = %s",
                   (inbound_at, conversation["id"]))
    return conversation["id"], message["id"]


DELIVERY = ("sent", "delivered", "read", "failed")


def record_status(project_id: str, external_id: str, status: str, error: str = "") -> bool:
    """A delivery update for one of this project's outgoing messages. Logged without the text."""
    if status not in DELIVERY:
        return False
    with accounts.database() as db:
        updated = db.execute("""UPDATE support_messages SET status = %s, error = %s, status_at = %s
                                WHERE external_id = %s AND direction = 'out'
                                  AND conversation_id IN (SELECT id FROM support_conversations WHERE project_id = %s)""",
                             (status, error[:300], now(), external_id, project_id)).rowcount
    known = "known"
    if not updated:
        known = "unknown"
    logger.info("support delivery %s for one message (%s)", status, known)
    return bool(updated)


def conversation_row(db, conversation_id: str):
    return db.execute("SELECT * FROM support_conversations WHERE id = %s", (conversation_id,)).fetchone()


def set_message_status(message_id: int, status: str) -> None:
    with accounts.database() as db:
        db.execute("UPDATE support_messages SET status = %s WHERE id = %s", (status, message_id))


def recent_messages(db, conversation_id: str, after_id: int, limit: int):
    rows = db.execute("""SELECT id, direction, author, body, status, error, created_at, status_at FROM support_messages
                         WHERE conversation_id = %s AND id > %s ORDER BY id DESC LIMIT %s""", (conversation_id, after_id, limit)).fetchall()
    return list(reversed(rows))


# --- Sending -----------------------------------------------------------------------------------

def in_window(conversation) -> bool:
    last = conversation["last_inbound_at"]
    return last is not None and now() - last < WINDOW_SECONDS


async def deliver(conversation, body: str, author: str, template: bool = False) -> dict:
    """Send on the conversation's channel and store the outgoing message with its delivery status.
    A free-form message outside the 24-hour window raises OutsideWindow and is never sent."""
    if not template and not in_window(conversation):
        raise OutsideWindow("The customer's last message is more than 24 hours old.")
    sender = SENDERS[conversation["channel"]]
    stored_body = body
    if template:
        stored_body = "(template message)"
    with accounts.database() as db:
        message = db.execute("""INSERT INTO support_messages (conversation_id, direction, author, body, status, created_at)
                                VALUES (%s, 'out', %s, %s, 'sending', %s) RETURNING id""",
                             (conversation["id"], author, stored_body, now())).fetchone()
    try:
        if template:
            external_id = await sender["template"](conversation["project_id"], conversation["contact"])
        else:
            external_id = await sender["text"](conversation["project_id"], conversation["contact"], body)
    except Exception as error:  # noqa: BLE001 - every failure is stored on the message and re-raised
        reason = getattr(error, "message", None) or getattr(error, "detail", None) or "The message couldn't be sent."
        with accounts.database() as db:
            db.execute("UPDATE support_messages SET status = 'failed', error = %s, status_at = %s WHERE id = %s", (str(reason)[:300], now(), message["id"]))
        raise
    with accounts.database() as db:
        db.execute("UPDATE support_messages SET status = 'sent', external_id = %s, status_at = %s WHERE id = %s", (external_id, now(), message["id"]))
    return {"id": message["id"], "status": "sent"}


# --- Tickets -----------------------------------------------------------------------------------

def open_ticket(conversation_id: str, reason: str, summary: str) -> dict:
    """Put the conversation in the owner's inbox: one open ticket per conversation, until the owner
    resolves it."""
    with accounts.database() as db:
        conversation = conversation_row(db, conversation_id)
        existing = db.execute("SELECT * FROM support_tickets WHERE conversation_id = %s AND status = 'open'", (conversation_id,)).fetchone()
        db.execute("UPDATE support_conversations SET mode = 'human' WHERE id = %s", (conversation_id,))
        if existing is not None:
            return dict(existing)
        ticket = db.execute("""INSERT INTO support_tickets (id, project_id, conversation_id, reason, summary, created_at)
                               VALUES (%s, %s, %s, %s, %s, %s) RETURNING *""",
                            (uuid4().hex, conversation["project_id"], conversation_id, reason.strip()[:500], summary.strip()[:2000], now())).fetchone()
    logger.info("support handoff ticket opened")
    return dict(ticket)


def customer_text(db, conversation_id: str, limit: int = 5) -> str:
    rows = db.execute("""SELECT body FROM support_messages WHERE conversation_id = %s AND author = 'customer'
                         ORDER BY id DESC LIMIT %s""", (conversation_id, limit)).fetchall()
    return "\n".join(row["body"] for row in reversed(rows))


# --- Inbound messages -------------------------------------------------------------------------

async def process(conversation_id: str, message_id: int) -> None:
    """Handle one stored inbound message. Runs as a background task; never raises."""
    lock = _locks.setdefault(conversation_id, asyncio.Lock())
    async with lock:
        try:
            await handle(conversation_id, message_id)
        except Exception:  # noqa: BLE001 - a background task has no caller to report to
            logger.exception("support: processing a message failed")


async def handle(conversation_id: str, message_id: int) -> None:
    with accounts.database() as db:
        conversation = conversation_row(db, conversation_id)
        message = db.execute("SELECT * FROM support_messages WHERE id = %s", (message_id,)).fetchone()
    word = message["body"].strip().strip(".!").lower()

    # 1. STOP and START. An opted-out customer is never messaged again until they opt back in.
    if word in STOP_WORDS:
        with accounts.database() as db:
            db.execute("UPDATE support_conversations SET opted_out = TRUE, opted_out_at = %s WHERE id = %s", (now(), conversation_id))
        set_message_status(message_id, "opted_out")
        return
    if conversation["opted_out"]:
        if word in START_WORDS:
            with accounts.database() as db:
                db.execute("UPDATE support_conversations SET opted_out = FALSE, opted_out_at = NULL WHERE id = %s", (conversation_id,))
                conversation = conversation_row(db, conversation_id)
            await deliver(conversation, OPT_IN_REPLY, "system")
        return

    # 2. Everything else waits for the owner. An open ticket already shows the conversation, so a
    # follow-up message only adds to it.
    if conversation["mode"] == "human":
        return
    summary = "Customer wrote:\n" + customer_text_safe(conversation_id)
    if message["status"] == "unsupported":
        summary += "\n" + UNSUPPORTED_NOTE
    open_ticket(conversation_id, NEW_MESSAGE_REASON, summary)


def customer_text_safe(conversation_id: str) -> str:
    with accounts.database() as db:
        return customer_text(db, conversation_id, 3)


# --- The owner's inbox -------------------------------------------------------------------------

def public_ticket(row, conversation) -> dict:
    return {"id": row["id"], "conversation_id": row["conversation_id"], "reason": row["reason"], "summary": row["summary"],
            "status": row["status"], "created_at": row["created_at"], "resolved_at": row["resolved_at"],
            "contact": conversation["contact"], "contact_name": conversation["contact_name"], "channel": conversation["channel"]}


def tickets(project_id: str, status: str = "open") -> list[dict]:
    if status not in ("open", "resolved"):
        raise HTTPException(422, "Show open or resolved tickets.")
    with accounts.database() as db:
        rows = db.execute("""SELECT t.*, c.contact, c.contact_name, c.channel FROM support_tickets t
                             JOIN support_conversations c ON c.id = t.conversation_id
                             WHERE t.project_id = %s AND t.status = %s ORDER BY t.created_at DESC LIMIT 200""", (project_id, status)).fetchall()
    return [public_ticket(row, row) for row in rows]


def project_conversation(db, project_id: str, conversation_id: str):
    conversation_id = require_id(conversation_id, "conversation")
    row = db.execute("SELECT * FROM support_conversations WHERE id = %s AND project_id = %s", (conversation_id, project_id)).fetchone()
    if row is None:
        raise HTTPException(404, "That conversation isn't in this inbox.")
    return row


def conversation(project_id: str, conversation_id: str) -> dict:
    with accounts.database() as db:
        row = project_conversation(db, project_id, conversation_id)
        messages = recent_messages(db, row["id"], 0, INBOX_MESSAGES)
        ticket_rows = db.execute("SELECT * FROM support_tickets WHERE conversation_id = %s ORDER BY created_at DESC", (row["id"],)).fetchall()
    return {
        "id": row["id"], "channel": row["channel"], "contact": row["contact"], "contact_name": row["contact_name"], "mode": row["mode"],
        "opted_out": row["opted_out"], "summary": row["summary"], "last_inbound_at": row["last_inbound_at"],
        "in_window": in_window(row), "window_ends_at": (row["last_inbound_at"] or 0) + WINDOW_SECONDS,
        "messages": [{"id": m["id"], "direction": m["direction"], "author": m["author"], "body": m["body"], "status": m["status"],
                      "error": m["error"], "created_at": m["created_at"]} for m in messages],
        "tickets": [public_ticket(t, row) for t in ticket_rows],
    }


async def owner_reply(project_id: str, conversation_id: str, text: str) -> dict:
    with accounts.database() as db:
        row = project_conversation(db, project_id, conversation_id)
    if row["opted_out"]:
        raise HTTPException(409, "This customer opted out (STOP). Mula won't message them until they write START.")
    try:
        await deliver(row, text.strip(), "owner")
    except OutsideWindow as error:
        raise HTTPException(409, "The customer's last message is more than 24 hours old, so WhatsApp only allows an approved template. "
                                 "Send the template, or wait for the customer to write again.") from error
    except HTTPException:
        raise
    except Exception as error:  # noqa: BLE001 - the channel's own error, already stored on the message
        raise HTTPException(502, getattr(error, "message", "The message couldn't be sent.")) from error
    return conversation(project_id, conversation_id)


async def owner_template(project_id: str, conversation_id: str) -> dict:
    with accounts.database() as db:
        row = project_conversation(db, project_id, conversation_id)
    if row["opted_out"]:
        raise HTTPException(409, "This customer opted out (STOP). Mula won't message them until they write START.")
    try:
        await deliver(row, "", "owner", template=True)
    except HTTPException:
        raise
    except Exception as error:  # noqa: BLE001
        raise HTTPException(502, getattr(error, "message", "The template couldn't be sent.")) from error
    return conversation(project_id, conversation_id)


def resolve(project_id: str, ticket_id: str) -> dict:
    """Close the ticket. The customer's next message opens a new one."""
    ticket_id = require_id(ticket_id, "ticket")
    with accounts.database() as db:
        row = db.execute("""UPDATE support_tickets SET status = 'resolved', resolved_at = %s
                            WHERE id = %s AND project_id = %s AND status = 'open' RETURNING conversation_id""",
                         (now(), ticket_id, project_id)).fetchone()
        if row is None:
            raise HTTPException(404, "That open ticket isn't in this inbox.")
        db.execute("UPDATE support_conversations SET mode = 'agent' WHERE id = %s", (row["conversation_id"],))
    return conversation(project_id, row["conversation_id"])
