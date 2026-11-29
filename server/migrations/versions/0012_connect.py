"""Mula Connect: teammates' own computers run their Claude Code turns on a synced copy of the files.

Revision ID: 0012_connect
Revises: 0011_project_teammates
Create Date: 2026-11-28

- `connect_keys`: device keys a person makes in Settings for the Mula Connect helper on one of their
  computers. Only a SHA-256 hash is stored; a revoked key stays as a row with `revoked_at` set.
- `project_leases`: while a turn may change a project's files, its project is leased to that turn's
  job, so two computers never change the files at once. A lease that isn't renewed expires.
- `projects.connect_enabled`: the owner's switch. On, every Claude Code turn in the project runs on
  the sender's own computer through their helper; off, on the Mula server as before.
"""
from alembic import op

revision = "0012_connect"
down_revision = "0011_project_teammates"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE connect_keys (
            id TEXT PRIMARY KEY,
            account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
            key_hash TEXT NOT NULL UNIQUE,
            label TEXT NOT NULL,
            created TIMESTAMPTZ NOT NULL DEFAULT now(),
            last_used TIMESTAMPTZ,
            revoked_at TIMESTAMPTZ
        )
    """)
    op.execute("CREATE INDEX connect_keys_account ON connect_keys(account_id)")
    op.execute("""
        CREATE TABLE project_leases (
            project_id TEXT PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
            account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
            job_id TEXT NOT NULL,
            expires_at TIMESTAMPTZ NOT NULL
        )
    """)
    op.execute("ALTER TABLE projects ADD COLUMN connect_enabled BOOLEAN NOT NULL DEFAULT false")


def downgrade() -> None:
    op.execute("ALTER TABLE projects DROP COLUMN connect_enabled")
    op.execute("DROP TABLE project_leases")
    op.execute("DROP TABLE connect_keys")
