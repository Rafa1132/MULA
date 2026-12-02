"""The application database: one PostgreSQL pool, one transaction per use, Alembic for the schema.

Every feature opens the database the same way:

    with database() as db:
        db.execute("SELECT ... WHERE id = %s", (value,))

The block is one transaction: it commits when the block ends normally and rolls back on an
exception, which is what the SQLite `with connection:` block used to do. Rows come back as
dicts. The schema is created and upgraded only by the Alembic revisions under
server/migrations; nothing creates tables on the fly.

Two logins, two jobs:

- `MULA_DATABASE_URL` is what the running app uses. In production it is a login that can only
  read and write rows (`mula_app`), so it owns no table and row-level security applies to it.
  It may go through a connection pooler such as Neon's.
- `MULA_MIGRATION_URL` is the login that owns the tables and runs the Alembic revisions
  (`server/scripts/migrate.py`, run by the launchers before the app starts). Empty means the
  same as `MULA_DATABASE_URL`, which suits a local database with a single login.

The app never changes the schema. At startup it only checks that the schema is at the latest
revision (`ensure_current`) and refuses to start otherwise. Passwords never leave the
environment file. `MULA_DATABASE_SCHEMA` (default `public`) lets tests and rehearsals run in a
schema of their own on the same server.
"""
from contextlib import contextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
import psycopg
from psycopg.errors import UniqueViolation  # noqa: F401  (re-exported for callers)
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb  # noqa: F401  (re-exported for callers)
from psycopg_pool import ConnectionPool

from .config import MULA_DATABASE_SCHEMA, MULA_DATABASE_URL, MULA_MIGRATION_URL

BACKEND = Path(__file__).resolve().parents[2]
MIGRATIONS = BACKEND / "migrations"
POOL_SIZE = 10
CONNECT_TIMEOUT_SECONDS = 10
MIGRATE_COMMAND = "server/.venv/bin/python server/scripts/migrate.py"

DATABASE_URL = MULA_DATABASE_URL
# The table owner's login for migrations; falls back to the app's login (one local login).
MIGRATION_URL = MULA_MIGRATION_URL or MULA_DATABASE_URL
SCHEMA = MULA_DATABASE_SCHEMA
_pool = None


class DatabaseNotConfigured(RuntimeError):
    """MULA_DATABASE_URL is missing; the message says how to fix it."""


class SchemaFromOldMigrations(RuntimeError):
    """The schema records an Alembic revision this folder no longer has (the chain before the
    0001_baseline squash). There is no upgrade path; the message says how to recreate it."""


class SchemaNotCurrent(RuntimeError):
    """The schema is empty or behind the latest revision; the migration step has not run."""


def connection_options(schema: str) -> str | None:
    """libpq options that pin every connection to one schema, or None for `public`.

    `public` is PostgreSQL's default schema, so nothing needs pinning, and connection poolers
    such as Neon's refuse a search_path sent at connect time. Only tests and rehearsals, which
    connect directly, use a schema of their own."""
    if schema == "public":
        return None
    return f"-c search_path={quote_identifier(schema)}"


def quote_identifier(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def configure(url: str, schema: str = "public", migration_url: str | None = None) -> None:
    """Point this process at another database or schema (tests, scripts). Closes the open pool.
    Migrations use `migration_url`, or the same URL when none is given."""
    global DATABASE_URL, MIGRATION_URL, SCHEMA
    close()
    DATABASE_URL = url
    if migration_url:
        MIGRATION_URL = migration_url
    else:
        MIGRATION_URL = url
    SCHEMA = schema


def close() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


def pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        if not DATABASE_URL:
            raise DatabaseNotConfigured(
                "MULA_DATABASE_URL is not set. Add it to server/.env.hermes (see server/README.md, 'Database')."
            )
        _pool = ConnectionPool(
            DATABASE_URL, min_size=0, max_size=POOL_SIZE, open=True, timeout=CONNECT_TIMEOUT_SECONDS, name="mula",
            kwargs={"row_factory": dict_row, "options": connection_options(SCHEMA)},
        )
    return _pool


@contextmanager
def database():
    """One connection from the pool, inside one transaction; rows are dicts."""
    with pool().connection() as connection:
        with connection.transaction():
            yield connection


def connect(url: str | None = None, schema: str | None = None, autocommit: bool = False) -> psycopg.Connection:
    """A standalone connection outside the pool, for migrations and scripts."""
    if url is None:
        url = DATABASE_URL
    if schema is None:
        schema = SCHEMA
    if not url:
        raise DatabaseNotConfigured("MULA_DATABASE_URL is not set.")
    return psycopg.connect(url, row_factory=dict_row, options=connection_options(schema), autocommit=autocommit,
                           connect_timeout=CONNECT_TIMEOUT_SECONDS)


def alembic_config(url: str, schema: str) -> Config:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS))
    config.attributes["url"] = url
    config.attributes["schema"] = schema
    return config


