"""OAuth for the workspace MCP server, so apps that only take a URL (the Claude app's custom connectors,
claude.ai) can connect a person's agent with a "Sign in to Mula" page.

Revision ID: 0014_mcp_oauth
Revises: 0013_agent_keys
Create Date: 2026-11-29

- `oauth_clients`: apps that registered themselves (OAuth dynamic client registration). Public
  clients have no secret; others keep only its SHA-256 hash.
- `oauth_authorizations`: one approval in progress. It starts when the app sends the person to the
  sign-in page; signing in fills `account_id`, choosing a project and approving fills `project_id`
  and the one-time code's hash. The code works once, for minutes. The access token it buys is an
  agent key (connect_keys, purpose 'agent'), so it is listed and disconnected like any other.
"""
from alembic import op

revision = "0014_mcp_oauth"
down_revision = "0013_agent_keys"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE oauth_clients (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            redirect_uris JSONB NOT NULL,
            auth_method TEXT NOT NULL CHECK (auth_method IN ('none', 'client_secret_post', 'client_secret_basic')),
            secret_hash TEXT,
            created TIMESTAMPTZ NOT NULL DEFAULT now(),
            CHECK ((auth_method = 'none') = (secret_hash IS NULL))
        )
    """)
    op.execute("""
        CREATE TABLE oauth_authorizations (
            id TEXT PRIMARY KEY,
            client_id TEXT NOT NULL REFERENCES oauth_clients(id) ON DELETE CASCADE,
            redirect_uri TEXT NOT NULL,
            state TEXT,
            code_challenge TEXT NOT NULL,
            account_id TEXT REFERENCES accounts(id) ON DELETE CASCADE,
            project_id TEXT REFERENCES projects(id) ON DELETE CASCADE,
            code_hash TEXT UNIQUE,
            created TIMESTAMPTZ NOT NULL DEFAULT now(),
            expires_at TIMESTAMPTZ NOT NULL,
            used_at TIMESTAMPTZ
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE oauth_authorizations")
    op.execute("DROP TABLE oauth_clients")
