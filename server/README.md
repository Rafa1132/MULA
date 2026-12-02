# LARAS Operator on Hermes

FastAPI owns Mula's API contract and Operator instructions. A separate, real Hermes gateway owns model execution, its agent loop, persisted conversation history and context compression. Ollama remains the default model provider inside Hermes; FastAPI no longer calls Ollama directly or silently falls back to it.

The HTTP integration follows [Hermes' API server](https://hermes-agent.nousresearch.com/docs/user-guide/features/api-server). Upstream is pinned in `hermes/revision.txt` to `c841bfcd0ad2ca5535589ce1cbcb06d7ac25c7cc`. Upgrade that revision deliberately and rerun the integration checks.

## Setup

Run from the repository root:

```sh
python3 -m venv server/.venv
server/.venv/bin/python -m pip install -r server/requirements-dev.txt
python3 server/scripts/setup_hermes.py
bash server/scripts/install_hermes.sh
```

Then create the database once (see "Database" below): `createdb mula` with a Homebrew PostgreSQL, or nothing with Docker, since `./run.sh` starts the compose service.

If the existing backend virtual environment is installed, keep it. `setup_hermes.py` generates matching random server-side credentials in `server/.env.hermes` and `.runtime/hermes/.env`, and copies `server/hermes/config.yaml` into `.runtime/hermes/config.yaml`. It also generates `MULA_TOOLS_KEY`, which Mula uses to call the backend's agent tools at `/mcp` (see "Agent tools"). It never overwrites existing configuration. Credentials and runtime state are ignored by Git; files holding credentials are created with owner-only permissions.

The installer downloads the pinned upstream checkout into `.runtime/hermes-source` and uses its locked dependency installation stage. Hermes manages its own Python and dependencies; they are not added to FastAPI's environment. The script skips browser/computer-use installation and does not install a global launcher or modify shell startup files. The upstream installer can still download its core runtime tools and dependencies.

### Model compatibility

The supplied profile selects `huihui_ai/qwen3-abliterated:latest` through `MULA_MODEL_BASE_URL` (default `http://127.0.0.1:11434/v1`) with the observed 40,960-token window.

Upstream Hermes enforces a 64,000-token startup minimum. `scripts/apply_hermes_profile.py` applies a small, reproducible exception against the pinned source revision. It allows only the explicitly enabled `agent.mula_compact_operator` API-server profile, the selected Qwen model, windows between 8,192 and 40,960, and at most twelve tools, each either Mula's own (`mcp__mula__*`) or one from the safe runtime toolsets an owner can switch on in My agents (`web_search`, `web_extract`, `vision_analyze`, `image_generate`, `todo_list`, `session_search`). The same exception covers the check upstream repeats before each request that offers tools (`_ollama_context_limit_error`). Terminal, file, browser, code or any other server's tools, other models and other platforms all keep the upstream check. `scripts/start_hermes.sh` applies the patch at every start, and accepts the previous version of it, so a restart upgrades it. This is a local modification to Hermes, not an upstream configuration option.

The patch is applied during install and startup. It checks the revision, preserves unrelated edits, and refuses unexpected source changes. Keep using `start_hermes.sh`; launching an unpatched Hermes installation directly will retain the original minimum.

Compression has an absolute trigger of 24,000 tokens and protects the most recent six messages. Summarization can lose details, and compression itself makes model calls; business records must remain in the application database. The 40,960-token window is capacity, not a fixed per-message token charge. Long conversations and compression quality still need workload testing.

If a gateway is already running, reload the profile with:

```sh
bash server/scripts/start_hermes.sh --replace
```

The old direct-Ollama FastAPI environment settings are no longer used.

## Start

After setup, use one command to launch the complete stack:

```sh
bash /Users/rafa/Desktop/LARAS/run.sh
```

The launcher reuses reachable services, starts missing ones, and opens the app. Leave it running; Ctrl+C stops the services it started. Logs live in `.runtime/logs`. Add `--no-open` to skip opening a browser.

### Individual services


In separate terminals, from the repository root:

```sh
# 1. Ollama must already be running and serving the configured model.
# 2. Dedicated Hermes gateway (binds to 127.0.0.1:8642).
bash server/scripts/start_hermes.sh
```

```sh
# 3. Application backend.
cd server
.venv/bin/python -m uvicorn src.main:app --host 127.0.0.1 --port 8000 --env-file .env.hermes
```

```sh
# 4. Existing UI.
# From the repository root
npm run dev
```

If you already have a Hermes gateway elsewhere, set `HERMES_BASE_URL`, `HERMES_API_KEY` (matching its `API_SERVER_KEY`), `HERMES_MODEL` and optional `HERMES_TIMEOUT_SECONDS` using `server/.env.example`. Use a dedicated profile with the same restricted tools policy. A personal Hermes profile may expose terminal/file tools, private memory or unrelated integrations.

## API and continuity

`POST /api/agents/operator/chat` still accepts `message` (1–8,000 non-whitespace characters) and `stream` (default false). It requires an account session cookie. The backend assigns the account’s permanent conversation UUID; an optional `session_id` must match that UUID or the request is refused with 403:

```json
{"message":"My shop is Mula Cafe","session_id":"df2f78e5-abd6-43c2-8b10-145783ac2301","stream":false}
```

Every account has a server-owned UUID reused for every turn. Callers cannot start or read another conversation by changing the ID. Hermes receives a namespaced `X-Hermes-Session-Id` and loads its history. The browser sends only the new question. Relevant history still consumes model input tokens.

JSON responses retain `agent`, `reply`, `model`, and add `session_id` and `truncated`. `model` names the gateway alias of the brain that was used (see below); inspect Hermes config for the underlying inference model.

Streaming remains newline-delimited JSON:

```json
{"type":"session","session_id":"df2f78e5-abd6-43c2-8b10-145783ac2301"}
{"type":"token","content":"Hello"}
{"type":"done","truncated":false}
```

Failures after headers are sent emit `type: error` with a safe `detail` and `status_code`. The adapter translates Hermes SSE, requires a successful terminal status and `[DONE]`, filters reasoning and internal status events, and reports partial/length-limited replies. Unexpected approval requests fail explicitly because this UI does not yet support them.

**Stop** closes the stream through Next.js and FastAPI to Hermes. The pinned gateway interrupts the agent when it detects the closed SSE connection; this is cooperative cancellation, not a rollback of completed work. No business-action tools are enabled here. Interrupted/failed turns may already be in Hermes history; retrying submits a new turn.

The UI reopens the account conversation after login and refresh. There is no New chat button. Application history is persisted in the PostgreSQL database (see "Database"); Hermes retains its own model transcript. Old chats from before accounts were added are not assigned to a new account automatically.

## Brains (model choice)

Each account chooses each agent's brain in **My agents**; Operator and Forecasting choose separately. The choices are defined in `src/common/brains.py`:

| Brain | Gateway alias | Model |
|---|---|---|
| Qwen (local), the default | `HERMES_MODEL` (`hermes-agent`) | the profile's `model.default`, through Ollama |
| Claude Haiku 5.5 | `mula-claude-haiku` | `claude-haiku-5-5` |
| Claude Sonnet 5.5 | `mula-claude-sonnet` | `claude-sonnet-5-5` |
| Claude Opus 5.5 | `mula-claude-opus` | `claude-opus-5-5` |
| Qwen 3.8 27B | `mula-qwen-openrouter` | `qwen/qwen3.8-27b` through OpenRouter, hosted by Chutes |

The Claude brains are `gateway.api_server.model_routes` entries, so the request's `model` field picks the brain per message without restarting Hermes. Hermes answers an alias it doesn't know with its default model, so before sending a non-default brain the adapter checks `GET /v1/models` and refuses the turn with 409 if the alias is missing. A Claude choice never gets a Qwen reply. Switching brains keeps the same Hermes session and history. The `model.context_length` pin and the compact-profile patch apply only to the default Qwen model; Claude routes use their own context windows and the upstream 64K check. Hermes maps the adapter's "reasoning off" to what each Claude model accepts.

To add the Claude brains, create an API key in the Claude Console, then:

```sh
server/.venv/bin/python server/scripts/enable_claude.py      # prompts for the key; input is hidden
bash server/scripts/start_hermes.sh --replace
```

The script stores `ANTHROPIC_API_KEY` in `.runtime/hermes/.env` and writes the routes into `.runtime/hermes/config.yaml`, both owner-only. It rewrites that private copy with PyYAML, so comments in it are dropped; the template in `hermes/config.yaml` keeps them. Other `model_routes` entries are preserved. `--disable` removes the routes and the key.

Only Console API keys (`sk-ant-api…`) are accepted. Anthropic doesn't allow products to serve their users through Claude Free/Pro/Max subscription credentials. Without an API key, Hermes would fall back to the computer owner's Claude Code login. To prevent that, the script refuses subscription tokens and profiles that define `ANTHROPIC_TOKEN` or `CLAUDE_CODE_OAUTH_TOKEN`, writes the key before the routes (and removes it after them), and `start_hermes.sh` unsets those two variables from the launching shell. If you delete the key by hand, also run `--disable`.

Claude brains send each message for that agent, with its system prompt, retrieved memory, owner instructions, reference data and attached CSV rows, to Anthropic. Usage is billed per token to the key.

### OpenRouter brains

To add the OpenRouter brains, create an API key at openrouter.ai, then:

```sh
server/.venv/bin/python server/scripts/enable_openrouter.py  # prompts for the key; input is hidden
bash server/scripts/start_hermes.sh --replace
```

The script works like `enable_claude.py` (both use `scripts/cloud_brains.py`): it stores `OPENROUTER_API_KEY` in `.runtime/hermes/.env`, writes only the OpenRouter routes, keeps every other route, refreshes the account profiles, and `--disable` removes the routes and the key. Keys start with `sk-or-`. Each provider's script writes only its own routes, because a route without its key fails every turn.

OpenRouter can serve one model from many hosts. Each OpenRouter brain is pinned to one host in both runtime templates (`provider_routing.models.<model>.only`, currently Chutes for `qwen/qwen3.8-27b`), so a request never moves to a host the owner did not choose; if that host is down, the turn fails instead. A test keeps the pins in step with `openrouter_only` in `src/common/brains.py`.

OpenRouter brains send the same content as Claude brains (system prompt, memory, instructions, reference data, CSV rows) to OpenRouter and the pinned host. Usage is billed per token to the OpenRouter account.

## Agent tools

Every agent is a Mula agent with its own persona, brain and session. Mula gets their business tools from an MCP server inside this backend, mounted at `/mcp` (`src/features/agents/tools.py`): `ask_agent` and `remember` for the Operator, and `calculate_forecast` and `latest_forecast` for Forecasting. Both can read the project's Board and comment on cards (`board_list`, `board_comment`), and the Operator can add cards (`board_add_card`); no tool starts a card. See `src/features/board/README.md`. The profile's `mcp_servers.mula` entry calls it with `Authorization: Bearer ${MULA_TOOLS_KEY}`; without the key the endpoint refuses every request. `platform_toolsets.api_server` enables only that server, and `tools.tool_search` is off so the tools reach the model directly, which the small-context exception requires.

Each turn's system prompt carries a ticket that scopes tool calls to one account, agent and turn. The Operator asks Forecasting according to the owner's **When Operator needs another agent** setting (ask first by default); see `src/features/agents/README.md`.

An existing install connects with:

```sh
server/.venv/bin/python server/scripts/connect_agents.py      # --disable disconnects
./run.sh
```

It writes a fresh shared key to `server/.env.hermes` and `.runtime/hermes/.env`, and copies the tool server, toolset and tool search settings from `hermes/config.yaml` into the private profile. Other configured MCP servers are kept, but the API platform only sees Mula's own tools.

## Health

- `GET /health`: application liveness, runtime name and configured gateway alias. Makes no upstream request.
- `GET /ready`: verifies authentication and Hermes chat capabilities. Returns 503 if unavailable/incompatible. It does **not** run model inference or certify the model's context window, throughput or quality.

## Files and extension points

- `agents/`: one Markdown file per agent, with its settings in front matter and its persona as the body (see `agents/README.md`).
- `src/common/agent_catalog.py`: loads and validates the agent folder at startup.
- `src/features/operator/agent.py`: role entry point, delegating execution to the runtime adapter.
- `src/features/operator/runtime.py`: Hermes HTTP/SSE transport, model-alias check, completion validation and error handling.
- `src/common/brains.py`: the selectable brains and their gateway routes.
- `scripts/enable_claude.py`: adds or removes the Claude brains in the private runtime profile.
- `scripts/enable_openrouter.py`: adds or removes the OpenRouter brains in the private runtime profile.
- `scripts/cloud_brains.py`: the steps both scripts share.
- `src/main.py`: Mula API composition, validation-error handling and health checks.
- `src/features/auth/`: account routes and storage, with feature tests.
- `src/features/operator/routes.py`: chat routes and account-owned conversation routing.
- `src/features/agents/`: agent personas, tickets, requests between agents, direct agent chat and the `/mcp` tool server.
- `scripts/connect_agents.py`: connects an existing runtime profile to the agent tools.
- `src/common/profiles.py`: one runtime profile per project, with derived names and keys; `src/common/runtime_control.py`: asks the running gateway to serve a new profile now.
- `scripts/provision_profiles.py`: gives existing accounts their profiles; `scripts/migrate_memory_entries.py`: imports the old memory files.
- `src/features/memory/`: the append-only memory store, its pipeline and the summary.
- `src/features/voice/`: authenticated speech routes, local TTS service, the cached spoken welcome and tests; `scripts/generate_welcome_audio.py` makes the welcome ahead of time.
- `hermes/config.yaml`: template for the root runtime profile; `hermes/profile.config.yaml`: template for each project's profile.
- `.runtime/hermes`: private runtime configuration and durable Hermes state (ignored); `.runtime/hermes/profiles/mula-<account>/`: the account profiles.

Mula runs two agents, Operator and Forecasting. The API platform has only Mula's own tools, the CLI has none, and the runtime's own cross-chat memory is off everywhere; Mula's memory store takes its place. Upstream delegation, terminal, file and web toolsets stay off; Mula's agents ask each other only through `ask_agent` and the owner's approval setting. The workspace assistant has one tool, `create_project`, which only proposes; the owner creates the project with a button. Both runtime templates list every tool in `tools.include`; an install made before this tool existed needs `server/.venv/bin/python server/scripts/connect_agents.py` once so the root profile's list includes it (project profiles are rewritten from the template on their own). Adding Inventory or Procurement requires specialist instructions, scoped business tools and tenant permissions first. Keep business records in the application database rather than treating model memory as the source of truth.

## Checks

```sh
createdb mula_test   # once
cd server
.venv/bin/python -m unittest discover -s . -t . -v
```

Tests need a reachable PostgreSQL: `MULA_TEST_DATABASE_URL`, default `postgresql://localhost/mula_test`. Each test creates its own schema there, migrates it and drops it afterwards, so the development database is never touched. Tests use a simulated Hermes transport and make no model calls. For a live check, start both services, check `/ready`, send a unique fact with a session UUID, ask about it using the same UUID, and verify another UUID does not recall it. Also test Stop during generation. Credentials must stay on the server and out of screenshots/logs.

### Simple accounts

Create an account through the UI with a 3–40 character username and a 10–128 character password. Usernames are case-insensitive. The development launcher turns on `MULA_RELAXED_AUTH`, which accepts any non-empty username and password (still hashed); see `src/features/auth/README.md`. Each account has one workspace holding its projects (`src/features/workspaces/README.md`) and its own assistant with onboarding (`src/features/orchestrator/README.md`), with no invitations, password reset or employee roles yet.

- `POST /api/auth/signup` and `/api/auth/login`: username/password JSON, returning public account information and an HttpOnly, SameSite=Strict cookie.
- `GET /api/auth/me`: current account; 401 if signed out or expired.
- `POST /api/auth/logout`: revokes the session and clears the cookie.
- `GET /api/conversation`: the saved chat of the project in `X-Mula-Project`, only for a member of that project.

Passwords use salted scrypt hashes. Opaque random sessions are stored as SHA-256 hashes and expire after seven days. Failed login attempts are limited to five per username per 15 minutes. The frontend proxy checks mutation origins and forwards private cookies server-side. Account creation remains open in this local first version.

Accounts and visible history live in the PostgreSQL database; back it up with `pg_dump` to preserve them. Set `LARAS_SECURE_COOKIES=true` when serving through HTTPS.

## Database

The application database is PostgreSQL (`src/common/database.py`): accounts, login sessions, workspaces and projects with their members, and per project the chat history, agent settings, map positions, forecast runs, tool tickets and agent requests. `MULA_DATABASE_URL` in `server/.env.hermes` names it. Each account's memory store stays a SQLite file under `.runtime/workspaces/` (see `docs/memory-and-sqlite.md`); `MULA_DATA_DIR` moves that folder.

Two logins, two jobs:

| Setting | Login | Used by | May |
|---|---|---|---|
| `MULA_MIGRATION_URL` | the table owner (Neon: `MulaDB_owner`, direct host) | the **migration step**, `server/.venv/bin/python server/scripts/migrate.py` | create and change tables (runs the Alembic revisions in `migrations/`) |
| `MULA_DATABASE_URL` | the app (Neon: `mula_app`, `-pooler` host) | the running backend | read and write rows only |

The migration step runs first: `./run.sh` runs it before the server, and `docker/api-start.sh` before the backend in the container. The backend never changes the schema. At startup it only checks that the schema is at the latest revision and refuses to start otherwise, with the command to run. Because the app's login owns no table, row-level security will apply to it (Postgres lets a table's owner skip it). Leave `MULA_MIGRATION_URL` empty for a local database with one login: the step then uses `MULA_DATABASE_URL`.

