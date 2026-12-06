# Mula Desktop

Mula as a Mac app. One install gives the web app in its own window, connected to the shared Mula
backend: no Node.js, repository checkout or terminal on the user's computer.

Status: **v1, internal**. Mula Connect (local Claude Code / Codex) is not bundled yet; until it is,
use `run-claude-chat.sh` or the one-line Connect command for that.

## What runs where

| Part | What it does |
|---|---|
| `src/main.mjs` | Electron's main process: checks the backend, starts the web app, opens the window, locks the window down. |
| `src/web-server.mjs` | Runs the Next.js standalone server in an Electron utility process on `127.0.0.1:37210` (another free port if that one is taken). |
| `src/rules.mjs` | The security rules (allowed addresses and permissions) and the status page, without Electron, so they're unit-tested. |
| `scripts/build-web.mjs` | `next build` with `MULA_STANDALONE=1`, then copies the result to `build/web` and fails the build if env files, keys, `.runtime` or backend source would ship. |

The window is ordinary web content: no Node.js, context isolation and the sandbox on, only the web
app's own address. Links elsewhere open in the default browser. Pages get only the microphone (voice
input) and clipboard writes. In the packaged app, Electron fuses turn off running the binary as Node,
`NODE_OPTIONS` and `--inspect`, and turn on cookie encryption and app-archive integrity checks.

## Build and run

From this folder, with the repository's own packages installed (`npm ci` in the repository root):

```bash
npm ci
npm test
npm run build:web      # the web app, into build/web
npm start              # run it with Electron, from the repository
npm run pack           # Mula.app in dist/mac-arm64 (no installer)
npm run dist           # Mula-<version>-arm64.dmg in dist/
```

`MULA_REMOTE_URL=https://<host>` points the app at another Mula backend (HTTPS only; plain HTTP only
for `127.0.0.1` / `localhost`). The web app's log is `~/Library/Logs/Mula/web.log`.

## Limits

- **Apple Silicon Macs only** (`--arm64`).
- **Ad-hoc signed.** It runs on the Mac that built it. Another Mac blocks it as from an unidentified
  developer until someone opens it with right-click → Open. Sharing it outside the team needs an Apple
  Developer ID (about USD 99 a year) and notarization.
- **No SSH fallback.** `run-remote.sh` reaches the backend over SSH on networks that intercept HTTPS;
  this app shows an error there instead.
- The default backend address is repeated from `scripts/run-remote.mjs` (`DEFAULT_REMOTE_URL`); change
  both together.
