# Mula / LARAS

Mula is a workspace for small businesses: projects, shared chats, a Board, Memory and ICM
workspaces. LARAS remains the underlying system name.

```text
Next.js app → LARAS FastAPI → Claude Code (this computer, or a teammate's through Mula Connect)
```

The app has simple username/password accounts. Passwords are hashed and login sessions use private cookies; accounts, projects and the visible chat history are stored in a PostgreSQL database (see `server/README.md`, "Database").

Each project chat is a real Claude Code session (`server/src/features/claude_code`): slash commands, skills, tools and resumable history behave as in a terminal, and Mula is the interface. Teammates share a project's chats live. Mula Connect lets each person answer with their own Claude, ChatGPT or a local model (`server/src/features/connect/README.md`). Until 2026-12-03 chats ran on the Hermes agent runtime with built-in Operator and Forecasting agents; that runtime and its agents were removed (migration `0018_remove_runtime_agents`).

## Architecture

See [the Mula harness architecture](docs/architecture/mula-harness.md) (historical: it describes the removed Hermes runtime; the account boundary, storage and memory parts still hold).

The project groups application code by feature:

```text
LARAS/
├── public/                     # Static assets, including the Mula logo
├── src/
│   ├── app/                     # Next.js routes, layout and API entry points
│   ├── common/
│   │   ├── components/          # Shared UI components
│   │   ├── hooks/               # Shared hooks
│   │   ├── services/            # Shared server proxy
│   │   ├── styles/              # Global styles and theme
│   │   └── tests/
│   └── features/
│       ├── auth/                # Account UI and public index.ts
│       ├── operator/            # Core visualizer, streaming and tests
│       ├── voice/               # Speech playback and tests
│       ├── memory/              # Editable categorized notes and retrieval inspector
│       ├── catalogue/           # Prototype catalogue of agents and apps (mock data)
│       ├── apps/                # Prototype My apps: added apps, their connection and actions
│       ├── project/             # The project chat
│       ├── chats/               # A project's chats
│       ├── board/               # The project Board
│       ├── workspaces/          # ICM workspaces
│       └── workspace/           # The account's projects and assistant
├── server/                     # Separate Python service
│   ├── src/
│   │   ├── main.py
│   │   ├── common/
│   │   └── features/            # Auth, chat, Claude Code, Connect, Board, memory, voice, …
│   ├── tests/
│   └── scripts/
├── scripts/                    # Whole-app launcher
├── docs/
└── .runtime/                   # Private configuration and durable state
```

Client features expose their public APIs through `index.ts`; server features expose their integration surfaces through `__init__.py`. Keep feature-specific components, services and tests with their feature. Put code in `common` when multiple features need it. Next.js routing remains in `src/app`, while feature implementations live in `src/features`.

The client application now lives at the repository root, with top-level `public/` and `src/`. The Python service lives in `server/`. Restart existing processes after this move. The one-line launcher, ports, HTTP endpoints and account database remain compatible. Manual server startup now uses `src.main:app`.

## Run

After the one-time setup in [backend setup](server/README.md), start everything with one line from any Terminal location:

```sh
bash /Users/rafa/Desktop/LARAS/run.sh
```

From the project folder, `./run.sh` works too. It makes sure the database answers, then starts FastAPI and the frontend, waits for them to become reachable, and opens http://127.0.0.1:3000. Existing services are reused. Leave this Terminal open; Ctrl+C stops only services started by this launcher. Logs are written under `.runtime/logs`. Use `./run.sh --no-open` to skip opening the browser. `./run-claude-chat.sh` does the same after checking that Claude Code is installed and logged in, and lets the app start Mula Connect on this computer.

### Just cloned the repo? Use the shared backend

| On | Run |
|---|---|
| macOS, Linux, WSL, Git Bash | `./run-remote.sh` |
| Windows (PowerShell, cmd, or double-click) | `run-remote.cmd` |
| Anywhere | `npm run remote` |

