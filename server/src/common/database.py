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

- `MULA_SYSTEM_DATABASE_URL` is the login for the few steps that run before anyone is known or
  with no user at all: sign-in, checking a key, the OAuth flow, incoming WhatsApp webhooks. In
  production it is `mula_system`, which row-level security does not apply to. Empty means the
  same as `MULA_DATABASE_URL`.

Who is asking (the groundwork for row-level security): sign-in and key checks call `act_as` with
the account, and every `database()` transaction then tells PostgreSQL with
`set_config('mula.account_id', <id>, true)`. The `true` limits it to that one transaction, so a
pooled connection never carries one person's identity into another person's query. Entry points
with no user call `act_as_system()`, and their transactions use the system login instead.
`system_database()` is one transaction on the system login, for a lookup made before anyone is
known. Nothing is enforced yet: the tables have no row-level rules (see
server/README.md, 'Database').

The app never changes the schema. At startup it only checks that the schema is at the latest
revision (`ensure_current`) and refuses to start otherwise. Passwords never leave the
environment file. `MULA_DATABASE_SCHEMA` (default `public`) lets tests and rehearsals run in a
schema of their own on the same server.
"""
from contextlib import contextmanager
from contextvars import ContextVar
import logging
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
import psycopg
from psycopg import sql
from psycopg.errors import UniqueViolation  # noqa: F401  (re-exported for callers)
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb  # noqa: F401  (re-exported for callers)
from psycopg_pool import ConnectionPool

from .config import MULA_DATABASE_SCHEMA, MULA_DATABASE_URL, MULA_MIGRATION_URL, MULA_SYSTEM_DATABASE_URL

logger = logging.getLogger(__name__)
BACKEND = Path(__file__).resolve().parents[2]
MIGRATIONS = BACKEND / "migrations"
POOL_SIZE = 10
CONNECT_TIMEOUT_SECONDS = 10
MIGRATE_COMMAND = "server/.venv/bin/python server/scripts/migrate.py"

DATABASE_URL = MULA_DATABASE_URL
# The table owner's login for migrations; falls back to the app's login (one local login).
MIGRATION_URL = MULA_MIGRATION_URL or MULA_DATABASE_URL
# The login for work with no user (sign-in, key checks, webhooks); falls back to the app's login.
SYSTEM_URL = MULA_SYSTEM_DATABASE_URL or MULA_DATABASE_URL
SCHEMA = MULA_DATABASE_SCHEMA
_pool = None
_system_pool = None

# Who the current request acts as: an account id, SYSTEM, or None (nobody known yet). A ContextVar
# follows the request into the worker threads FastAPI runs routes in, and never into another
# request. It must be set from async code (an async dependency or route) or inside the same call
# that then uses the database: a plain `def` dependency runs on a copy of the context, so a value it
# sets is gone before the route runs.
SYSTEM = "<system>"
ACTING_AS: ContextVar[str | None] = ContextVar("mula_acting_as", default=None)
# The PostgreSQL setting row-level rules will read: current_setting('mula.account_id', true).
ACCOUNT_SETTING = "mula.account_id"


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


def configure(url: str, schema: str = "public", migration_url: str | None = None,
              system_url: str | None = None) -> None:
    """Point this process at another database or schema (tests, scripts). Closes the open pools.
    Migrations use `migration_url` and work with no user `system_url`; each is the same URL when
    not given."""
    global DATABASE_URL, MIGRATION_URL, SYSTEM_URL, SCHEMA
    close()
    DATABASE_URL = url
    if migration_url:
        MIGRATION_URL = migration_url
    else:
        MIGRATION_URL = url
    if system_url:
        SYSTEM_URL = system_url
    else:
        SYSTEM_URL = url
    SCHEMA = schema


def close() -> None:
    global _pool, _system_pool
    if _pool is not None:
        _pool.close()
        _pool = None
    if _system_pool is not None:
        _system_pool.close()
        _system_pool = None


def new_pool(url: str, name: str) -> ConnectionPool:
    if not url:
        raise DatabaseNotConfigured(
            "MULA_DATABASE_URL is not set. Add it to server/.env (see server/README.md, 'Database')."
        )
    # autocommit: transactions are started explicitly by `transaction()`, never implicitly by psycopg.
    # check: Neon closes connections that sit idle, so a pooled connection can be dead by the time a
    # request takes it ("SSL connection has been closed unexpectedly"). The pool tests each one with a
    # quick query before handing it out and replaces a dead one; one round trip per request.
    return ConnectionPool(
        url, min_size=0, max_size=POOL_SIZE, open=True, timeout=CONNECT_TIMEOUT_SECONDS, name=name,
        check=ConnectionPool.check_connection,
        kwargs={"row_factory": dict_row, "options": connection_options(SCHEMA), "autocommit": True},
    )


def pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        _pool = new_pool(DATABASE_URL, "mula")
    return _pool


def system_pool() -> ConnectionPool:
    """The system login's pool; the app's own pool when both are the same login (local, tests)."""
    global _system_pool
    if SYSTEM_URL == DATABASE_URL:
        return pool()
    if _system_pool is None:
        _system_pool = new_pool(SYSTEM_URL, "mula-system")
    return _system_pool


def act_as(account_id: str) -> None:
    """The rest of this request acts as this account: its transactions say so to PostgreSQL.
    Called once the account is known (a session cookie, a key)."""
    if not account_id:
        raise ValueError("act_as needs an account id.")
    ACTING_AS.set(account_id)


def act_as_system() -> None:
    """The rest of this request has no user (a webhook from Meta, say): its transactions use the
    system login. Only for entry points that check the caller some other way, such as a signature."""
    ACTING_AS.set(SYSTEM)


def acting_as() -> str | None:
    """The account this request acts as, SYSTEM, or None when nobody is known yet."""
    return ACTING_AS.get()


@contextmanager
def database():
    """One connection from the pool, inside one transaction; rows are dicts.

    The transaction carries who the request acts as (see `act_as`). With nobody known it carries
    nothing, which row-level rules will treat as "no rows"; work that runs before anyone is known
    uses `system_database()` instead."""
    acting = acting_as()
    if acting == SYSTEM:
        with transaction(system_pool()) as connection:
            yield connection
        return
    with transaction(pool(), acting) as connection:
        yield connection


@contextmanager
def system_database():
    """One transaction on the system login, for a lookup made before anyone is known: a session
    cookie, a key or a username at sign-in. Row-level rules don't apply to it, so keep each use to
    the lookup itself and act as the account it finds for everything after."""
    with transaction(system_pool()) as connection:
        yield connection


@contextmanager
def transaction(source: ConnectionPool, account_id: str | None = None):
    """One transaction on a pooled connection, carrying `account_id` when given.

    Pooled connections are in autocommit mode (see `new_pool`), so psycopg sends nothing on its
    own. Without an account, `connection.transaction()` sends BEGIN and COMMIT as usual. With one,
    BEGIN and `set_config(..., true)` go out as one statement string, one round trip, and the
    transaction ends here with COMMIT, or ROLLBACK on any exception. Sent separately they would
    cost one more round trip per transaction (about 25 ms to Neon in Singapore; psycopg's pipeline
    mode measured slower still). `true` keeps the account to this transaction only, so the pooled
    connection doesn't carry it into the next one."""
    with source.connection() as connection:
        if account_id is None:
            with connection.transaction():
                yield connection
            return
        start = sql.SQL("BEGIN; SELECT set_config({}, {}, true)").format(
            sql.Literal(ACCOUNT_SETTING), sql.Literal(account_id))
        # No parameters, so both statements go in one simple query; the values are quoted by psycopg.
        connection.execute(start)
        try:
            yield connection
        except BaseException:
            rollback_after(connection)
            raise
        connection.execute("COMMIT")


def rollback_after(connection: psycopg.Connection) -> None:
    """Roll back after the caller's exception. If ROLLBACK itself fails (the connection broke), the
    caller's exception is the one worth raising: log this one, and the pool discards the broken
    connection when it comes back."""
    try:
        connection.execute("ROLLBACK")
    except psycopg.Error as error:
        logger.warning("database: ROLLBACK failed after an error (%s); the connection is discarded", type(error).__name__)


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
            "MULA_DATABASE_URL is not set. Add it to server/.env (see server/README.md, 'Database')."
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
            "MULA_DATABASE_URL is not set. Add it to server/.env (see server/README.md, 'Database')."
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
