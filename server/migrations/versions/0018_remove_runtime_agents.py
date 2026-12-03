"""Remove the tables and columns of the features that ran on the Mula runtime (Hermes).

Revision ID: 0018_remove_runtime_agents
Revises: 0017_board
Create Date: 2026-12-03

The owner removed Hermes on 2026-12-03, and with it My agents (agent settings, links, map positions,
brains, tickets and requests between agents), ACP client keys, the workspace assistant's chat and
project proposals, the Customer Service agent's settings, and Forecasting (its runs were only
shown in My agents). Project chats run on Claude Code.

Kept: customer conversations, tickets and messages, the knowledge base, onboarding answers, the
Board's cards. Cards that were assigned to a runtime agent become unassigned.

The dropped rows are not recoverable from the database afterwards; take a backup first if they
matter. The downgrade recreates the tables and columns empty, exactly as 0017 left them (taken
from `pg_dump --schema-only` of a 0017 schema), so older migrations' tests can step back past it.
"""
from alembic import op

revision = "0018_remove_runtime_agents"
down_revision = "0017_board"
branch_labels = None
depends_on = None

# Order matters only for foreign keys between them: agent_requests and project_proposals point
# at tickets and messages that are dropped after them.
DROPPED_TABLES = (
    "agent_requests",
    "agent_tickets",
    "agent_links",
    "agent_map_positions",
    "agent_settings",
    "client_keys",
    "project_proposals",
    "assistant_tickets",
    "orchestrator_messages",
    "support_settings",
    "project_agents",
    "forecast_runs",
)


def upgrade() -> None:
    for table in DROPPED_TABLES:
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
    op.execute("ALTER TABLE onboarding DROP COLUMN IF EXISTS assistant_tools")
    # The runtime agents no longer exist, so no card can still be for one of them.
    op.execute("UPDATE board_cards SET assignee_agent = NULL WHERE assignee_agent IS NOT NULL")


