"""Claude Code sessions in chats: the session id, the tool activity shown in a chat, and a
project's working folder.

Revision ID: 0008_claude_sessions
Revises: 0007_chats
Create Date: 2026-11-28

- `chats.claude_session_id`: the Claude Code session (a UUID Mula chooses before the first turn)
  that each turn of the chat resumes. NULL for chats made before this, which start a session on
  their next message.
- `messages.blocks`: the tool calls, tool results, permission decisions and command notices shown
  inside a message, normalized by features/claude_code/protocol.py, so a reloaded chat looks the
  same. NULL for ordinary messages.
- `projects.working_dir`: the folder an owner chose for the project's Claude Code chats. NULL means
  the project's private folder under Mula's workspace.
"""
from alembic import op

revision = "0008_claude_sessions"
down_revision = "0007_chats"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE chats ADD COLUMN claude_session_id TEXT")
    op.execute("ALTER TABLE messages ADD COLUMN blocks JSONB")
    op.execute("ALTER TABLE projects ADD COLUMN working_dir TEXT")


def downgrade() -> None:
    op.execute("ALTER TABLE projects DROP COLUMN working_dir")
    op.execute("ALTER TABLE messages DROP COLUMN blocks")
    op.execute("ALTER TABLE chats DROP COLUMN claude_session_id")
