#!/usr/bin/env bash
# Starts Mula with every project chat answered by the Claude Code CLI on this computer (your own
# `claude` login) instead of the Mula runtime. Same as `MULA_CHAT_RUNTIME=claude-code ./run.sh`.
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
export MULA_CHAT_RUNTIME=claude-code
exec "$project_dir/run.sh" "$@"
