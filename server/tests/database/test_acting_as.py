"""Who a request acts as reaches PostgreSQL (the groundwork for row-level security).

Each test reads `current_setting('mula.account_id', true)` from inside a transaction, which is
what the row-level rules will read. Nothing here depends on rules existing yet.
"""
import contextvars
import unittest

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from src.common import database
from src.features.auth import service as accounts
from src.features.connect import keys
from src.features.connect import routes as connect_routes
from tests.support.account_fixture import AccountFixture

SETTING = "SELECT current_setting('mula.account_id', true) AS account_id"


def seen_account() -> str | None:
    """The account the current transaction carries; None or '' both mean nobody."""
    with database.database() as db:
        return db.execute(SETTING).fetchone()["account_id"]


# A small app with one route per way of signing in, so the tests see what a real route sees.
probe = FastAPI()


@probe.get("/cookie")
def cookie_route(account: dict = Depends(accounts.current_account)):
    return {"account": account["id"], "seen": seen_account()}


@probe.get("/key")
def key_route(account: dict = Depends(connect_routes.device)):
    return {"account": account["id"], "seen": seen_account()}


@probe.get("/nobody")
def nobody_route():
    return {"seen": seen_account()}


class ActingAsTests(AccountFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.probe = TestClient(probe)

    def test_a_signed_in_request_carries_its_account(self):
        self.probe.cookies.set(accounts.COOKIE, self.client.cookies.get(accounts.COOKIE))
        body = self.probe.get("/cookie").json()
        self.assertEqual(body["seen"], self.account["id"])

    def test_a_connect_key_request_carries_the_keys_account(self):
        _, secret = contextvars.copy_context().run(lambda: (database.act_as(self.account["id"]),
                                                             keys.create_key(self.account["id"], "laptop"))[1])
        body = self.probe.get("/key", headers={"Authorization": f"Bearer {secret}"}).json()
        self.assertEqual(body["seen"], self.account["id"])

    def test_a_request_with_nobody_signed_in_carries_nothing(self):
        # The same client signed in a moment ago: nothing may stay behind for the next request.
        self.probe.cookies.set(accounts.COOKIE, self.client.cookies.get(accounts.COOKIE))
        self.probe.get("/cookie")
        self.probe.cookies.clear()
        self.assertIn(self.probe.get("/nobody").json()["seen"], (None, ""))

    def test_identity_ends_with_its_transaction(self):
        """A pooled connection must not carry one request's account into the next transaction."""
        database.configure(database.DATABASE_URL, self.schema)  # a pool of one, so the connection is reused
        database.POOL_SIZE, previous = 1, database.POOL_SIZE
        self.addCleanup(setattr, database, "POOL_SIZE", previous)

        def as_someone():
            database.act_as(self.account["id"])
            return seen_account()

        self.assertEqual(contextvars.copy_context().run(as_someone), self.account["id"])
        self.assertIn(seen_account(), (None, ""))

    def test_work_with_no_user_uses_the_system_login(self):
        """act_as_system and system_database go to MULA_SYSTEM_DATABASE_URL; here a distinct
        application_name stands in for the separate mula_system login."""
        system_url = database.DATABASE_URL + "?application_name=mula-system-test"
        database.configure(database.DATABASE_URL, self.schema, system_url=system_url)
        name = "SELECT current_setting('application_name') AS name"
        with database.system_database() as db:
            self.assertEqual(db.execute(name).fetchone()["name"], "mula-system-test")
        with database.database() as db:
            self.assertNotEqual(db.execute(name).fetchone()["name"], "mula-system-test")

        def as_system():
            database.act_as_system()
            with database.database() as db:
                return db.execute(name).fetchone()["name"]

        self.assertEqual(contextvars.copy_context().run(as_system), "mula-system-test")

    def test_an_identified_transaction_commits_and_rolls_back_as_usual(self):
        """BEGIN and set_config go out together (a pipeline); the caller's work is unchanged."""
        def as_someone(fail):
            database.act_as(self.account["id"])
            with database.database() as db:
                db.execute("INSERT INTO login_failures (username, occurred) VALUES (%s, 1)", (f"probe-{fail}",))
                if fail:
                    raise RuntimeError("stop")

        contextvars.copy_context().run(as_someone, False)
        with self.assertRaises(RuntimeError):
            contextvars.copy_context().run(as_someone, True)
        with database.database() as db:
            names = {row["username"] for row in db.execute("SELECT username FROM login_failures WHERE username LIKE 'probe-%'")}
        self.assertEqual(names, {"probe-False"})

    def test_a_database_error_leaves_the_pooled_connection_usable(self):
        """A failed statement inside an identified transaction rolls back, and the same pooled
        connection (a pool of one) serves the next transaction."""
        database.configure(database.DATABASE_URL, self.schema)
        database.POOL_SIZE, previous = 1, database.POOL_SIZE
        self.addCleanup(setattr, database, "POOL_SIZE", previous)

        def duplicate_row():
            database.act_as(self.account["id"])
            with database.database() as db:
                # The account's own onboarding row twice: allowed by the rules, refused by the key.
                for _ in range(2):
                    db.execute("INSERT INTO onboarding (account_id, step) VALUES (%s, 'welcome')", (self.account["id"],))

        with self.assertRaises(database.UniqueViolation):
            contextvars.copy_context().run(duplicate_row)
        self.assertIn(seen_account(), (None, ""))
        self.assertEqual(contextvars.copy_context().run(lambda: (database.act_as("someone"), seen_account())[1]), "someone")

    def test_act_as_refuses_an_empty_account(self):
        with self.assertRaises(ValueError):
            contextvars.copy_context().run(database.act_as, "")


if __name__ == "__main__":
    unittest.main()
