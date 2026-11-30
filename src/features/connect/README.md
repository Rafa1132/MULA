# Mula Connect (web app)

- **Settings → Connect a computer** (`ConnectComputers`): make a key for each computer you use (shown once, with the commands to start the helper; the key is typed in hidden, never put on a command line), see which keys are in use, and revoke one.
- **Teammates panel → "Run Claude on each person's own computer"** (`ConnectSwitch`, owner only): the project's switch.

Server side and the helper: `server/src/features/connect/README.md`. Proxy routes: `src/app/api/connect/keys`, `src/app/api/project/connect`. The helper talks to the Mula server directly, not through this app.

## Coding agents: Connect (`LinkedAgents`)

**Settings → Coding agents → Connect** links your Claude or ChatGPT login and adds Mula's tools to Claude Code or Codex (server: `connect/README.md`, "One-click Connect").

- On the local web app it calls `src/app/api/local-connect/agent` (`connectAgent` in `server/local-helper.ts`): it reuses or makes this computer's key, runs `mula_connect.py --setup <agent>` with the key in its environment only (90 s limit), checks the JSON it prints (`setupResult`), and starts the helper. The row then says how many projects got the tools.
- On the hosted site it asks `src/app/api/me/setup-codes` for a one-time code and shows the one line to paste in Terminal, with Copy. The page checks that line's shape (`checkedSetupCode`) before showing it, then checks every 5 s until the agent turns up linked or the code expires.

## Connect this computer (one click, no key to copy)

When Mula runs on your own computer (`./run-remote.sh` or `./run-claude-chat.sh`, which set `MULA_LOCAL_CONNECT=true`), the web app starts the helper itself (`server/local-helper.ts`, route `src/app/api/local-connect`):

- **Automatically** when you open a chat in a project that runs Claude on each person's computer, and **on click** of "Connect this computer" in Settings or under the chat's "Open Mula Connect" message.
- It makes a key with your sign-in (labelled "<computer name> (automatic)"), keeps it in `.runtime/connect/<username>.key` (owner-only, git-ignored), reuses it next time, and makes a new one if it was revoked. The key never reaches the browser, a log or a command line.
- The helper runs as a child of the web app (log: `.runtime/logs/connect.log`) and stops with it.
- Only this computer's own page may ask: the request must be to `127.0.0.1`/`localhost`, a change must come from that page (Origin), and you must be signed in. A hosted copy of the web app never sets `MULA_LOCAL_CONNECT`, so it can't start programs.