# The 0017 shape of everything upgrade() drops, for downgrade(). Unqualified names resolve to the
# migration's schema (its search_path), as in every other migration.
RECREATE = """
CREATE TABLE forecast_runs (
    seq bigint NOT NULL,
    id text NOT NULL,
    project_id text NOT NULL,
    report jsonb NOT NULL,
    explanation text,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);
ALTER TABLE forecast_runs ALTER COLUMN seq ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME forecast_runs_seq_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);
ALTER TABLE ONLY forecast_runs
    ADD CONSTRAINT forecast_runs_pkey PRIMARY KEY (id);
CREATE INDEX forecast_runs_project ON forecast_runs USING btree (project_id, seq);
ALTER TABLE ONLY forecast_runs
    ADD CONSTRAINT forecast_runs_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);
CREATE TABLE agent_links (
    project_id text NOT NULL,
    from_agent text NOT NULL,
    to_agent text NOT NULL,
    mode text NOT NULL,
    CONSTRAINT agent_links_check CHECK ((from_agent <> to_agent)),
    CONSTRAINT agent_links_mode_check CHECK ((mode = ANY (ARRAY['ask'::text, 'auto'::text, 'off'::text, 'none'::text])))
);
CREATE TABLE agent_map_positions (
    project_id text NOT NULL,
    agent_id text NOT NULL,
    x double precision NOT NULL,
    y double precision NOT NULL
);
CREATE TABLE agent_requests (
    seq bigint NOT NULL,
    id text NOT NULL,
    project_id text NOT NULL,
    from_agent text NOT NULL,
    to_agent text NOT NULL,
    question text NOT NULL,
    attachment jsonb,
    ticket_hash text NOT NULL,
    message_id bigint,
    status text NOT NULL,
    answer text,
    created bigint NOT NULL,
    approved_in_advance boolean DEFAULT false NOT NULL,
    context_id text,
    message jsonb,
    artifacts jsonb
);
ALTER TABLE agent_requests ALTER COLUMN seq ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME agent_requests_seq_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);
CREATE TABLE agent_settings (
    project_id text NOT NULL,
    agent_id text NOT NULL,
    prompt text NOT NULL,
    data text NOT NULL,
    tools jsonb NOT NULL,
    revision integer NOT NULL,
    brain text,
    delegation text,
    runtime_toolsets jsonb DEFAULT '[]'::jsonb NOT NULL
);
CREATE TABLE agent_tickets (
    token_hash text NOT NULL,
    project_id text NOT NULL,
    agent_id text NOT NULL,
    attachment jsonb,
    message_id bigint,
    depth integer NOT NULL,
    expires bigint NOT NULL,
    conversation_id text
);
CREATE TABLE assistant_tickets (
    token_hash text NOT NULL,
    account_id text NOT NULL,
    expires bigint NOT NULL
);
CREATE TABLE client_keys (
    id text NOT NULL,
    account_id text NOT NULL,
    project_id text NOT NULL,
    agent_id text NOT NULL,
    key_hash text NOT NULL,
    label text NOT NULL,
    created bigint NOT NULL,
    last_used bigint,
    revoked_at bigint
);
CREATE TABLE orchestrator_messages (
    id bigint NOT NULL,
    account_id text NOT NULL,
    role text NOT NULL,
    text text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT orchestrator_messages_role_check CHECK ((role = ANY (ARRAY['user'::text, 'assistant'::text])))
);
ALTER TABLE orchestrator_messages ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME orchestrator_messages_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);
CREATE TABLE project_agents (
    project_id text NOT NULL,
    agent_id text NOT NULL,
    added_at bigint NOT NULL
);
CREATE TABLE project_proposals (
    id text NOT NULL,
    account_id text NOT NULL,
    ticket_hash text NOT NULL,
    message_id bigint,
    name text NOT NULL,
    description text,
    status text DEFAULT 'pending'::text NOT NULL,
    project_id text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    decided_at timestamp with time zone,
    CONSTRAINT project_proposals_status_check CHECK ((status = ANY (ARRAY['pending'::text, 'created'::text, 'declined'::text])))
);
CREATE TABLE support_settings (
    project_id text NOT NULL,
    agent_id text NOT NULL,
    tone text DEFAULT 'friendly'::text NOT NULL,
    whatsapp_enabled boolean DEFAULT false NOT NULL,
    allowlist_enabled boolean DEFAULT false NOT NULL,
    allowlist jsonb DEFAULT '[]'::jsonb NOT NULL,
    CONSTRAINT support_settings_tone_check CHECK ((tone = ANY (ARRAY['friendly'::text, 'professional'::text, 'concise'::text])))
);
ALTER TABLE ONLY agent_links
    ADD CONSTRAINT agent_links_pkey PRIMARY KEY (project_id, from_agent, to_agent);
ALTER TABLE ONLY agent_map_positions
    ADD CONSTRAINT agent_map_positions_pkey PRIMARY KEY (project_id, agent_id);
ALTER TABLE ONLY agent_requests
    ADD CONSTRAINT agent_requests_pkey PRIMARY KEY (id);
ALTER TABLE ONLY agent_settings
    ADD CONSTRAINT agent_settings_pkey PRIMARY KEY (project_id, agent_id);
ALTER TABLE ONLY agent_tickets
    ADD CONSTRAINT agent_tickets_pkey PRIMARY KEY (token_hash);
ALTER TABLE ONLY assistant_tickets
    ADD CONSTRAINT assistant_tickets_pkey PRIMARY KEY (token_hash);
ALTER TABLE ONLY client_keys
    ADD CONSTRAINT client_keys_key_hash_key UNIQUE (key_hash);
ALTER TABLE ONLY client_keys
    ADD CONSTRAINT client_keys_pkey PRIMARY KEY (id);
ALTER TABLE ONLY orchestrator_messages
    ADD CONSTRAINT orchestrator_messages_pkey PRIMARY KEY (id);
ALTER TABLE ONLY project_agents
    ADD CONSTRAINT project_agents_pkey PRIMARY KEY (project_id, agent_id);
ALTER TABLE ONLY project_proposals
    ADD CONSTRAINT project_proposals_pkey PRIMARY KEY (id);
ALTER TABLE ONLY support_settings
    ADD CONSTRAINT support_settings_pkey PRIMARY KEY (project_id, agent_id);
CREATE INDEX agent_requests_project ON agent_requests USING btree (project_id, created, seq);
CREATE INDEX agent_requests_ticket ON agent_requests USING btree (ticket_hash);
CREATE INDEX agent_tickets_expires ON agent_tickets USING btree (expires);
CREATE INDEX assistant_tickets_expires ON assistant_tickets USING btree (expires);
CREATE INDEX client_keys_project ON client_keys USING btree (project_id, agent_id, created);
CREATE INDEX orchestrator_messages_account ON orchestrator_messages USING btree (account_id, id);
CREATE INDEX project_proposals_account ON project_proposals USING btree (account_id, created_at);
CREATE INDEX project_proposals_ticket ON project_proposals USING btree (ticket_hash);
ALTER TABLE ONLY agent_links
    ADD CONSTRAINT agent_links_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);
ALTER TABLE ONLY agent_map_positions
    ADD CONSTRAINT agent_map_positions_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);
ALTER TABLE ONLY agent_requests
    ADD CONSTRAINT agent_requests_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);
ALTER TABLE ONLY agent_settings
    ADD CONSTRAINT agent_settings_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);
ALTER TABLE ONLY agent_tickets
    ADD CONSTRAINT agent_tickets_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);
ALTER TABLE ONLY assistant_tickets
    ADD CONSTRAINT assistant_tickets_account_id_fkey FOREIGN KEY (account_id) REFERENCES accounts(id);
ALTER TABLE ONLY client_keys
    ADD CONSTRAINT client_keys_account_id_fkey FOREIGN KEY (account_id) REFERENCES accounts(id);
ALTER TABLE ONLY client_keys
    ADD CONSTRAINT client_keys_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);
ALTER TABLE ONLY orchestrator_messages
    ADD CONSTRAINT orchestrator_messages_account_id_fkey FOREIGN KEY (account_id) REFERENCES accounts(id);
ALTER TABLE ONLY project_agents
    ADD CONSTRAINT project_agents_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);
ALTER TABLE ONLY project_proposals
    ADD CONSTRAINT project_proposals_account_id_fkey FOREIGN KEY (account_id) REFERENCES accounts(id);
ALTER TABLE ONLY project_proposals
    ADD CONSTRAINT project_proposals_message_id_fkey FOREIGN KEY (message_id) REFERENCES orchestrator_messages(id);
ALTER TABLE ONLY project_proposals
    ADD CONSTRAINT project_proposals_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);
ALTER TABLE ONLY support_settings
    ADD CONSTRAINT support_settings_project_id_fkey FOREIGN KEY (project_id) REFERENCES projects(id);
"""


def downgrade() -> None:
    op.execute(RECREATE)
    op.execute("""ALTER TABLE onboarding ADD COLUMN assistant_tools JSONB NOT NULL DEFAULT '["project_create"]'::jsonb""")
