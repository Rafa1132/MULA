# LARAS backend

FastAPI owns Mula's API: accounts, workspaces and projects, chats, the Board, Memory, ICM
workspaces, voice and Mula Connect. Each project chat is answered by Claude Code
(`src/features/claude_code`), on this computer or, with Mula Connect on, on the sender's own computer
(`src/features/connect`).

Until 2026-12-03 chats ran on the Hermes agent runtime (a separate gateway with Ollama/Qwen, per-project
profiles, the Operator and Forecasting agents, and Mula's `/mcp` agent tools). That runtime, its
scripts and its tables were removed; migration `0018_remove_runtime_agents` drops the tables, and its
downgrade recreates them empty.

## Setup

Run from the repository root:

```sh
python3 -m venv server/.venv
server/.venv/bin/python -m pip install -r server/requirements-dev.txt
cp server/.env.example server/.env   # then fill in MULA_DATABASE_URL
chmod 600 server/.env
```

Then create the database once (see "Database" below). Project chats need Claude Code installed and
logged in on the computer that answers them (`claude auth status`; `/ready` checks it).

## Start

After setup, use one command to launch the complete stack:

```sh
bash /Users/rafa/Desktop/LARAS/run.sh
```

The launcher makes sure the database answers, reuses a running backend or frontend, starts missing
ones, and opens the app. Leave it running; Ctrl+C stops the services it started. Logs live in
`.runtime/logs`. Add `--no-open` to skip opening a browser.

### Individual services

In separate terminals, from the repository root:

```sh
# Application backend.
cd server
.venv/bin/python -m uvicorn src.main:app --host 127.0.0.1 --port 8000 --env-file .env
```

```sh
# The web app.
npm run dev
```

## Chat API

`POST /api/agents/operator/chat` takes `message` (1–8,000 non-whitespace characters), `stream`
(default false), an optional `chat_id` (left out, a new chat is created), an optional `csv_file`,
`permission_mode` (`manual`, `acceptEdits`, `auto` or `plan`; a member may only use `plan`), and for a
new ICM chat `workspace` and `kind`. It needs a session cookie and the project in `X-Mula-Project`. An
optional `session_id` must be the project's conversation UUID or the request is refused with 403. The
address keeps its old name so existing clients still work.

Streaming is newline-delimited JSON: `session` (with `chat_id`), `attachment`, `token`, Claude Code's own
events (`tool_use`, `permission_request`, …), then `done`. Failures after headers are sent emit
`type: error` with a safe `detail` and `status_code`. See `src/features/claude_code/README.md` and
`src/features/chats/README.md`.

## Health

- `GET /health`: `{"status": "ok", "runtime": "claude-code"}`. Makes no upstream request.
- `GET /ready`: checks that Claude Code is installed and logged in on this computer. Returns 503 with
  the command to run otherwise. It does not run a model.

## Files and extension points

- `src/main.py`: API composition, validation-error handling and health checks.
- `src/features/auth/`: accounts, sessions and visible chat history.
- `src/features/workspaces/`: workspaces, projects and teammates.
- `src/features/operator/routes.py`: the chat endpoint and CSV attachments.
- `src/features/claude_code/`: running a chat turn as a Claude Code session.
- `src/features/chats/`: many shared, live chats per project.
- `src/features/connect/`: Mula Connect (each person's own Claude, ChatGPT, local model or OpenRouter).
- `src/features/icm/`: ICM workspaces and their runs.
- `src/features/board/`: the project Board.
- `src/features/memory/`: the append-only memory store, its pipeline and the summary;
  `scripts/migrate_memory_entries.py` imports the old memory files.
- `src/features/support/`: the Customer Service inbox and tickets (no AI replies).
- `src/features/voice/`: speech routes, local TTS and the cached spoken welcome;
  `scripts/generate_welcome_audio.py` makes the welcome ahead of time.

## Checks

```sh
createdb mula_test   # once
cd server
.venv/bin/python -m unittest discover -s . -t . -v
```

Tests need a reachable PostgreSQL: `MULA_TEST_DATABASE_URL`, default
`postgresql://localhost/mula_test`. Each test creates its own schema there, migrates it and drops it
afterwards, so the development database is never touched. Claude Code turns are replayed from
recorded sessions; tests make no model calls.

### Simple accounts

Create an account through the UI with a 3–40 character username and a 10–128 character password.
Usernames are case-insensitive. The development launcher turns on `MULA_RELAXED_AUTH`, which accepts
any non-empty username and password (still hashed); see `src/features/auth/README.md`. Each account
has one workspace holding its projects (`src/features/workspaces/README.md`) and its own assistant
settings with onboarding (`src/features/orchestrator/README.md`).

- `POST /api/auth/signup` and `/api/auth/login`: username/password JSON, returning public account
  information and an HttpOnly, SameSite=Strict cookie.
- `GET /api/auth/me`: current account; 401 if signed out or expired.
- `POST /api/auth/logout`: revokes the session and clears the cookie.

Passwords use salted scrypt hashes. Opaque random sessions are stored as SHA-256 hashes and expire
after seven days. Failed login attempts are limited to five per username per 15 minutes. The frontend
proxy checks mutation origins and forwards private cookies server-side.

Accounts and visible history live in the PostgreSQL database; back it up with `pg_dump` to preserve
them. Set `LARAS_SECURE_COOKIES=true` when serving through HTTPS.

## Database

The application database is PostgreSQL (`src/common/database.py`): accounts, login sessions,
workspaces and projects with their members, and per project the chats, the Board, ICM runs, Customer
Service tickets and Mula Connect state. `MULA_DATABASE_URL` in `server/.env` names it. Each project's
memory store stays a SQLite file under `.runtime/workspaces/` (see `docs/memory-and-sqlite.md`);
`MULA_DATA_DIR` moves that folder.

Three logins, three jobs:

| Setting | Login | Used by | May |
|---|---|---|---|
| `MULA_MIGRATION_URL` | the table owner (Neon: `MulaDB_owner`, direct host) | the **migration step**, `server/.venv/bin/python server/scripts/migrate.py` | create and change tables (runs the Alembic revisions in `migrations/`) |
| `MULA_DATABASE_URL` | the app (Neon: `mula_app`, `-pooler` host) | the running backend | read and write rows only |
| `MULA_SYSTEM_DATABASE_URL` | the system login (Neon: `mula_system`, `-pooler` host, `BYPASSRLS`) | the few steps with no signed-in user: sign-in, key checks, the OAuth flow, WhatsApp webhooks | read and write rows; row-level security will not apply to it |

The migration step runs first: `./run.sh` runs it before the server, and `docker/api-start.sh` before the backend in the container. The backend never changes the schema. At startup it only checks that the schema is at the latest revision and refuses to start otherwise, with the command to run. Because the app's login owns no table, row-level security will apply to it (Postgres lets a table's owner skip it). Leave `MULA_MIGRATION_URL` empty for a local database with one login: the step then uses `MULA_DATABASE_URL`.

The `mula_app` login was made once on Neon with the owner login: `CREATE ROLE mula_app LOGIN PASSWORD '…'`, `GRANT CONNECT` on the database, `USAGE` on schema `public`, `SELECT, INSERT, UPDATE, DELETE` on all tables, `USAGE, SELECT` on all sequences, and the same two as `ALTER DEFAULT PRIVILEGES IN SCHEMA public` so tables from later revisions are covered.

Leave `MULA_SYSTEM_DATABASE_URL` empty locally: that work then uses `MULA_DATABASE_URL`. On Neon, `mula_system` was made like `mula_app` (same grants and default privileges), plus `BYPASSRLS`.

**Who is asking (groundwork for row-level security; no rules yet).** Once a request's account is known (session cookie in `accounts.current_account`, a Connect key in `connect/routes.py` `device`, an MCP key in `workspace_mcp/tools.py`, the OAuth approval pages), the code calls `database.act_as(account_id)`, and every `database()` transaction after that runs `set_config('mula.account_id', <id>, true)`: for that transaction only, so a pooled connection never carries it into someone else's query. Lookups made before anyone is known use `system_database()`. The WhatsApp webhook calls `act_as_system()`. `act_as` must run in async code or in the same call that then uses the database: a plain `def` dependency runs on a copy of the request's context, so what it sets is lost (that is why `current_account` and `device` are `async`). `BEGIN` and `set_config` go to the server as one statement string, so this costs no extra round trip (each is about 25 ms to Neon in Singapore). Pooled connections run in autocommit mode for this: transactions are started by `database()` itself, never implicitly by psycopg.

**Row-level rules (0019, personal tables).** `sessions`, `onboarding`, `library_workspaces`, `linked_agents`, `connect_keys`, `oauth_authorizations`, `workspaces`, `workspace_members`: an account sees and changes only its own rows. `accounts`: any signed-in account reads any row (id, username, settings), so names stay on cards and in chats after someone leaves a project; it changes only its own. Passwords are in `account_credentials`, which has row-level security and no rule, so only sign-in (the system login) reads it. Nobody known means no rows. The tests run the app as `mula_test_app`, a login with no special rights, so they exercise these rules (`tests/support/database_fixture.py`); the test URL's login needs CREATEROLE to make it once. A test that calls a service function outside a request uses `tests/support/acting.py`.

**Closed connections.** Neon closes connections that sit idle, so the pool (`new_pool` in `src/common/database.py`) checks each connection before handing it out and replaces a dead one, rather than failing the request (`tests/database/test_stale_connections.py`).

Neon's pooler refuses a `search_path` sent at connect time, so the backend sends one only for a schema other than `public` (tests, which connect directly).

Two ways to run PostgreSQL locally:

- **Native (Homebrew).** `brew services start postgresql@17`, then once `createdb mula`. The URL is
  `postgresql://localhost/mula`. `./run.sh` uses it as it is and never starts or stops it.
- **Docker.** Write `.env.postgres` at the repository root (git-ignored, `chmod 600`) with
  `POSTGRES_USER=mula`, `POSTGRES_DB=mula` and a random `POSTGRES_PASSWORD` (`openssl rand -hex 24`),
  and set `MULA_DATABASE_URL=postgresql://mula:<that password>@127.0.0.1:5432/mula` in `server/.env`.
  `./run.sh` runs `docker compose up -d postgres` when the database does not answer. The container
  keeps running after Ctrl+C; `docker compose down` stops it, and the `mula-postgres` volume keeps
  the data.

Inspect it read-only:

```sh
psql "$(grep ^MULA_DATABASE_URL= server/.env | cut -d= -f2-)" -c '\dt'
```

Back up before a start that applies a new revision: `pg_dump --no-owner "$URL" > .runtime/backups/mula-<date>.sql` (keep the file private; it holds password hashes and chat history).

The schema starts from `0001_baseline`, which squashed the 16 earlier revisions (`0001_initial` to `0016_linked_agents`, still in git history) on 1 December 2026, when the database started fresh. `0017_board` (the Board's tables) and `0018_remove_runtime_agents` (drops the tables of the removed Hermes features) follow it. A database built by the 16 old revisions can't be upgraded: the backend refuses to start with a message naming the old revision. Recreate it, which deletes its data:

```sh
dropdb mula && createdb mula                                                       # Homebrew
docker compose down && docker volume rm mula_mula-postgres && docker compose up -d postgres   # Docker
```

For the test database, `dropdb mula_test && createdb mula_test` (or the same through `docker exec mula-postgres`).

Schema changes are new revisions under `migrations/versions/`, applied by the migration step (`server/scripts/migrate.py`, run by `./run.sh` and the Docker start script), or by hand with `server/.venv/bin/alembic -c server/alembic.ini upgrade head` (it needs `MULA_MIGRATION_URL`, or `MULA_DATABASE_URL`, in the environment).