The `mula_app` login was made once on Neon with the owner login: `CREATE ROLE mula_app LOGIN PASSWORD '…'`, `GRANT CONNECT` on the database, `USAGE` on schema `public`, `SELECT, INSERT, UPDATE, DELETE` on all tables, `USAGE, SELECT` on all sequences, and the same two as `ALTER DEFAULT PRIVILEGES IN SCHEMA public` so tables from later revisions are covered.

Neon's pooler refuses a `search_path` sent at connect time, so the backend sends one only for a schema other than `public` (tests, which connect directly).

Two ways to run PostgreSQL locally:

- **Native (Homebrew).** `brew services start postgresql@17`, then once `createdb mula`. The URL is `postgresql://localhost/mula`. `./run.sh` uses it as it is and never starts or stops it.
- **Docker.** `setup_hermes.py` writes a random password to `.env.postgres` (git-ignored) and the matching URL. `./run.sh` runs `docker compose up -d postgres` when the database does not answer. The container keeps running after Ctrl+C; `docker compose down` stops it, and the `mula-postgres` volume keeps the data.

Inspect it read-only:

```sh
psql "$(grep ^MULA_DATABASE_URL= server/.env.hermes | cut -d= -f2-)" -c '\dt'
```

Back up before a start that applies a new revision: `pg_dump --no-owner "$URL" > .runtime/backups/mula-<date>.sql` (keep the file private; it holds password hashes and chat history).

