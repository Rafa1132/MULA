#!/usr/bin/env bash
# One-click Connect for the hosted Mula site. Settings → Coding agents → Connect gives one line:
#   curl -fsSL <mula>/api/connect/connect.sh | bash -s -- <code> <claude|codex>
# On this computer it:
#   1. checks git, Python 3.11+ and Claude Code or Codex;
#   2. sets up Mula in ~/Mula (MULA_DIR), or updates the copy already there;
#   3. trades the one-time code for this computer's Mula Connect key (kept owner-only in
#      .runtime/connect/<username>.key, never on a command line);
#   4. runs `mula_connect.py --setup`: links your login and adds Mula's tools to Claude Code or Codex;
#   5. starts Mula Connect in the background (it doesn't restart after a reboot; run this again then).
# The server fills in its own address below when it serves this file (connect/routes.py).
set -euo pipefail

MULA_URL="${MULA_URL:-__MULA_SERVER__}"
MULA_DIR="${MULA_DIR:-$HOME/Mula}"
REPOSITORY="https://github.com/Rafa1132/MULA.git"
BRANCH="icm-implementation"
CODEX_IN_CHATGPT="/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex"

say() { printf '%s\n' "$*"; }
fail() { printf 'Mula: %s\n' "$*" >&2; exit 1; }

if [ "$#" -ne 2 ]; then
  fail "usage: connect.sh <code> <claude|codex>. Copy the whole line from Settings → Coding agents."
fi
CODE="$1"
AGENT="$2"
if ! [[ "$CODE" =~ ^[A-Za-z0-9]{4}-[A-Za-z0-9]{4}$ ]]; then
  fail "that code doesn't look right. Press Connect in Settings for a new line."
fi
if [ "$AGENT" != "claude" ] && [ "$AGENT" != "codex" ]; then
  fail "the agent must be claude or codex."
