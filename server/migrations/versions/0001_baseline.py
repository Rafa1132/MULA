"""The whole application schema in one revision: the 16 earlier revisions squashed.

Revision ID: 0001_baseline
Revises: (none)
Create Date: 2026-12-01

Mula's database starts fresh on a new server (the data so far was test data), so the history of
how the tables got here no longer has to run on any database. This revision creates the tables
exactly as `0001_initial` through `0016_linked_agents` left them; the old revisions, with their
data backfills, are in git history before this commit. The only intended difference is the
constraint names of `library_workspaces`, which kept their old `library_agents_*` names after
the table was renamed in 0010 and are named after the table here.

A database that was migrated with the old revisions still records `0016_linked_agents` in
`alembic_version`, which this folder no longer has, so `database.migrate()` refuses it with a
message. Recreate such a database (see server/README.md, "Database"); there is no upgrade path
from the old chain to this one.

Tables are created in foreign-key order. Column order follows the old tables, so a schema built
here and one built by the old chain compare equal column by column.
"""
from alembic import op

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None

# Reverse of the creation order, so each table is dropped before the tables it points at.
TABLES = (
    "linked_agents", "oauth_authorizations", "oauth_clients", "project_leases", "connect_keys",
    "library_workspaces", "support_tickets", "support_messages", "support_conversations",
    "whatsapp_connections", "support_settings", "knowledge_entries", "project_agents", "client_keys",
    "agent_links", "project_proposals", "assistant_tickets", "orchestrator_messages", "onboarding",
    "agent_requests", "agent_tickets", "forecast_runs", "agent_map_positions", "agent_settings",
    "messages", "chats", "project_members", "projects", "workspace_members", "workspaces",
    "login_failures", "sessions", "accounts",
)


def upgrade() -> None:
    create_accounts()
    create_workspaces_and_projects()
    create_conversations()
    create_agents()
    create_orchestrator()
    create_customer_service()
    create_connect()


def create_accounts() -> None:
    """Sign-in: accounts, their login sessions and failed logins (for rate limiting)."""
    op.execute("""
        CREATE TABLE accounts (
            id TEXT PRIMARY KEY,
            username TEXT UNIQUE NOT NULL,
            salt TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            conversation_id TEXT UNIQUE NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            -- Who answers this person's messages in Mula Connect projects; NULL until chosen.
            coding_agent TEXT CHECK (coding_agent IN ('claude', 'codex', 'local', 'openrouter'))
        )
    """)
    op.execute("""
        CREATE TABLE sessions (
            token_hash TEXT PRIMARY KEY,
            account_id TEXT NOT NULL REFERENCES accounts(id),
            expires BIGINT NOT NULL
        )
    """)
    op.execute("CREATE INDEX sessions_account ON sessions(account_id)")
    op.execute("""
        CREATE TABLE login_failures (
            username TEXT NOT NULL,
            occurred BIGINT NOT NULL
        )
    """)
    op.execute("CREATE INDEX login_failures_username ON login_failures(username)")


