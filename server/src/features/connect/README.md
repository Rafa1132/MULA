# Mula Connect

In a project whose owner turns Connect on, each Claude Code turn runs on the **sender's own computer**, with their own Claude login, on a synced copy of the project's files. The Mula server stays the shared place: accounts, projects, chats (live for everyone, `chats/live.py`) and the **master copy of the files** (the project's working folder, `claude_code/service.working_folder`).

## Pieces

- `keys.py`: **device keys** (`mula_connect_…`), made in Settings, shown once, stored as a SHA-256 hash. At most 10 active per person; revocable. A key acts as its account for the helper's routes only, never for the web app.
- `files.py`: the master copy's **manifest** (path, size, sha256 and a `version` hashed over all of them) and **batch changes** applied only against the current version (409 if anyone changed the files since). Relative paths only; no `..`, no symbolic links (never followed, never synced); `.git`, `node_modules` and similar folders are skipped; 5 MB per file, 5,000 files, 10 MB per batch. Writes are atomic (temporary file, then rename).
- `lease.py`: **one change at a time per project**. A turn that may change files (any mode but Plan only) leases the project to its **job**; a second sender gets 409 ("owner is changing this project's files…"), checked before anything is saved. The helper's activity renews it, and renewing takes a lapsed lease back if nobody else took it; it expires after 120 s without. Because it belongs to the job, an older job of the same person and chat ending late can't free it.
- `jobs.py`: a turn becomes a **job** for the sender's helper and a `RemoteTurn` on the server, which looks like `runner.Turn` (events, decide, interrupt, release, cancel) and sits in `runner.LIVE`, so "still answering", interrupt, Allow / Deny and the kill switch work unchanged. Events from the helper are checked field by field before they reach the chat. The chat is busy until the reply ends; the job (and its lease) lasts until the helper calls finish, after uploading the files. A job is handed only to a helper whose poll is still connected (a helper that quit mid-poll would otherwise swallow it). A job nobody picks up in 30 s, or whose helper goes silent for 90 s, fails with a message in the chat. In memory: one server process.
- `sessions.py`: Claude's **session file** for each chat, uploaded after every turn and handed to the next computer to resume. A chat that last ran on the server offers the server's own session file.
- `projects.py`: the owner's switch (`projects.connect_enabled`).
- `agents.py`: each person's **coding agent** and who may use which (see Rules).
- `chat_models.py`: what the chat-only agents (Local and OpenRouter) share: the prompt from the chat's history and the streamed chat-completions reader.
- `openrouter.py`: the **OpenRouter agent**. A `OpenRouterTurn` looks like `runner.Turn` and streams OpenRouter's answer as the runner's `token` / `result` events.

## Routes

Signed in (web app): `GET/POST /api/connect/keys`, `DELETE /api/connect/keys/{id}`, `GET/PATCH /api/project/connect` (PATCH: owner only).

Device key (`Authorization: Bearer …`, project in `X-Mula-Project`, membership and the switch checked every time): `GET /api/connect/me`, `GET /api/connect/jobs` (long-poll), `POST /api/connect/jobs/{id}/events`, `GET /api/connect/jobs/{id}/commands` (long-poll: answer, interrupt, stop), `POST /api/connect/jobs/{id}/finish`, `GET /api/connect/files/manifest`, `GET /api/connect/files/content?path=`, `POST /api/connect/files/changes` (only during your own turn, holding the lease), `GET/PUT /api/connect/sessions/{chat}` (PUT only by the turn that ran).

## Rules

- A turn goes to the **sender's** helper. It never runs on someone else's machine.
- **Each person picks a coding agent** (`agents.py`, `accounts.coding_agent`, migration 0015), asked in the chat the first time ("Coding agent: … · Change" afterwards). A send with none chosen is a 409 "Choose your coding agent first.", before anything is saved.
  - **Claude**: Claude Code through the sender's helper (everything on this page).
  - **Local**: a model in Ollama on the sender's computer, run by their helper. Chat only, like OpenRouter: the server sends the whole prompt with the job (`chat_models.model_messages`, since the helper has no copy of the chat), and nothing is synced, leased or uploaded. The helper tells Mula which agents its computer can run on every poll (`X-Mula-Agents: claude,local`; Local only while Ollama answers with a model). A send with Local while Ollama isn't there is a 409 "Ollama isn't running…". Model: `MULA_LOCAL_MODEL`, else the first `ollama list` shows; address `MULA_OLLAMA_URL`. A newly started Ollama is noticed at the helper's next poll (up to 25 s).
  - **ChatGPT** (Codex): `codex exec --json` on the sender's computer, with their own ChatGPT login (`codex.py`). Model: the sender's `~/.codex/config.toml`, or `MULA_CODEX_MODEL` in the helper's environment for one their ChatGPT account can use. The helper finds `codex` on PATH or inside the ChatGPT app for macOS and reports `codex` in `X-Mula-Agents`; without it a send is a 409 "Codex isn't installed…". It syncs, leases and uploads like Claude, but `codex exec` can't ask before acting, so the approval policy is always "never" and the mode sets the sandbox: **Manual and Plan are read-only** (no lease, no upload), **Accept edits and Auto** may write inside the project folder. No Allow / Deny prompts. Codex's JSONL events become the chat's `token` / `tool_use` / `tool_result` / `result` (its retry `error` events aren't failures; `turn.failed` is). Threads stay on the computer that made them: the helper keeps chat → thread in `~/MulaConnect/projects/<id>/workspace/codex-threads.json` and resumes while Codex still has the thread; otherwise (a teammate's computer, a deleted thread) a new thread starts from the server's prompt with the chat's earlier messages. A workspace run still needs Claude.
  - **OpenRouter**: Qwen 3.8 on the server (`openrouter.py`), the `qwen-openrouter` brain pinned to Chutes, on the server's OpenRouter key (`OPENROUTER_API_KEY`, or the runtime `.env` from `scripts/enable_openrouter.py`). Chat only: it sees the chat's newest 40 messages (about 60,000 characters), has no tools, and can't read or change files, so it needs no helper and no lease. Replies are capped at 4,000 tokens and noted "Answered by Qwen 3.8 27B (OpenRouter)…". Paid from the **owner's** credit: the owner may always use it; a teammate only once the owner ticks "OpenRouter (your credit)" for them in the Teammates panel (`project_members.openrouter_allowed`), and unticking it stops their next send. `MULA_OPENROUTER_AGENT=off`, or no key, takes it away for everyone. A workspace run still needs Claude.
- **Claude and ChatGPT must be linked first** (Settings → Coding agents, `linking.py`, migration 0016): one Claude and one ChatGPT login per Mula account, none by default. Add takes the login the helper last reported (`POST /api/connect/identities` on start and every 30 s, from `identities.py`: `claude auth status` and Codex's `auth.json`, sending only a SHA-256 fingerprint and a masked label; the server keeps an HMAC of it under `MULA_SECRET_KEY`, or a per-install salt). Until linked, the picker greys the agent out; a send also checks that the helper's current login is the linked one ("…signed in to a different Claude account…"). The same link gates the workspace MCP tools (`workspace_mcp/README.md`). Routes: `GET /api/me/linked-agents`, `POST|DELETE /api/me/linked-agents/{claude|codex}`.
- With Claude chosen and the helper not running, the send is refused ("Open Mula Connect on your computer to send").
- Only the **sender** answers Allow / Deny on their turn: it's their computer.
- Members still talk in Plan only; Plan only turns take no lease and upload nothing.

## One-click Connect (Settings → Coding agents → Connect)

One button links a Claude or ChatGPT login **and** adds every project's Mula tools to Claude Code or Codex on that computer. No key to make or paste.

- `POST /api/connect/setup` (computer key; `computer_setup.py`): takes the login report (same shape as `/api/connect/identities`), links each agent that isn't linked yet (a different login already linked is reported, not replaced), then makes one agent key per project, labelled `Claude Code · <computer>` or `Codex · <computer>`. Connecting again revokes that computer's earlier automatic keys. Projects with the same name get `-<4 id chars>` on their server name.
- `mula_connect.py --setup claude|codex|claude,codex` (`agent_setup.py`) runs that on the computer and exits with a JSON summary:
  - **Claude Code**: `claude mcp add-json --scope user <name>` with a `headersHelper` that runs `scripts/mula_mcp_header.py`, which reads the key from `.runtime/connect/agents/<project>-claude.key` (folder 0700, file 0600). The key is never in a command line or in `~/.claude.json`.
  - **Codex** has no header helper, so its key goes in its own `[mcp_servers.<name>]` block in `config.toml` (as the manual setup does). Other lines are kept byte for byte; a `config.toml.before-mula` copy is made once.
  - Only Mula's own entries are replaced: a server of the same name that isn't a `/workspace-mcp/` address is left alone and reported.
- **Local web app**: the button runs it directly (`src/app/api/local-connect/agent`), then makes sure the helper is running.
- **Hosted site** (`setup_codes.py`): `POST /api/me/setup-codes` gives a one-time code (10 minutes, works once, only its HMAC kept, in memory) and the line `curl -fsSL <server>/api/connect/connect.sh | bash -s -- <code> claude`. `scripts/connect.sh` checks git, Python 3.11+ and the agent, sets up Mula in `~/Mula` (`MULA_DIR`), trades the code at `POST /api/connect/setup-codes/redeem` (no sign-in; 10 tries a minute per address; every refusal is the same 404) for a computer key, runs `--setup`, and starts the helper with `nohup`. It doesn't come back after a reboot; paste a new line then. The server fills in its own address when it serves the script.
- **Remove** unlinks but leaves the MCP entries: their tools refuse until the agent is linked again.

## The helper

`server/scripts/mula_connect.py` (stdlib + httpx). It reads `MULA_CONNECT_KEY` and `MULA_URL` from its environment (never arguments) and keeps each project's mirror in `~/MulaConnect/projects/<id>/files` (`MULA_CONNECT_HOME`). For each job: pull what differs, restore the chat's session (if it can't, start fresh with a note), run `claude` through the same `runner.Turn` as the server, stream events in small batches, upload what changed, save the session, then send the result and finish. Up to 4 turns at once (different chats). A revoked key stops it.

## Tests

`tests/test_connect.py` (keys, switch, files, lease, a whole remote turn over HTTP on one event loop), `tests/test_openrouter.py` (choosing agents, the owner's permission, and Qwen against a fake OpenRouter) and `tests/test_helper.py` (the real helper against the app, with the stand-in `claude`). No network, model or login.

## Tried live (2026-11-29)

Two helpers with separate folders on one Mac, real Claude Code: the owner's turn wrote a file on helper A; the teammate's next turn in the same chat ran on helper B, resumed the conversation (quoted the first message exactly), edited the file and uploaded it; helper A's next turn pulled that edit. Also: only the sender could answer a prompt; the lease, offline and revoked-key refusals; a helper killed mid-poll didn't take the next job. Both helpers shared one Claude login, so separate logins on separate computers are still untried.

## Not yet

Large binary projects sync whole files; there is no partial or resumable upload.
