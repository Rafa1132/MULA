#!/usr/bin/env bash
# Start the backend in the api container.
set -euo pipefail

APP=/app

if [ -z "${MULA_DATABASE_URL:-}" ]; then
  echo "mula-api: MULA_DATABASE_URL is empty. Check server/.env." >&2
  exit 1
fi

# server/.env points at the database on the Mac (127.0.0.1); inside compose it is "postgres".
# A hosted database (Neon) has its own host name, which these replacements leave alone.
if [ -n "${MULA_DATABASE_HOST:-}" ]; then
  MULA_DATABASE_URL="${MULA_DATABASE_URL//@127.0.0.1:/@${MULA_DATABASE_HOST}:}"
  MULA_DATABASE_URL="${MULA_DATABASE_URL//@localhost:/@${MULA_DATABASE_HOST}:}"
  export MULA_DATABASE_URL
  if [ -n "${MULA_MIGRATION_URL:-}" ]; then
    MULA_MIGRATION_URL="${MULA_MIGRATION_URL//@127.0.0.1:/@${MULA_DATABASE_HOST}:}"
    MULA_MIGRATION_URL="${MULA_MIGRATION_URL//@localhost:/@${MULA_DATABASE_HOST}:}"
    export MULA_MIGRATION_URL
  fi
fi

cd "$APP/server"
# The migration step runs with the table owner's login (MULA_MIGRATION_URL, or MULA_DATABASE_URL);
# the backend itself only checks that the schema is current. A failure stops the container here.
echo "mula-api: migrating the database"
python3 scripts/migrate.py
echo "mula-api: starting the backend"
# 0.0.0.0 inside compose's own network, where the web container reaches api:8000. On a VPS the
# container shares the host's network (docker-compose.vps.yml), and MULA_API_HOST=127.0.0.1 keeps the
# backend off the public internet: only Caddy and the SSH tunnel reach it (scripts/vps-tunnel.sh).
# exec, so Docker's stop signal reaches uvicorn directly.
exec python3 -m uvicorn src.main:app --host "${MULA_API_HOST:-0.0.0.0}" --port 8000
