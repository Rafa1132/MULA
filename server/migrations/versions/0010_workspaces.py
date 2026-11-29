"""Workspaces: teammate agents are renamed workspaces, and a workspace chat is a run or a build.

Revision ID: 0010_workspaces
Revises: 0009_teammates
Create Date: 2026-11-28

- `chats.agent` becomes `chats.workspace` (index `chats_agent` becomes `chats_workspace`).
- `library_agents` becomes `library_workspaces`.
- `chats.kind`: `run` (the chat runs the workspace's stages; `run_path` is its run folder) or
  `build` (the chat builds or edits the workspace with Mula's harness; `run_path` is its notes
  folder, icm/<workspace>/builds/<chat>/). General chats are `run` with no workspace.
"""
from alembic import op

revision = "0010_workspaces"
down_revision = "0009_teammates"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE chats RENAME COLUMN agent TO workspace")
    op.execute("ALTER INDEX chats_agent RENAME TO chats_workspace")
    op.execute("ALTER TABLE chats ADD COLUMN kind TEXT NOT NULL DEFAULT 'run' CHECK (kind IN ('run', 'build'))")
    op.execute("ALTER TABLE library_agents RENAME TO library_workspaces")


def downgrade() -> None:
    op.execute("ALTER TABLE library_workspaces RENAME TO library_agents")
    op.execute("ALTER TABLE chats DROP COLUMN kind")
    op.execute("ALTER INDEX chats_workspace RENAME TO chats_agent")
    op.execute("ALTER TABLE chats RENAME COLUMN workspace TO agent")
