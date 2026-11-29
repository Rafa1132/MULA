"""Coding-agent connections: keys locked to one project's workspace MCP server.

Revision ID: 0013_agent_keys
Revises: 0012_connect
Create Date: 2026-11-29

`connect_keys.purpose` tells the two kinds of key apart:
- `computer`: made in Settings for the Mula Connect helper; acts on the helper's routes and, with an
  X-Mula-Project header, on the workspace MCP server for any project its account is on.
- `agent`: made with one click on a project's Workspaces page for Claude Code, Codex or another MCP
  client. It opens only the workspace MCP server, and only for `project_id`, so a key copied out of an
  agent's config file can't reach the person's other projects or their computer's turns.
"""
from alembic import op

revision = "0013_agent_keys"
down_revision = "0012_connect"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""ALTER TABLE connect_keys
                    ADD COLUMN purpose TEXT NOT NULL DEFAULT 'computer' CHECK (purpose IN ('computer', 'agent')),
                    ADD COLUMN project_id TEXT REFERENCES projects(id) ON DELETE CASCADE""")
    op.execute("""ALTER TABLE connect_keys ADD CONSTRAINT connect_keys_agent_project
                    CHECK ((purpose = 'agent') = (project_id IS NOT NULL))""")


def downgrade() -> None:
    op.execute("DELETE FROM connect_keys WHERE purpose = 'agent'")
    op.execute("ALTER TABLE connect_keys DROP CONSTRAINT connect_keys_agent_project")
    op.execute("ALTER TABLE connect_keys DROP COLUMN project_id, DROP COLUMN purpose")