def create_workspaces_and_projects() -> None:
    """An account's home (workspace) and its projects, each one business with its own members."""
    op.execute("""
        CREATE TABLE workspaces (
            id TEXT PRIMARY KEY,
            owner_account_id TEXT NOT NULL REFERENCES accounts(id),
            name TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX workspaces_owner ON workspaces(owner_account_id)")
    op.execute("""
        CREATE TABLE workspace_members (
            workspace_id TEXT NOT NULL REFERENCES workspaces(id),
            account_id TEXT NOT NULL REFERENCES accounts(id),
            role TEXT NOT NULL CHECK (role IN ('owner', 'member')),
            PRIMARY KEY (workspace_id, account_id)
        )
    """)
    op.execute("""
        CREATE TABLE projects (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id),
            name TEXT,
            conversation_id TEXT UNIQUE NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            seq BIGINT GENERATED ALWAYS AS IDENTITY,
            archived_at TIMESTAMPTZ,
            description TEXT,
            working_dir TEXT,
            -- The owner's switch: on, Claude Code turns run on the sender's own computer.
            connect_enabled BOOLEAN NOT NULL DEFAULT false
        )
    """)
    op.execute("CREATE INDEX projects_workspace ON projects(workspace_id, seq)")
    op.execute("""
        CREATE TABLE project_members (
            project_id TEXT NOT NULL REFERENCES projects(id),
            account_id TEXT NOT NULL REFERENCES accounts(id),
            role TEXT NOT NULL CHECK (role IN ('owner', 'editor', 'member')),
            -- Whether the owner lets this teammate spend the owner's OpenRouter credit.
            openrouter_allowed BOOLEAN NOT NULL DEFAULT false,
            PRIMARY KEY (project_id, account_id)
        )
    """)
    op.execute("CREATE INDEX project_members_account ON project_members(account_id)")


def create_conversations() -> None:
    """A project's chats and their messages. A chat runs or builds an ICM workspace (`kind`)."""
    op.execute("""
        CREATE TABLE chats (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(id),
            title TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            claude_session_id TEXT,
            workspace TEXT,
            run_path TEXT,
            kind TEXT NOT NULL DEFAULT 'run' CHECK (kind IN ('run', 'build'))
        )
    """)
    op.execute("CREATE INDEX chats_project ON chats (project_id, updated_at DESC)")
    op.execute("CREATE INDEX chats_workspace ON chats (project_id, workspace, updated_at DESC)")
    op.execute("""
        CREATE TABLE messages (
            id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(id),
            role TEXT NOT NULL,
            text TEXT NOT NULL,
            note TEXT,
            agent_id TEXT NOT NULL DEFAULT 'operator',
            chat_id TEXT REFERENCES chats(id),
            blocks JSONB,
            author_account_id TEXT REFERENCES accounts(id) ON DELETE SET NULL
        )
    """)
    op.execute("CREATE INDEX messages_project_agent ON messages(project_id, agent_id, id)")
    op.execute("CREATE INDEX messages_chat ON messages (chat_id, id)")


