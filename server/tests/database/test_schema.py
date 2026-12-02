import unittest
from uuid import uuid4

import psycopg

from src.common import database
from tests.support.database_fixture import DatabaseFixture

# Every table 0001_baseline creates (alembic_version is Alembic's own).
TABLES = {
    "accounts", "sessions", "login_failures", "workspaces", "workspace_members", "projects", "project_members",
    "chats", "messages", "agent_settings", "agent_map_positions", "forecast_runs", "agent_tickets",
    "agent_requests", "agent_links", "client_keys", "project_agents", "onboarding", "orchestrator_messages",
    "assistant_tickets", "project_proposals", "knowledge_entries", "support_settings", "whatsapp_connections",
    "support_conversations", "support_messages", "support_tickets", "library_workspaces", "connect_keys",
    "project_leases", "oauth_clients", "oauth_authorizations", "linked_agents",
}


class SchemaTests(DatabaseFixture, unittest.TestCase):
    def tables(self):
        with database.database() as db:
            return {row["table_name"] for row in db.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema = %s", (self.schema,))}

    def test_migrations_are_idempotent_and_recorded(self):
        database.migrate()
        database.migrate()
        with database.database() as db:
            version = db.execute("SELECT version_num FROM alembic_version").fetchall()
        self.assertEqual([row["version_num"] for row in version], ["0001_baseline"])
        self.assertEqual(self.tables(), TABLES | {"alembic_version"})

    def test_downgrade_to_base_drops_every_table(self):
        database.downgrade(database.DATABASE_URL, self.schema, "base")
        self.assertEqual(self.tables(), {"alembic_version"})
        database.migrate()
        self.assertEqual(self.tables(), TABLES | {"alembic_version"})

    def test_a_schema_from_the_old_migrations_is_refused_with_a_message(self):
        """A database built by the chain before the squash records 0016_linked_agents."""
        with database.database() as db:
            db.execute("UPDATE alembic_version SET version_num = '0016_linked_agents'")
        with self.assertRaises(database.SchemaFromOldMigrations) as caught:
            database.migrate()
        self.assertIn("0016_linked_agents", str(caught.exception))
        self.assertIn("recreate", str(caught.exception))

    def test_the_app_starts_only_on_a_current_schema(self):
        """ensure_current is what the app runs at startup instead of migrating."""
        database.ensure_current()
        self.assertEqual(database.latest_revision(), "0001_baseline")
        database.downgrade(database.DATABASE_URL, self.schema, "base")
        with self.assertRaises(database.SchemaNotCurrent) as caught:
            database.ensure_current()
        self.assertIn("has no tables yet", str(caught.exception))
        self.assertIn("server/scripts/migrate.py", str(caught.exception))
        database.migrate()
        database.ensure_current()

    def test_the_app_refuses_a_schema_from_the_old_migrations(self):
        with database.database() as db:
            db.execute("UPDATE alembic_version SET version_num = '0016_linked_agents'")
        with self.assertRaises(database.SchemaFromOldMigrations):
            database.ensure_current()

    def test_migrations_use_the_owner_login_and_the_app_its_own(self):
        database.configure("postgresql://app@example/db", self.schema, "postgresql://owner@example/db")
        self.assertEqual((database.DATABASE_URL, database.MIGRATION_URL),
                         ("postgresql://app@example/db", "postgresql://owner@example/db"))
        database.configure("postgresql://only@example/db", self.schema)
        self.assertEqual(database.MIGRATION_URL, "postgresql://only@example/db")

    def test_public_schema_sends_no_search_path(self):
        """Neon's pooler refuses search_path at connect time; public is the default anyway."""
        self.assertIsNone(database.connection_options("public"))
        self.assertEqual(database.connection_options("test_x"), '-c search_path="test_x"')

    def test_claude_session_columns_are_nullable(self):
        with database.database() as db:
            columns = {(row["table_name"], row["column_name"]): row["is_nullable"] for row in db.execute(
                "SELECT table_name, column_name, is_nullable FROM information_schema.columns WHERE table_schema = %s", (self.schema,))}
        for key in (("chats", "claude_session_id"), ("messages", "blocks"), ("projects", "working_dir")):
            self.assertEqual(columns[key], "YES", key)

    def test_foreign_keys_and_identity_columns(self):
        with database.database() as db:
            db.execute("INSERT INTO accounts (id, username, salt, password_hash, conversation_id) VALUES ('a1', 'one', 's', 'h', 'c1')")
            db.execute("INSERT INTO workspaces (id, owner_account_id) VALUES ('w1', 'a1')")
            db.execute("INSERT INTO projects (id, workspace_id, conversation_id) VALUES ('p1', 'w1', 'pc1')")
            first = db.execute("INSERT INTO messages (project_id, role, text) VALUES ('p1', 'user', 'x') RETURNING id, agent_id").fetchone()
            second = db.execute("INSERT INTO messages (project_id, role, text) VALUES ('p1', 'user', 'y') RETURNING id").fetchone()
        self.assertEqual(first["agent_id"], "operator")
        self.assertGreater(second["id"], first["id"])
        with self.assertRaises(psycopg.errors.ForeignKeyViolation):
            with database.database() as db:
                db.execute("INSERT INTO sessions (token_hash, account_id, expires) VALUES ('t', %s, 1)", (str(uuid4()),))
        # Project data needs a real project.
        with self.assertRaises(psycopg.errors.ForeignKeyViolation):
            with database.database() as db:
                db.execute("INSERT INTO messages (project_id, role, text) VALUES (%s, 'user', 'z')", (str(uuid4()),))
        with self.assertRaises(database.UniqueViolation):
            with database.database() as db:
                db.execute("INSERT INTO accounts (id, username, salt, password_hash, conversation_id) VALUES ('a2', 'one', 's', 'h', 'c2')")

    def test_each_test_schema_is_isolated(self):
        with database.database() as db:
            schema = db.execute("SELECT current_schema() AS s").fetchone()["s"]
            rows = db.execute("SELECT count(*) AS n FROM accounts").fetchone()["n"]
        self.assertEqual(schema, self.schema)
        self.assertEqual(rows, 0)
