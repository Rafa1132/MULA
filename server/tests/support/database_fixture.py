"""A throwaway PostgreSQL schema per test, so tests never touch the development database.

`MULA_TEST_DATABASE_URL` names the test database (default: `mula_test` on localhost). Each
test creates `test_<random>` inside it, runs the migrations there, and drops it on cleanup.
There is no SQLite fallback: the application only runs on PostgreSQL, so the tests do too.

Three logins, as in production (src/common/database.py): migrations and the system path use the
test URL's own login, which owns the tables (a superuser on a local server). The app itself runs as
`mula_test_app`, a login with no special rights, so the row-level rules apply to it exactly as
they apply to `mula_app`: a superuser or table owner would skip them and the tests would prove
nothing. The fixture creates that login once per server; the test URL's login needs CREATEROLE.
"""
import os
from urllib.parse import urlsplit, urlunsplit
from pathlib import Path
import secrets
import tempfile
from unittest.mock import patch

import psycopg

from src.common import database
from src.features.cli_adapters import service as cli_service
from src.features.memory import store

TEST_DATABASE_URL = os.environ.get("MULA_TEST_DATABASE_URL", "postgresql://localhost/mula_test")
HOW_TO_START = (
    "The test database is not reachable at MULA_TEST_DATABASE_URL (default postgresql://localhost/mula_test). "
    "Start PostgreSQL and create it: `createdb mula_test` (Homebrew) or `docker compose up -d postgres` "
    "followed by `createdb -h localhost -U mula mula_test`. See server/README.md, 'Database'."
)


# A login for the app's side of the tests only; local test servers, never a real database.
APP_LOGIN = "mula_test_app"


def app_url() -> str:
    """The test URL, signed in as APP_LOGIN instead of its own login."""
    parts = urlsplit(TEST_DATABASE_URL)
    host = parts.netloc.rsplit("@", 1)[-1]
    return urlunsplit((parts.scheme, f"{APP_LOGIN}:{APP_LOGIN}@{host}", parts.path, parts.query, parts.fragment))


def ensure_app_login(admin) -> None:
    exists = admin.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (APP_LOGIN,)).fetchone()
    if exists is None:
        admin.execute(f"CREATE ROLE {APP_LOGIN} LOGIN PASSWORD '{APP_LOGIN}' NOSUPERUSER NOBYPASSRLS")


def grant_app_login(admin, schema: str) -> None:
    """What mula_app has on Neon: rows and sequences, now and for tables later revisions make."""
    name = quoted(schema)
    admin.execute(f"GRANT USAGE ON SCHEMA {name} TO {APP_LOGIN}")
    admin.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA {name} TO {APP_LOGIN}")
    admin.execute(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA {name} TO {APP_LOGIN}")
    admin.execute(f"ALTER DEFAULT PRIVILEGES IN SCHEMA {name} GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {APP_LOGIN}")
    admin.execute(f"ALTER DEFAULT PRIVILEGES IN SCHEMA {name} GRANT USAGE, SELECT ON SEQUENCES TO {APP_LOGIN}")


def admin_connection():
    try:
        return psycopg.connect(TEST_DATABASE_URL, autocommit=True, connect_timeout=5)
    except psycopg.OperationalError as error:
        raise RuntimeError(HOW_TO_START) from error


def quoted(name):
    return '"' + name.replace('"', '""') + '"'


class DatabaseFixture:
    """Mix into a TestCase (before unittest.TestCase). setUp creates the schema and a data folder."""

    def setUp(self):
        self.schema = "test_" + secrets.token_hex(6)
        admin = admin_connection()
        admin.execute(f"CREATE SCHEMA {quoted(self.schema)}")
        ensure_app_login(admin)
        grant_app_login(admin, self.schema)
        previous = (database.DATABASE_URL, database.SCHEMA, database.MIGRATION_URL, database.SYSTEM_URL)

        def drop_schema():
            # Point the process back where it was, so no later test reaches a dropped schema.
            database.configure(*previous)
            admin.execute(f"DROP SCHEMA {quoted(self.schema)} CASCADE")
            admin.close()

        self.addCleanup(drop_schema)
        # The app as the plain login; migrations and the system path as the owner, like production.
        database.configure(app_url(), self.schema, migration_url=TEST_DATABASE_URL, system_url=TEST_DATABASE_URL)
        database.migrate()
        # Per-project files (memory stores and project folders) go to a private folder, never the
        # developer's .runtime. cli_adapters.service imports DATA_DIR by value, so patching only
        # store.DATA_DIR would leave project folders landing in the real .runtime/workspaces.
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.data_dir = Path(temporary.name)
        for module in (store, cli_service):
            data_dir = patch.object(module, "DATA_DIR", self.data_dir)
            data_dir.start()
            self.addCleanup(data_dir.stop)