def create_agents() -> None:
    """Agent settings, the map, forecasts, and agent-to-agent requests."""
    op.execute("""
        CREATE TABLE agent_settings (
            project_id TEXT NOT NULL REFERENCES projects(id),
            agent_id TEXT NOT NULL,
            prompt TEXT NOT NULL,
            data TEXT NOT NULL,
            tools JSONB NOT NULL,
            revision INTEGER NOT NULL,
            brain TEXT,
            delegation TEXT,
            runtime_toolsets JSONB NOT NULL DEFAULT '[]'::jsonb,
            PRIMARY KEY (project_id, agent_id)
        )
    """)
    op.execute("""
        CREATE TABLE agent_map_positions (
            project_id TEXT NOT NULL REFERENCES projects(id),
            agent_id TEXT NOT NULL,
            x DOUBLE PRECISION NOT NULL,
            y DOUBLE PRECISION NOT NULL,
            PRIMARY KEY (project_id, agent_id)
        )
    """)
    op.execute("""
        CREATE TABLE forecast_runs (
            seq BIGINT GENERATED ALWAYS AS IDENTITY,
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(id),
            report JSONB NOT NULL,
            explanation TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX forecast_runs_project ON forecast_runs(project_id, seq)")
    op.execute("""
        CREATE TABLE agent_tickets (
            token_hash TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(id),
            agent_id TEXT NOT NULL,
            attachment JSONB,
            message_id BIGINT,
            depth INTEGER NOT NULL,
            expires BIGINT NOT NULL,
            conversation_id TEXT
        )
    """)
    op.execute("CREATE INDEX agent_tickets_expires ON agent_tickets(expires)")
    # seq keeps requests created in the same second in the order they were made.
    op.execute("""
        CREATE TABLE agent_requests (
            seq BIGINT GENERATED ALWAYS AS IDENTITY,
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(id),
            from_agent TEXT NOT NULL,
            to_agent TEXT NOT NULL,
            question TEXT NOT NULL,
            attachment JSONB,
            ticket_hash TEXT NOT NULL,
            message_id BIGINT,
            status TEXT NOT NULL,
            answer TEXT,
            created BIGINT NOT NULL,
            approved_in_advance BOOLEAN NOT NULL DEFAULT FALSE,
            context_id TEXT,
            message JSONB,
            artifacts JSONB
        )
    """)
    op.execute("CREATE INDEX agent_requests_project ON agent_requests(project_id, created, seq)")
    op.execute("CREATE INDEX agent_requests_ticket ON agent_requests(ticket_hash)")
    op.execute("""
        CREATE TABLE agent_links (
            project_id TEXT NOT NULL REFERENCES projects(id),
            from_agent TEXT NOT NULL,
            to_agent TEXT NOT NULL,
            mode TEXT NOT NULL CHECK (mode IN ('ask', 'auto', 'off', 'none')),
            PRIMARY KEY (project_id, from_agent, to_agent),
            CHECK (from_agent <> to_agent)
        )
    """)
    op.execute("""
        CREATE TABLE client_keys (
            id TEXT PRIMARY KEY,
            account_id TEXT NOT NULL REFERENCES accounts(id),
            project_id TEXT NOT NULL REFERENCES projects(id),
            agent_id TEXT NOT NULL,
            key_hash TEXT NOT NULL UNIQUE,
            label TEXT NOT NULL,
            created BIGINT NOT NULL,
            last_used BIGINT,
            revoked_at BIGINT
        )
    """)
    op.execute("CREATE INDEX client_keys_project ON client_keys(project_id, agent_id, created)")
    op.execute("""
        CREATE TABLE project_agents (
            project_id TEXT NOT NULL REFERENCES projects(id),
            agent_id TEXT NOT NULL,
            added_at BIGINT NOT NULL,
            PRIMARY KEY (project_id, agent_id)
        )
    """)


def create_orchestrator() -> None:
    """The workspace assistant: onboarding, its chat, and the projects it proposes."""
    op.execute("""
        CREATE TABLE onboarding (
            account_id TEXT PRIMARY KEY REFERENCES accounts(id),
            step TEXT NOT NULL,
            personality JSONB,
            completed_at TIMESTAMPTZ,
            skipped_at TIMESTAMPTZ,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            assistant_name TEXT,
            welcome_heard_at TIMESTAMPTZ,
            assistant_tools JSONB NOT NULL DEFAULT '["project_create"]'::jsonb
        )
    """)
    op.execute("""
        CREATE TABLE orchestrator_messages (
            id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            account_id TEXT NOT NULL REFERENCES accounts(id),
            role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
            text TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX orchestrator_messages_account ON orchestrator_messages(account_id, id)")
    op.execute("""
        CREATE TABLE assistant_tickets (
            token_hash TEXT PRIMARY KEY,
            account_id TEXT NOT NULL REFERENCES accounts(id),
            expires BIGINT NOT NULL
        )
    """)
    op.execute("CREATE INDEX assistant_tickets_expires ON assistant_tickets(expires)")
    op.execute("""
        CREATE TABLE project_proposals (
            id TEXT PRIMARY KEY,
            account_id TEXT NOT NULL REFERENCES accounts(id),
            ticket_hash TEXT NOT NULL,
            message_id BIGINT REFERENCES orchestrator_messages(id),
            name TEXT NOT NULL,
            description TEXT,
            status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'created', 'declined')),
            project_id TEXT REFERENCES projects(id),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            decided_at TIMESTAMPTZ
        )
    """)
    op.execute("CREATE INDEX project_proposals_account ON project_proposals(account_id, created_at)")
    op.execute("CREATE INDEX project_proposals_ticket ON project_proposals(ticket_hash)")


def create_customer_service() -> None:
    """The Customer Service agent: knowledge base, WhatsApp channel, conversations and tickets."""
    op.execute("""
        CREATE TABLE knowledge_entries (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(id),
            kind TEXT NOT NULL CHECK (kind IN ('faq', 'product', 'hours', 'policy')),
            title TEXT NOT NULL,
            body TEXT NOT NULL,
            price TEXT NOT NULL DEFAULT '',
            created_at BIGINT NOT NULL,
            updated_at BIGINT NOT NULL,
            search tsvector GENERATED ALWAYS AS (to_tsvector('simple', title || ' ' || body || ' ' || price)) STORED
        )
    """)
    op.execute("CREATE INDEX knowledge_entries_project ON knowledge_entries (project_id, kind)")
    op.execute("CREATE INDEX knowledge_entries_search ON knowledge_entries USING GIN (search)")
    op.execute("""
        CREATE TABLE support_settings (
            project_id TEXT NOT NULL REFERENCES projects(id),
            agent_id TEXT NOT NULL,
            tone TEXT NOT NULL DEFAULT 'friendly' CHECK (tone IN ('friendly', 'professional', 'concise')),
            whatsapp_enabled BOOLEAN NOT NULL DEFAULT FALSE,
            allowlist_enabled BOOLEAN NOT NULL DEFAULT FALSE,
            allowlist JSONB NOT NULL DEFAULT '[]'::jsonb,
            PRIMARY KEY (project_id, agent_id)
        )
    """)
    # The three secrets are stored encrypted (BYTEA), never as plain text.
    op.execute("""
        CREATE TABLE whatsapp_connections (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL UNIQUE REFERENCES projects(id),
            phone_number_id TEXT NOT NULL UNIQUE,
            waba_id TEXT NOT NULL,
            access_token BYTEA NOT NULL,
            app_secret BYTEA NOT NULL,
            verify_token BYTEA NOT NULL,
            reopen_template TEXT NOT NULL DEFAULT '',
            reopen_language TEXT NOT NULL DEFAULT '',
            created_at BIGINT NOT NULL,
            verified_at BIGINT,
            last_event_at BIGINT
        )
    """)
    op.execute("""
        CREATE TABLE support_conversations (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(id),
            channel TEXT NOT NULL CHECK (channel IN ('whatsapp')),
            contact TEXT NOT NULL,
            contact_name TEXT NOT NULL DEFAULT '',
            mode TEXT NOT NULL DEFAULT 'agent' CHECK (mode IN ('agent', 'human')),
            opted_out BOOLEAN NOT NULL DEFAULT FALSE,
            opted_out_at BIGINT,
            last_inbound_at BIGINT,
            summary TEXT NOT NULL DEFAULT '',
            summarized_through BIGINT NOT NULL DEFAULT 0,
            created_at BIGINT NOT NULL,
            UNIQUE (project_id, channel, contact)
        )
    """)
    op.execute("""
        CREATE TABLE support_messages (
            id BIGSERIAL PRIMARY KEY,
            conversation_id TEXT NOT NULL REFERENCES support_conversations(id),
            direction TEXT NOT NULL CHECK (direction IN ('in', 'out')),
            author TEXT NOT NULL CHECK (author IN ('customer', 'agent', 'owner', 'system')),
            body TEXT NOT NULL,
            external_id TEXT UNIQUE,
            status TEXT NOT NULL,
            error TEXT NOT NULL DEFAULT '',
            created_at BIGINT NOT NULL,
            status_at BIGINT
        )
    """)
    op.execute("CREATE INDEX support_messages_conversation ON support_messages (conversation_id, id)")
    op.execute("""
        CREATE TABLE support_tickets (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(id),
            conversation_id TEXT NOT NULL REFERENCES support_conversations(id),
            reason TEXT NOT NULL,
            summary TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'resolved')),
            created_at BIGINT NOT NULL,
            resolved_at BIGINT
        )
    """)
    op.execute("CREATE INDEX support_tickets_project ON support_tickets (project_id, status, created_at)")


def create_connect() -> None:
    """Saved workspaces, Mula Connect, agent keys, MCP OAuth and linked Claude/ChatGPT logins.

    Keys, client secrets, one-time codes and login fingerprints are stored only as hashes."""
    op.execute("""
        CREATE TABLE library_workspaces (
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
    # purpose 'computer': a Mula Connect helper's key. 'agent': an MCP client's key, locked to one
    # project (and, for Claude Code or Codex, to that linked agent).
    op.execute("""
        CREATE TABLE connect_keys (
            id TEXT PRIMARY KEY,
            account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
            key_hash TEXT NOT NULL UNIQUE,
            label TEXT NOT NULL,
            created TIMESTAMPTZ NOT NULL DEFAULT now(),
            last_used TIMESTAMPTZ,
            revoked_at TIMESTAMPTZ,
            purpose TEXT NOT NULL DEFAULT 'computer' CHECK (purpose IN ('computer', 'agent')),
            project_id TEXT REFERENCES projects(id) ON DELETE CASCADE,
            agent TEXT CHECK (agent IN ('claude', 'codex')),
            CONSTRAINT connect_keys_agent_project CHECK ((purpose = 'agent') = (project_id IS NOT NULL))
        )
    """)
    op.execute("CREATE INDEX connect_keys_account ON connect_keys(account_id)")
    # While a turn may change a project's files, the project is leased to that turn's job.
    op.execute("""
        CREATE TABLE project_leases (
            project_id TEXT PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
            account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
            job_id TEXT NOT NULL,
            expires_at TIMESTAMPTZ NOT NULL
        )
    """)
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


def downgrade() -> None:
    for table in TABLES:
        op.execute(f"DROP TABLE IF EXISTS {table}")
