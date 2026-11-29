"""Teammate agents: chats that belong to an agent, and the personal agent inventory.

Revision ID: 0009_teammates
Revises: 0008_claude_sessions
Create Date: 2026-11-28

- `chats.agent`: the teammate agent (a skill folder name under the project's .claude/skills/) a chat
  works with. NULL is a general chat, listed under Chat in the left navigation.
- `chats.run_path`: the chat's run folder, relative to the project folder (icm/<agent>/<run>/).
  One chat with an agent is one run.
- `library_agents`: the agents an account saved to its inventory. The files live in
  <data>/library/<account id>/<name>/; `version` goes up on every save or upload.
"""
from alembic import op

revision = "0009_teammates"
down_revision = "0008_claude_sessions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE chats ADD COLUMN agent TEXT")
    op.execute("ALTER TABLE chats ADD COLUMN run_path TEXT")
    op.execute("CREATE INDEX chats_agent ON chats (project_id, agent, updated_at DESC)")
    op.execute("""
        CREATE TABLE library_agents (
            id TEXT PRIMARY KEY,
            account_id TEXT NOT NULL REFERENCES accounts(id),
            name TEXT NOT NULL,
            version INTEGER NOT NULL DEFAULT 1,
            description TEXT NOT NULL DEFAULT '',
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            UNIQUE (account_id, name)
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE library_agents")
    op.execute("DROP INDEX chats_agent")
    op.execute("ALTER TABLE chats DROP COLUMN run_path")
    op.execute("ALTER TABLE chats DROP COLUMN agent")
