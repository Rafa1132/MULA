#!/usr/bin/env bash
# Starts Mula with every project chat answered by the Claude Code CLI on this computer (your own
# `claude` login) instead of the Mula runtime. Hermes and Ollama are NOT started, so the Board,
# Forecasting and Customer Service are unavailable. Add --with-hermes to start them too.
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
args=("--no-hermes")
others=()
for argument in "$@"; do
  if [ "$argument" = "--with-hermes" ]; then
    args=()
  else
    others+=("$argument")
  fi
done
export MULA_CHAT_RUNTIME=claude-code
# The web app runs on this computer, so it may start Mula Connect here by itself ("Connect this
# computer"; src/features/connect/server/local-helper.ts). Hosted copies never set this.
export MULA_LOCAL_CONNECT=true
exec "$project_dir/run.sh" ${args[@]+"${args[@]}"} ${others[@]+"${others[@]}"}
