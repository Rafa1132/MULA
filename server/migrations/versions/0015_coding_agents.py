"""Coding agents: each person picks who answers their messages in Mula Connect projects.

Revision ID: 0015_coding_agents
Revises: 0014_mcp_oauth
Create Date: 2026-11-29

- `accounts.coding_agent`: `claude` (Claude Code on their computer), `codex` (Codex with their
  ChatGPT login, on their computer), `local` (a model on their computer through Ollama) or
  `openrouter` (Qwen 3.8 on the server, on the server owner's OpenRouter key). NULL until chosen.
- `project_members.openrouter_allowed`: whether the project's owner lets this teammate use the
  owner's OpenRouter credit. The owner may always use it, whatever their row says.
"""
from alembic import op

revision = "0015_coding_agents"
down_revision = "0014_mcp_oauth"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""ALTER TABLE accounts ADD COLUMN coding_agent TEXT
                    CHECK (coding_agent IN ('claude', 'codex', 'local', 'openrouter'))""")
    op.execute("ALTER TABLE project_members ADD COLUMN openrouter_allowed BOOLEAN NOT NULL DEFAULT false")


def downgrade() -> None:
    op.execute("ALTER TABLE project_members DROP COLUMN openrouter_allowed")
    op.execute("ALTER TABLE accounts DROP COLUMN coding_agent")
