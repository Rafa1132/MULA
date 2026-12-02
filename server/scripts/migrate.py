"""The migration step: bring the application database to the latest Alembic revision.

    server/.venv/bin/python server/scripts/migrate.py

Runs with the login that owns the tables: `MULA_MIGRATION_URL`, or `MULA_DATABASE_URL` when that
is empty (a local database with one login). The running app no longer migrates; it only checks
that the schema is current and refuses to start otherwise, so its own login can be one that only
reads and writes rows (`mula_app`). `./run.sh` and `docker/api-start.sh` run this before the app.

Settings come from the process environment first, then `server/.env.hermes`. It prints the
revision and never prints a connection string. Exit status 1 when it can't migrate.
"""
import os
from pathlib import Path
import sys

from dotenv import dotenv_values

BACKEND = Path(__file__).resolve().parents[1]
ENV_FILE = BACKEND / ".env.hermes"
SETTINGS = ("MULA_DATABASE_URL", "MULA_MIGRATION_URL", "MULA_DATABASE_SCHEMA")


def load_settings() -> None:
    """Fill the database settings from the env file, without overriding the environment.
    Must run before src.common is imported, which reads them once at import time."""
    if not ENV_FILE.is_file():
        return
    values = dotenv_values(ENV_FILE)
    for name in SETTINGS:
        value = values.get(name)
        if value and not os.environ.get(name):
            os.environ[name] = value


def main() -> int:
    load_settings()
    sys.path.insert(0, str(BACKEND))
    from src.common import database  # noqa: E402  (after the settings are in the environment)

    try:
        database.migrate()
        revision = database.recorded_revision(database.MIGRATION_URL, database.SCHEMA)
    except (database.DatabaseNotConfigured, database.SchemaFromOldMigrations) as error:
        print(f"Migration step: {error}", file=sys.stderr)
        return 1
    except Exception as error:
        # The message of a driver error can contain the host; the type is enough to start from.
        print(f"Migration step failed: {type(error).__name__}. Check MULA_MIGRATION_URL (or "
              "MULA_DATABASE_URL) and that PostgreSQL is reachable.", file=sys.stderr)
        return 1
    print(f"Database schema '{database.SCHEMA}' is at revision {revision}.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
