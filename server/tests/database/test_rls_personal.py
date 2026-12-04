"""Row-level rules on the personal tables (migration 0019_rls_personal).

The app side of these tests runs as a login with no special rights (tests/support/database_fixture.py),
so PostgreSQL applies the rules exactly as it will to `mula_app`. Set-up that no request would do
(a second account's rows) is written on the system login.
"""
import contextvars
import unittest

import psycopg
from fastapi.testclient import TestClient

from src.common import database
from src.main import app
from tests.support.account_fixture import AccountFixture


def as_account(account_id, work):
    """Run `work(db)` in one transaction acting as `account_id` (None: nobody known)."""
    def run():
        if account_id is not None:
            database.act_as(account_id)
        with database.database() as db:
            return work(db)
    return contextvars.copy_context().run(run)


def usernames(db):
    return {row["username"] for row in db.execute("SELECT username FROM accounts")}


class PersonalRowTests(AccountFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        # A stranger: signed up, shares no project with the owner.
        self.stranger = TestClient(app).post("/api/auth/signup", json={"username": "stranger", "password": "long-password-123"}).json()

    def test_nobody_known_sees_no_rows(self):
        for table in ("accounts", "sessions", "workspaces", "workspace_members"):
            with self.subTest(table=table):
                count = as_account(None, lambda db: db.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"])
                self.assertEqual(count, 0)

    def test_an_account_sees_only_its_own_sessions_and_workspace(self):
        for table, column in (("sessions", "account_id"), ("workspaces", "owner_account_id")):
            with self.subTest(table=table):
                owners = as_account(self.account["id"], lambda db: {row[column] for row in db.execute(f"SELECT {column} FROM {table}")})
                self.assertEqual(owners, {self.account["id"]})
        with database.system_database() as db:
            self.assertEqual(db.execute("SELECT count(DISTINCT account_id) AS n FROM sessions").fetchone()["n"], 2)

    def test_usernames_are_readable_when_signed_in_and_not_by_nobody(self):
        """Names stay on cards and in chats after someone leaves a project (El, 2026-12-04)."""
        self.assertEqual(as_account(self.account["id"], usernames), {"owner", "stranger"})
        self.assertEqual(as_account(None, usernames), set())

    def test_passwords_are_out_of_the_apps_reach_even_your_own(self):
        """account_credentials has row-level security and no rule: only sign-in (the system login) reads it."""
        hashes = as_account(self.account["id"], lambda db: db.execute("SELECT * FROM account_credentials").fetchall())
        self.assertEqual(hashes, [])
        columns = as_account(self.account["id"], lambda db: set(db.execute("SELECT * FROM accounts LIMIT 1").fetchone()))
        self.assertTrue({"salt", "password_hash"}.isdisjoint(columns), columns)
        with database.system_database() as db:
            self.assertEqual(db.execute("SELECT count(*) AS n FROM account_credentials").fetchone()["n"], 2)

    def test_a_teammate_can_read_but_not_change_your_account(self):
        self.client.post("/api/project/members", json={"username": "stranger", "role": "editor"})
        changed = as_account(self.stranger["id"], lambda db: db.execute(
            "UPDATE accounts SET coding_agent = 'codex' WHERE id = %s RETURNING id", (self.account["id"],)).fetchall())
        self.assertEqual(changed, [])

    def test_rows_cant_be_written_for_someone_else(self):
        with self.assertRaises(psycopg.errors.InsufficientPrivilege):
            as_account(self.account["id"], lambda db: db.execute(
                "INSERT INTO onboarding (account_id, step) VALUES (%s, 'welcome')", (self.stranger["id"],)))

    def test_the_system_login_sees_everything(self):
        with database.system_database() as db:
            self.assertEqual(usernames(db), {"owner", "stranger"})


if __name__ == "__main__":
    unittest.main()
