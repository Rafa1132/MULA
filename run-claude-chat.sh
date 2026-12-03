#!/usr/bin/env bash
# Starts Mula on this computer, with project chats answered by the Claude Code CLI here (your own
# `claude` login), and lets the web app start Mula Connect on this computer by itself.
# Needs Claude Code installed and logged in: claude auth status
set -euo pipefail
project_dir="$(cd "$(dirname "$0")" && pwd)"
if ! command -v claude >/dev/null 2>&1; then
  echo "Claude Code is not installed (the 'claude' command was not found)." >&2
  exit 1
fi
if ! claude auth status >/dev/null 2>&1; then
  echo "Claude Code is not logged in. Run: claude auth login" >&2
  exit 1
fi
# The web app runs on this computer, so it may start Mula Connect here by itself ("Connect this
# computer"; src/features/connect/server/local-helper.ts). Hosted copies never set this.
export MULA_LOCAL_CONNECT=true
exec "$project_dir/run.sh" "$@"
