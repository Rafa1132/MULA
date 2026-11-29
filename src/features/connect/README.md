# Mula Connect (web app)

- **Settings → Connect a computer** (`ConnectComputers`): make a key for each computer you use (shown once, with the commands to start the helper; the key is typed in hidden, never put on a command line), see which keys are in use, and revoke one.
- **Teammates panel → "Run Claude on each person's own computer"** (`ConnectSwitch`, owner only): the project's switch.

Server side and the helper: `server/src/features/connect/README.md`. Proxy routes: `src/app/api/connect/keys`, `src/app/api/project/connect`. The helper talks to the Mula server directly, not through this app.