All three run `scripts/run-remote.mjs` (plain Node.js): it checks the shared Mula backend (HTTPS, `DEFAULT_REMOTE_URL` in that file), installs the frontend on the first run, starts it pointed at that backend, and opens http://127.0.0.1:3000. Nothing else is needed on your computer: no database, Python, model or SSH key, only Node.js 20+. Creating an account needs an invite code from whoever runs the backend. `MULA_REMOTE_URL=https://<host>` points it at another Mula backend; `--no-open` skips the browser. If your network intercepts HTTPS (an office or campus firewall such as FortiGate answers with its own certificate), it connects through an SSH tunnel instead when this computer has the VPS key (`~/.ssh/mula_vps`, or `MULA_VPS_KEY`; `MULA_VPS=user@host` for another backend), and otherwise says what to try.

### Backend on a VPS

When the backend runs on a VPS (`docker-compose.vps.yml`), use `./run-vps.sh ubuntu@<vps-ip>` instead. It starts the SSH tunnel (`scripts/vps-tunnel.sh`) and the frontend, waits for both, and opens http://127.0.0.1:3000; Ctrl+C stops both. Add `--no-open` to skip the browser. Set `MULA_VPS=ubuntu@<vps-ip>` to leave out the address. Don't run it together with `./run.sh`: both need port 8000.

The launcher uses the existing installation; it reports missing setup instead of downloading dependencies during every launch. If an old backend is still running without account endpoints, stop that Terminal first so port 8000 becomes available.

### Connecting your Claude or ChatGPT

**Settings → Coding agents → Connect** links your Claude or ChatGPT login and adds Mula's tools to Claude Code or Codex, without making or pasting a key. On Mula running on your own computer it happens with the click. On the hosted site you get one line to paste in Terminal (a one-time code, valid 10 minutes); it needs git, Python 3.11+ and Claude Code or Codex signed in, and sets Mula up in `~/Mula`. Details: `server/src/features/connect/README.md`.

## Pages and projects

- `/` is the public landing page: "MULA Demo" on black with Log in, Get started and Go to Mula Workspace; `/login` and `/register` sign in or create an account and go to `/workspace`.
- `/workspace` lists the account's **projects**. Each project is a separate business with its own chats, Board, memory and apps; a project with no name shows as "Untitled project" until it is renamed. Invite teammates and a GitHub connection are marked "Coming soon".
- The workspace's **assistant** (the orchestrator) is the owner's own, across projects. The first time, it asks a few skippable questions and writes the answers to the owner's `USER.md` (`.runtime/users/<account>/USER.md`, never shared with teammates), then offers a personality (tone, formality, English or Bahasa Indonesia, emoji). It has no chat of its own: open a project to chat. `/settings` edits both and restarts the questions.
- A project's pages live under `/projects/<id>/` (Chats, Board, Agents (ICM workspaces), Catalogue, My apps, Memory). The top-left of every project page shows the project's name and switches projects. The older addresses (`/memory`, `/agents`, …) open the same page in the first project.

The browser tells the server which project a call is for in the `X-Mula-Project` header; the server checks that the signed-in account belongs to it (`server/src/features/workspaces/`).

## Workspace and AI voice

### CSV attachments

Use **Attach CSV** beside the chat input, or drop a CSV onto the composer. Ask a question with it, or send the file alone for a summary. Remove a selected file before sending to change your mind. Failed requests restore the attachment for retry. Each account's saved chat shows the filename and parsed row/column counts.

The server parses UTF-8 CSV using the Python standard library, including quoted cells, multiline values, a UTF-8 BOM, and comma/semicolon/tab/pipe delimiters. The first CSV record is the header; empty lines and subsequent blank rows are ignored. Blank headers receive names such as `Column 2`, and duplicate headers receive suffixes such as `Sales (2)`, preserving any existing names. Adjustments are shown in the attachment label and supplied with the message. Every data row must have the same width. One file per message is supported, up to 50,000 bytes, 500 data rows, 40 columns, 2,000 characters per cell and 24,000 characters of prepared context. Files exceeding a limit are rejected before any rows reach the model; they are never silently sampled.