def migrate(url: str | None = None, schema: str | None = None, revision: str = "head") -> None:
    """Bring the schema to an Alembic revision, the latest by default. Idempotent.

    Runs with the table owner's login (MIGRATION_URL). Only the migration step and tests call it;
    the running app does not."""
    if url is None:
        url = MIGRATION_URL
    if schema is None:
        schema = SCHEMA
    if not url:
        raise DatabaseNotConfigured(
            "MULA_DATABASE_URL is not set. Add it to server/.env.hermes (see server/README.md, 'Database')."
        )
    config = alembic_config(url, schema)
    refuse_unknown_revision(config, url, schema)
    command.upgrade(config, revision)


def latest_revision() -> str:
    """The newest revision in server/migrations (the head)."""
    return ScriptDirectory.from_config(alembic_config("", SCHEMA)).get_current_head()


def ensure_current(url: str | None = None, schema: str | None = None) -> None:
    """Refuse to serve unless the schema is at the latest revision. Read-only, so the app's
    row-only login can run it; the migration step (MIGRATE_COMMAND) is what changes the schema."""
    if url is None:
        url = DATABASE_URL
    if schema is None:
        schema = SCHEMA
    if not url:
        raise DatabaseNotConfigured(
            "MULA_DATABASE_URL is not set. Add it to server/.env.hermes (see server/README.md, 'Database')."
        )
    refuse_unknown_revision(alembic_config(url, schema), url, schema)
    recorded = recorded_revision(url, schema)
    latest = latest_revision()
    if recorded == latest:
        return
    if recorded is None:
        state = "has no tables yet"
    else:
        state = f"is at revision {recorded}, not {latest}"
    raise SchemaNotCurrent(
        f"The database schema '{schema}' {state}. Run the migration step first: {MIGRATE_COMMAND} "
        "(./run.sh and the Docker start script run it for you). See server/README.md, 'Database'."
    )


def recorded_revision(url: str, schema: str) -> str | None:
    """The revision in the schema's alembic_version table, or None for a schema never migrated."""
    with connect(url, schema, autocommit=True) as connection:
        table = connection.execute("SELECT to_regclass('alembic_version') AS name").fetchone()["name"]
        if table is None:
            return None
        row = connection.execute("SELECT version_num FROM alembic_version").fetchone()
    if row is None:
        return None
    return row["version_num"]


def refuse_unknown_revision(config: Config, url: str, schema: str) -> None:
    """Stop with a clear message instead of Alembic's "Can't locate revision" when the schema was
    built by the old revisions (for example 0016_linked_agents) that 0001_baseline replaced."""
    recorded = recorded_revision(url, schema)
    if recorded is None:
        return
    known = {script.revision for script in ScriptDirectory.from_config(config).walk_revisions()}
    if recorded in known:
        return
    raise SchemaFromOldMigrations(
        f"The database schema '{schema}' is at revision {recorded}, from the migrations that "
        "0001_baseline replaced. It can't be upgraded: recreate the database (or drop and recreate "
        f"the schema), then run the migration step ({MIGRATE_COMMAND}). See server/README.md, 'Database'."
    )


def downgrade(url: str, schema: str, revision: str) -> None:
    """Take the schema back to an earlier revision ("base" drops every table); tests use this."""
    command.downgrade(alembic_config(url, schema), revision)


def reachable(url: str | None = None) -> bool:
    """Whether the server answers at all; used by the launcher and the readiness message."""
    try:
        with connect(url, "public", autocommit=True) as connection:
            connection.execute("SELECT 1")
    except (psycopg.Error, DatabaseNotConfigured):
        return False
    return True