The schema starts from one revision, `0001_baseline`, which squashed the 16 earlier revisions (`0001_initial` to `0016_linked_agents`, still in git history) on 1 December 2026, when the database started fresh. A database built by those old revisions can't be upgraded: the backend refuses to start with a message naming the old revision. Recreate it, which deletes its data:

```sh
dropdb mula && createdb mula                                                       # Homebrew
docker compose down && docker volume rm mula_mula-postgres && docker compose up -d postgres   # Docker
```

For the test database, `dropdb mula_test && createdb mula_test` (or the same through `docker exec mula-postgres`).

Schema changes are new revisions under `migrations/versions/`, applied by the migration step (`server/scripts/migrate.py`, run by `./run.sh` and the Docker start script), or by hand with `server/.venv/bin/alembic -c server/alembic.ini upgrade head` (it needs `MULA_MIGRATION_URL`, or `MULA_DATABASE_URL`, in the environment).

## Project profiles and memory

Each project has its own runtime profile at `.runtime/hermes/profiles/mula-<project>/`, so runtime sessions, config and secrets are never shared between projects or owners. A project made from an account before projects existed has the account's id, so it kept its profile. The root profile's config has `gateway.multiplex_profiles: true`, and the backend sends each turn to `/p/<profile>/v1/chat/completions` with that profile's own `API_SERVER_KEY`, derived from `MULA_PROFILE_KEY_SEED` in `server/.env.hermes` (`src/common/profiles.py`); nothing per account is stored or logged. A profile reads only its own `.env`, so it carries a copy of `MULA_TOOLS_KEY` and, when those brains are on, `ANTHROPIC_API_KEY` and `OPENROUTER_API_KEY`; `connect_agents.py`, `enable_claude.py` and `enable_openrouter.py` refresh every profile after changing those. The profile config comes from `hermes/profile.config.yaml` and keeps the runtime's memory off; the backend refuses to start if any profile has it on.