The parsed table goes to the chat with the question; CSV cells and formulas are treated as data. Original files are not stored in a file library. Their parsed contents live in the chat's session and may be lost when it is compacted; reattach the CSV if the original rows are needed again. Only attachment labels are stored in the app's visible chat records.

Restart the running server after updating so it loads the new `csv_file` chat field.

The look is quiet and monochrome, with no colour accent: light by default and dark when the device prefers it. The `--accent` tokens are greys of the ink, used for focus rings, selected states and links. Every colour is a token in `src/common/styles/globals.css` (`--background`, `--ink`, `--accent`, …), and the pages and the chat orb all draw from those tokens, so nothing hardcodes a theme. Surfaces are separated by space and a soft shadow rather than lines (dark mode gives cards a faint edge instead). The typeface is Geist, bundled at build time through `next/font` (the first build needs network access to fetch it). Motion is deliberate and quiet: every control eases the same way and lifts on hover, text shimmers while Mula is preparing something, and the status dot pulses while audio is live. The workspace is the orb in a faint dawn halo, one welcome line, the status line, the conversation and a single composer pill; voice settings live in a small menu inside the pill. The core breathes and counter-rotates while idle, with additional movement driven by the actual playback waveform through Web Audio; reduced-motion preferences keep everything still. Reports and My website remain marked as upcoming.

Voice mode reads each newly completed answer aloud. Select **Chat** or the speaker/mute button to stop audio immediately and disable automatic speech. This preference is remembered in this browser. Existing history is never read automatically; **Play reply** replays an answer when voice is enabled. Sending another message, signing out or hiding the tab stops current playback. The microphone button provides separate speech-to-text input; the speaker/mute button controls AI voice output.

After updating from the text-only version, restart the running backend before using voice; the launcher deliberately reuses existing services, so an old process will not load the new speech endpoint automatically.

The initial free provider is macOS's built-in `say` engine on the backend machine, using its configured system voice. No paid API, model download or new dependency is required. Audio is generated in a private temporary directory, returned as uncached WAV through the authenticated `/api/speech` proxy, and deleted after generation. The frontend removes code/Markdown syntax and splits long answers into chunks; each speech request is limited to 1,200 characters, one synthesis job per backend process, with a 30-second generation timeout. Muting cancels client requests and playback; an already running server job can finish within that bound if its connection closes. Replies remain readable if voice fails.

This provider needs **a macOS backend**; browsers on other devices can use that backend. A Linux/GPU production deployment needs a replacement speech provider. The endpoint does not forward conversation text to a third-party TTS service. Speech starts after the text reply completes, and long replies may pause between chunks. Browser audio permission is unlocked by Send/Voice/Play reply interactions.

## Verify

```sh
cd server
.venv/bin/python -m unittest discover -s . -t . -v
```

```sh
# From the repository root
npm run typecheck
npm test
npm run build
```

Optional UI regression: with a preview running on port 3001 and Playwright available, `node src/features/workspace/tests/browser.spec.mjs` and `node src/features/landing/tests/browser.spec.mjs` fake the API and need only the frontend. `MULA_TEST_URL` overrides the preview address, `MULA_PLAYWRIGHT_MODULE` can point to an existing Playwright module, and `MULA_BROWSER_PATH` can select an installed browser. On a `next dev` preview, use `http://localhost:<port>` rather than `127.0.0.1`: Next blocks its dev resources for other origins and the page won't hydrate.

The backend tests replay recorded Claude Code sessions (`server/src/features/claude_code/tests`); they do not substitute for a live Claude Code test.

## Deployment boundary

This version provides local accounts, server-enforced project membership and teammates added by username. Password recovery is not implemented yet. For HTTPS hosting, set `LARAS_SECURE_COOKIES=true` and protect the database (see `docker/README.md`).

## Inspectable memory

Open **Memory** to browse and edit the project's notes and facts. Since the Hermes runtime was removed (2026-12-03), chats don't read or write this store; it is the owner's own notes. Nothing is inferred into it from ordinary messages or CSVs.

