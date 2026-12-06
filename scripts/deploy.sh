#!/usr/bin/env bash
# Deploy Mula on this server: fetch a commit, rebuild the api and web containers, and wait for
# the backend to answer its health check. Run on the VPS, by hand or from the deploy job.
#
#   scripts/deploy.sh               # deploy origin/main
#   scripts/deploy.sh <commit-sha>  # deploy one commit (use this to roll back)
#
# Secrets are not created here. server/.env and .env.postgres must already exist on the server;
# the deploy job writes them from GitHub Environment secrets before it calls this script.
set -euo pipefail

project_dir="$(cd "$(dirname "$0")/.." && pwd)"
target="${1:-origin/main}"
health_url="http://127.0.0.1:8000/health"
compose=(docker compose -f docker-compose.yml -f docker-compose.vps.yml --profile app)

cd "$project_dir"

# Fail before touching anything if a secrets file is missing.
for file in server/.env; do
  if [ ! -f "$file" ]; then
    echo "deploy: $file is missing. Write the secrets before deploying." >&2
    exit 1
  fi
done

# Refuse to deploy if this checkout has edits or untracked files. Docker builds from the files on
# disk, so a hand edit on the server would ship without anyone seeing it. Gitignored files
# (server/.env) are not listed, so they don't block the deploy.
if [ -n "$(git status --porcelain)" ]; then
  echo "deploy: the server checkout has changes. Nothing was deployed. Files:" >&2
  git status --short >&2
  echo "deploy: move or remove these files, then run the deploy again." >&2
  exit 1
fi

echo "deploy: fetching $target"
git fetch --quiet origin
git checkout --quiet --detach "$target"
echo "deploy: now at $(git rev-parse --short HEAD)"

echo "deploy: rebuilding api and web"
"${compose[@]}" up -d --build api web

# The api container can take a while to start (its healthcheck allows 30s plus a 30s start period).
echo "deploy: waiting for $health_url"
for attempt in $(seq 1 30); do
  if curl -fsS --max-time 2 "$health_url" >/dev/null 2>&1; then
    echo "deploy: healthy after ${attempt} check(s)"
    exit 0
  fi
  sleep 2
done

echo "deploy: the backend did not become healthy. Check: ${compose[*]} logs --tail=100 api" >&2
exit 1
