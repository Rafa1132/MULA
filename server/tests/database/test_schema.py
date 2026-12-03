import unittest
from uuid import uuid4

import psycopg

from src.common import database
from tests.support.database_fixture import DatabaseFixture


class SchemaTests(DatabaseFixture, unittest.TestCase):
    def test_migrations_are_idempotent_and_recorded(self):
        database.migrate()
        database.migrate()
        with database.database() as db:
            version = db.execute("SELECT version_num FROM alembic_version").fetchall()
            tables = {row["table_name"] for row in db.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema = %s", (self.schema,))}
        self.assertEqual([row["version_num"] for row in version], ["0018_remove_runtime_agents"])
        self.assertTrue({"accounts", "sessions", "messages", "login_failures", "workspaces", "workspace_members",
                         "projects", "project_members", "onboarding", "chats", "board_cards", "board_activity",
                         "support_conversations", "support_tickets", "knowledge_entries"} <= tables)
        # 0018 removed the runtime agents' tables with Hermes.
        self.assertFalse({"agent_settings", "agent_map_positions", "agent_tickets", "agent_requests", "agent_links", "client_keys",
                          "orchestrator_messages", "assistant_tickets", "project_proposals", "support_settings", "project_agents",
                          "forecast_runs"} & tables)

    def test_saved_delegations_become_links(self):
        """0005 copies each project's Operator delegation into its link to Forecasting."""
        database.downgrade(database.DATABASE_URL, self.schema, "0004_entry_experience")
        with database.database() as db:
            db.execute("INSERT INTO accounts (id, username, salt, password_hash, conversation_id) VALUES ('a1', 'one', 's', 'h', 'c1')")
            db.execute("INSERT INTO workspaces (id, owner_account_id) VALUES ('w1', 'a1')")
            for project, delegation in (("p1", "auto"), ("p2", None)):
                db.execute("INSERT INTO projects (id, workspace_id, conversation_id) VALUES (%s, 'w1', %s)", (project, "c-" + project))
                db.execute("INSERT INTO agent_settings (project_id, agent_id, prompt, data, tools, revision, delegation) VALUES (%s, 'operator', '', '', '[]'::jsonb, 1, %s)",
                           (project, delegation))
        # 0018 drops agent_links again, so stop at the last revision that has it.
        database.migrate(revision="0017_board")
        with database.database() as db:
            links = db.execute("SELECT project_id, from_agent, to_agent, mode FROM agent_links ORDER BY project_id").fetchall()
            toolsets = db.execute("SELECT runtime_toolsets FROM agent_settings WHERE project_id = 'p1'").fetchone()["runtime_toolsets"]
        # A project that never chose keeps the default from the agent file: no row.
        self.assertEqual([tuple(row.values()) for row in links], [("p1", "operator", "forecasting", "auto")])
        self.assertEqual(toolsets, [])

    def test_existing_operator_history_becomes_one_chat_per_project(self):
        """0007 gives each project's Operator messages a chat; other agents' messages stay chatless."""
        database.downgrade(database.DATABASE_URL, self.schema, "0006_customer_service")
        with database.database() as db:
            db.execute("INSERT INTO accounts (id, username, salt, password_hash, conversation_id) VALUES ('a1', 'one', 's', 'h', 'c1')")
            db.execute("INSERT INTO workspaces (id, owner_account_id) VALUES ('w1', 'a1')")
            for project in ("p1", "p2", "p3"):
                db.execute("INSERT INTO projects (id, workspace_id, conversation_id) VALUES (%s, 'w1', %s)", (project, "c-" + project))
            for project, role, text, agent in (("p1", "user", "  Plan   my\nday  ", "operator"), ("p1", "assistant", "Sure", "operator"),
                                               ("p1", "user", "Ask about sales", "forecasting"), ("p2", "assistant", "Hello", "operator")):
                db.execute("INSERT INTO messages (project_id, role, text, agent_id) VALUES (%s, %s, %s, %s)", (project, role, text, agent))
        database.migrate()
        with database.database() as db:
            chats = db.execute("SELECT project_id, title FROM chats ORDER BY project_id").fetchall()
            linked = db.execute("SELECT project_id, agent_id, chat_id IS NOT NULL AS has_chat FROM messages ORDER BY id").fetchall()
        # p2 has no user message to title it by, p3 has no messages and so no chat.
        self.assertEqual([tuple(row.values()) for row in chats], [("p1", "Plan my day"), ("p2", "Chat")])
        self.assertEqual([tuple(row.values()) for row in linked], [("p1", "operator", True), ("p1", "operator", True),
                                                                    ("p1", "forecasting", False), ("p2", "operator", True)])
        database.downgrade(database.DATABASE_URL, self.schema, "0006_customer_service")
        with database.database() as db:
            self.assertEqual(db.execute("SELECT count(*) AS n FROM messages").fetchone()["n"], 4)

    def test_claude_session_columns_are_nullable_and_removable(self):
        with database.database() as db:
            columns = {(row["table_name"], row["column_name"]): row["is_nullable"] for row in db.execute(
                "SELECT table_name, column_name, is_nullable FROM information_schema.columns WHERE table_schema = %s", (self.schema,))}
        for key in (("chats", "claude_session_id"), ("messages", "blocks"), ("projects", "working_dir")):
            self.assertEqual(columns[key], "YES", key)
        database.downgrade(database.DATABASE_URL, self.schema, "0007_chats")
        with database.database() as db:
            left = {(row["table_name"], row["column_name"]) for row in db.execute(
                "SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = %s", (self.schema,))}
        self.assertFalse({("chats", "claude_session_id"), ("messages", "blocks"), ("projects", "working_dir")} & left)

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
