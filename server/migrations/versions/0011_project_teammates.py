"""Project teammates: an editor role, and who wrote each message.

Revision ID: 0011_project_teammates
Revises: 0010_workspaces
Create Date: 2026-11-28

- `project_members.role` may also be `editor`: a teammate who may let Claude Code change the
  project (answer Allow / Deny, use file-changing modes). A `member` only reads and plans.
- `messages.author_account_id`: the account that sent a user message, so a shared chat can show
  who said what. NULL for replies and for messages from before teammates.
"""
from alembic import op

revision = "0011_project_teammates"
down_revision = "0010_workspaces"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE project_members DROP CONSTRAINT project_members_role_check")
    op.execute("ALTER TABLE project_members ADD CONSTRAINT project_members_role_check CHECK (role IN ('owner', 'editor', 'member'))")
    op.execute("ALTER TABLE messages ADD COLUMN author_account_id TEXT REFERENCES accounts(id) ON DELETE SET NULL")


def downgrade() -> None:
    op.execute("ALTER TABLE messages DROP COLUMN author_account_id")
    # Editors become members, the closest role that existed before.
    op.execute("UPDATE project_members SET role = 'member' WHERE role = 'editor'")
    op.execute("ALTER TABLE project_members DROP CONSTRAINT project_members_role_check")
    op.execute("ALTER TABLE project_members ADD CONSTRAINT project_members_role_check CHECK (role IN ('owner', 'member'))")
