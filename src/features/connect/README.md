# Mula Connect (web app)

- **Settings → Connect a computer** (`ConnectComputers`): make a key for each computer you use (shown once, with the commands to start the helper; the key is typed in hidden, never put on a command line), see which keys are in use, and revoke one.
- **Teammates panel → "Run Claude on each person's own computer"** (`ConnectSwitch`, owner only): the project's switch.

Server side and the helper: `server/src/features/connect/README.md`. Proxy routes: `src/app/api/connect/keys`, `src/app/api/project/connect`. The helper talks to the Mula server directly, not through this app.

## Connect this computer (one click, no key to copy)

When Mula runs on your own computer (`./run-remote.sh` or `./run-claude-chat.sh`, which set `MULA_LOCAL_CONNECT=true`), the web app starts the helper itself (`server/local-helper.ts`, route `src/app/api/local-connect`):

- **Automatically** when you open a chat in a project that runs Claude on each person's computer, and **on click** of "Connect this computer" in Settings or under the chat's "Open Mula Connect" message.
- It makes a key with your sign-in (labelled "<computer name> (automatic)"), keeps it in `.runtime/connect/<username>.key` (owner-only, git-ignored), reuses it next time, and makes a new one if it was revoked. The key never reaches the browser, a log or a command line.
- The helper runs as a child of the web app (log: `.runtime/logs/connect.log`) and stops with it.
- Only this computer's own page may ask: the request must be to `127.0.0.1`/`localhost`, a change must come from that page (Origin), and you must be signed in. A hosted copy of the web app never sets `MULA_LOCAL_CONNECT`, so it can't start programs.
