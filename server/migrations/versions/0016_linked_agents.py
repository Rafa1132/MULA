"""Linked coding agents: each person adds their own Claude and ChatGPT login to their Mula account.

Revision ID: 0016_linked_agents
Revises: 0015_coding_agents
Create Date: 2026-11-29

- `linked_agents`: at most one Claude and one ChatGPT login per account (the primary key). Mula never
  sees the login itself: the person's Mula Connect helper reports a fingerprint of it, and the server
  stores only an HMAC of that fingerprint (`identity_hash`, connect/linking.py) and a masked label.
- `connect_keys.agent`: which agent an agent key (an MCP connection) belongs to, so its tools work only
  while that agent is linked. NULL for other apps (Cursor, VS Code…) and computer keys. Existing keys
  are filled in from their labels, with the same rule as connect/linking.agent_for_client.
"""
from alembic import op

revision = "0016_linked_agents"
down_revision = "0015_coding_agents"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE linked_agents (
            account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
            agent TEXT NOT NULL CHECK (agent IN ('claude', 'codex')),
            identity_hash TEXT NOT NULL,
            label TEXT NOT NULL,
            linked_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (account_id, agent)
        )
    """)
    op.execute("ALTER TABLE connect_keys ADD COLUMN agent TEXT CHECK (agent IN ('claude', 'codex'))")
    op.execute("""UPDATE connect_keys SET agent = 'claude'
                    WHERE purpose = 'agent' AND lower(label) LIKE '%claude%'""")
    op.execute("""UPDATE connect_keys SET agent = 'codex'
                    WHERE purpose = 'agent' AND agent IS NULL
                      AND (lower(label) LIKE '%chatgpt%' OR lower(label) LIKE '%openai%' OR lower(label) LIKE '%codex%')""")


def downgrade() -> None:
    op.execute("ALTER TABLE connect_keys DROP COLUMN agent")
    op.execute("DROP TABLE linked_agents")