fi
if ! [[ "$MULA_URL" =~ ^https?://[A-Za-z0-9.:-]+$ ]]; then
  fail "this script doesn't know which Mula server to use. Copy the line from Settings again."
fi

# 1. What this needs already on the computer.
command -v git >/dev/null 2>&1 || fail "git isn't installed. Install it (macOS: xcode-select --install), then paste the line again."
command -v curl >/dev/null 2>&1 || fail "curl isn't installed."
command -v python3 >/dev/null 2>&1 || fail "Python 3 isn't installed. Install Python 3.11 or newer, then paste the line again."
python3 -c 'import sys; sys.exit(int(sys.version_info < (3, 11)))' \
  || fail "Mula needs Python 3.11 or newer; this computer has $(python3 --version 2>&1)."
if [ "$AGENT" = "claude" ]; then
  command -v claude >/dev/null 2>&1 || fail "Claude Code isn't installed. Install it, run claude auth login, then paste the line again."
else
  if ! command -v codex >/dev/null 2>&1 && [ ! -x "$CODEX_IN_CHATGPT" ]; then
    fail "Codex isn't installed. Install it (or the ChatGPT app), run codex login, then paste the line again."
  fi
fi

# 2. Mula's code. An existing folder is only used when it is a Mula checkout.
if [ -e "$MULA_DIR" ]; then
  [ -f "$MULA_DIR/server/scripts/mula_connect.py" ] || fail "$MULA_DIR exists but isn't Mula. Move it, or run with MULA_DIR=<another folder>."
  say "Updating Mula in $MULA_DIR…"
  git -C "$MULA_DIR" pull --ff-only --quiet || say "Couldn't update $MULA_DIR (local changes?); using it as it is."
else
  say "Getting Mula into $MULA_DIR…"
  git clone --quiet --depth 1 --branch "$BRANCH" "$REPOSITORY" "$MULA_DIR"
fi
cd "$MULA_DIR"
PYTHON="$MULA_DIR/server/.venv/bin/python"
if [ ! -x "$PYTHON" ]; then
  say "Setting up Mula's Python (once; takes a minute)…"
  python3 -m venv server/.venv
fi
"$PYTHON" -m pip install --quiet --disable-pip-version-check -r server/requirements.txt

# 3. Trade the code for this computer's key. Files made from here on are owner-only.
umask 077
mkdir -p .runtime/connect .runtime/logs
ANSWER="$(mktemp .runtime/connect/.redeem.XXXXXX)"
trap 'rm -f "$ANSWER"' EXIT
LABEL="$(hostname -s 2>/dev/null || hostname)"
STATUS="$("$PYTHON" -c 'import json, sys; print(json.dumps({"code": sys.argv[1], "label": sys.argv[2][:60]}))' "$CODE" "$LABEL" \
  | curl -sS -o "$ANSWER" -w '%{http_code}' -X POST -H 'Content-Type: application/json' --data @- \
    "$MULA_URL/api/connect/setup-codes/redeem")" || fail "couldn't reach $MULA_URL. Check the connection and try again."
# Python checks the answer and writes the key file itself, so the key never passes through the shell.
USERNAME="$("$PYTHON" - "$ANSWER" "$STATUS" <<'PY'
import json, os, re, sys
path, status = sys.argv[1], sys.argv[2]
try:
    answer = json.load(open(path, encoding="utf-8"))
except ValueError:
    answer = {}
if status != "201":
    sys.exit(f"Mula: {answer.get('detail') or 'the server refused the code (' + status + ').'}")
secret, username = answer.get("secret", ""), answer.get("username", "")
if not re.fullmatch(r"mula_connect_[A-Za-z0-9_-]{20,80}", secret) or not re.fullmatch(r"[a-z0-9_.-]{1,64}", username) or username.startswith("."):
    sys.exit("Mula: the server sent a key this computer can't use.")
key = os.path.join(".runtime", "connect", username + ".key")
handle = os.open(key + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(handle, "w") as stream:
    stream.write(secret + "\n")
os.replace(key + ".new", key)
print(username)
PY
)"
KEY_FILE=".runtime/connect/$USERNAME.key"

# 4. Link the login and add Mula's tools. The key goes in the environment only.
say "Connecting $AGENT for $USERNAME…"
RESULT="$(MULA_CONNECT_KEY="$(cat "$KEY_FILE")" MULA_URL="$MULA_URL" "$PYTHON" server/scripts/mula_connect.py --setup "$AGENT")" \
  || fail "the setup stopped. The message above says why; fix it and paste the line again (press Connect for a new code)."
"$PYTHON" - "$AGENT" "$RESULT" <<'PY'
import json, sys
agent, result = sys.argv[1], json.loads(sys.argv[2].strip().splitlines()[-1])
status = result.get("agents", {}).get(agent, {})
if status.get("linked"):
    print(f"Linked: {status.get('login') or agent}")
else:
    print(f"Not linked: {status.get('problem') or 'unknown reason'}")
for server in result.get("added", []):
    print(f"  added {server['name']} ({server['project']})")
for server in result.get("skipped", []):
    print(f"  skipped {server['name']}: {server['reason']}")
PY

# 5. Keep Mula Connect running for chats and tools. Replace one this script started before.
PID_FILE=".runtime/connect/helper.pid"
if [ -f "$PID_FILE" ]; then
  OLD="$(cat "$PID_FILE")"
  if [[ "$OLD" =~ ^[0-9]+$ ]] && ps -p "$OLD" -o command= 2>/dev/null | grep -q "mula_connect.py"; then
    kill "$OLD" 2>/dev/null || true
  fi
fi
MULA_CONNECT_KEY="$(cat "$KEY_FILE")" MULA_URL="$MULA_URL" \
  nohup "$PYTHON" server/scripts/mula_connect.py >>.runtime/logs/connect.log 2>&1 </dev/null &
echo "$!" >"$PID_FILE"
say "Mula Connect is running (logs: $MULA_DIR/.runtime/logs/connect.log)."
say "It stops when this computer restarts; paste a new line from Settings then."