The gateway finds a new profile folder on its own only every 30 seconds, and a turn sent before that fails inside the gateway with `profile_mismatch`. So the backend talks to the gateway's control socket (`gateway.sock` in the runtime home, or the path in `gateway.sock.path`; `src/common/runtime_control.py`): creating a project asks for a `rescan-profiles`, and before every turn `profiles.ensure_served` checks `gateway_state.json`, asks for a rescan when the profile is missing, and refuses the turn with "Try again in a moment" only if a running gateway still does not serve it after 12 seconds. When no gateway answers, the turn is sent as before and fails on its own connection error. Nothing is written for a project whose key cannot be derived; a missing `MULA_PROFILE_KEY_SEED` leaves no half profile behind.

Profiles are written when a project is created. For an existing installation:

```sh
server/.venv/bin/python server/scripts/connect_agents.py            # adds the remember tool to the root profile
server/.venv/bin/python server/scripts/provision_profiles.py --apply # seed, flag and one profile per project
server/.venv/bin/python server/scripts/migrate_memory_entries.py --apply   # old Markdown memory → the store
./run.sh
```

Both scripts report without `--apply`, and neither moves or deletes anything. Runtime sessions start fresh in the new profiles; the visible chat history in the application database is unchanged.

Memory itself is an append-only SQLite store per project with a regenerated `MEMORY.md` summary; the Operator saves through `remember`, the owner through `/remember` or the Memory page, all through one pipeline. See `src/features/memory/README.md` and `docs/memory-and-sqlite.md`.

Live validation after the compact-profile change: Qwen replied through Hermes and a second turn recalled a shop name using the same session UUID. Automated backend checks also verify that tools, other models and other platforms retain the upstream minimum. This validates short conversation execution; it is not a long-context quality or throughput benchmark.

Live validation of agent tools (local Qwen, separate test profile): with "Go ahead", the Operator called `ask_agent` (after first trying `calculate_forecast`, which was refused), Forecasting ran `calculate_forecast` on the uploaded CSV and saved the run, and the Operator relayed matching numbers. The round took about 9½ minutes; the Operator's first tool call alone took close to two.
