"""Chats: many Operator conversations per project, listed on the Chats page.

Revision ID: 0007_chats
Revises: 0006_customer_service
Create Date: 2026-11-28

- `chats`: one row per conversation in a project (`title` is the first user message, shortened).
- `messages.chat_id`: which chat a message belongs to. Nullable on purpose: messages saved in the
  `hermes` chat mode, and every agent's direct chat, have no chat and are unaffected.
- Existing Operator history becomes one chat per project, so it appears as a card rather than
  vanishing from the page. No message is copied or changed except for its new `chat_id`.
"""
from alembic import op

revision = "0007_chats"
down_revision = "0006_customer_service"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE chats (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(id),
            title TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX chats_project ON chats (project_id, updated_at DESC)")
    op.execute("ALTER TABLE messages ADD COLUMN chat_id TEXT REFERENCES chats(id)")
    op.execute("CREATE INDEX messages_chat ON messages (chat_id, id)")
    # One chat per project that already has Operator messages, titled by its first user message.
    op.execute("""
        INSERT INTO chats (id, project_id, title)
        SELECT replace(gen_random_uuid()::text, '-', ''), p.project_id,
               COALESCE(NULLIF(left(regexp_replace(trim((
                   SELECT m.text FROM messages m
                   WHERE m.project_id = p.project_id AND m.agent_id = 'operator' AND m.role = 'user'
                   ORDER BY m.id LIMIT 1)), '\\s+', ' ', 'g'), 60), ''), 'Chat')
        FROM (SELECT DISTINCT project_id FROM messages WHERE agent_id = 'operator') p
    """)
    op.execute("""
        UPDATE messages SET chat_id = chats.id
        FROM chats
        WHERE messages.project_id = chats.project_id AND messages.agent_id = 'operator'
    """)


def downgrade() -> None:
    op.execute("DROP INDEX messages_chat")
    op.execute("ALTER TABLE messages DROP COLUMN chat_id")
    op.execute("DROP TABLE chats")