See [memory files, RAG and SQLite inspection](docs/memory-and-sqlite.md) for the full tree, retrieval limits, manual editing, and copyable read-only SQL queries. Application data is in PostgreSQL (see `server/README.md`); each project's memory lives in `.runtime/workspaces/<project-id>/memory/`. Restart the running server to load the memory endpoints.

## Speech-to-text input

Click the microphone beside the chat input, allow microphone access, and speak. Choose **English** or **Bahasa Indonesia** with the Speech language selector; this preference is remembered in the browser. Interim words appear in a separate preview, while finalized speech appends to the current draft. Existing typed text stays editable. Click the microphone again to stop, review or edit the draft, then press **Send**. Dictation never sends messages automatically, and Send is disabled until recording finishes.

Starting dictation stops AI speech to avoid feedback. Leaving the tab, signing out, or navigating away cancels recording. Permission denial, missing microphones, no speech and recognition-service failures produce actionable messages. The 8,000-character message limit also applies to dictation. Unsupported browsers keep typed chat available with an explanation beside the disabled microphone.

This initial implementation uses the browser’s Web Speech `SpeechRecognition` / `webkitSpeechRecognition` API, requiring browser support and a secure context (HTTPS or localhost). No API key or new package is required. Some browsers send audio to an online recognition service, so recognition may need internet access and is not guaranteed to run on the device. Mula does not upload microphone recordings to its backend; only the reviewed text is sent when you press Send. See [MDN’s SpeechRecognition documentation](https://developer.mozilla.org/en-US/docs/Web/API/SpeechRecognition) for browser/service limitations.

The optional `src/features/voice/tests/browser.spec.mjs` check uses a simulated recognition engine to exercise the dictation UI, cancellation, permission errors and mobile layout. Set `MULA_PLAYWRIGHT_MODULE`, `MULA_BROWSER_PATH` and `MULA_TEST_URL` as needed, as with the workspace browser check. It does not measure real microphone transcription accuracy.

## Live conversation

Click **Start live conversation** for hands-free turns. Speak, then pause for about 1.4 seconds after the last recognition update. The app finalizes your transcript and submits it automatically. Mula begins speaking completed sentences or longer phrases as text tokens arrive, without waiting for the full answer. When both generation and playback finish, the microphone listens for your next turn.

The microphone pauses while Mula is responding to avoid hearing its own output. Tap the microphone (**Interrupt and speak**) to cancel the current reply and speak again. While listening, tap it to finish your spoken turn immediately. **End live conversation**, switching to Chat/muting, Stop reply, Stop audio, hiding the tab, signing out, or leaving the page ends the session. Permission, model and TTS failures stop the loop with an explanation; there is no background auto-retry. A 20-second no-speech timeout also pauses the session. The live mode is an explicit opt-in and is not restored on refresh.

Live conversation enables AI voice output and sends finalized speech without a separate Send click. Any existing draft is included with the first spoken turn, but it is never submitted without actually hearing speech. Draft editing and new CSV selection are disabled during a live session; end the session to edit or attach a file. Normal typing and microphone dictation retain their review-before-Send behavior.

This is a turn-based pipeline using browser recognition, the chat's text streaming and the existing macOS TTS provider. It is not a full-duplex audio model: spoken barge-in while the AI is playing is not enabled, and interruption uses the microphone control. Browser recognition may use an online vendor service, and audible response time depends on recognition finalization, model speed, and TTS. Speech synthesis is requested per segment, so short gaps may occur. Markdown code blocks are omitted from spoken segments, and pending text/audio is discarded when a turn is interrupted.

Unit checks for this loop are in `src/features/voice/tests/liveConversation.test.mjs`. The optional `live.browser.spec.mjs` check in the same directory uses simulated microphone/model input and real local TTS to verify automatic turns, speech before text completion, interruption and mobile layout. It requires an isolated server with TTS on port 8001 and a preview targeting that server on port 3001; override `MULA_TEST_URL`, `MULA_PLAYWRIGHT_MODULE` and `MULA_BROWSER_PATH` as needed. It creates a temporary account in that server's database and does not test real microphone recognition accuracy.
