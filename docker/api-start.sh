#!/usr/bin/env bash
# Start the backend in the api container.
set -euo pipefail

APP=/app

if [ -z "${MULA_DATABASE_URL:-}" ]; then
  echo "mula-api: MULA_DATABASE_URL is empty. Check server/.env." >&2
  exit 1
fi

# server/.env points at the database on the Mac (127.0.0.1); inside compose it is "postgres".
if [ -n "${MULA_DATABASE_HOST:-}" ]; then
  MULA_DATABASE_URL="${MULA_DATABASE_URL//@127.0.0.1:/@${MULA_DATABASE_HOST}:}"
  MULA_DATABASE_URL="${MULA_DATABASE_URL//@localhost:/@${MULA_DATABASE_HOST}:}"
  export MULA_DATABASE_URL
fi

cd "$APP/server"
echo "mula-api: starting the backend"
# 0.0.0.0 inside compose's own network, where the web container reaches api:8000. On a VPS the
# container shares the host's network (docker-compose.vps.yml), and MULA_API_HOST=127.0.0.1 keeps the
# backend off the public internet: only Caddy and the SSH tunnel reach it (scripts/vps-tunnel.sh).
# exec, so Docker's stop signal reaches uvicorn directly.
exec python3 -m uvicorn src.main:app --host "${MULA_API_HOST:-0.0.0.0}" --port 8000
