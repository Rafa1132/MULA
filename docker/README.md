# Running Mula in Docker

Three containers, one compose file (`docker-compose.yml` at the repository root):

| Service    | What it runs                                   | Reachable at |
|------------|------------------------------------------------|--------------|
| `web`      | Next.js frontend (`Dockerfile.web`)            | http://127.0.0.1:3000 |
| `api`      | FastAPI backend (`Dockerfile.api`)             | internal only (`api:8000`) |
| `postgres` | PostgreSQL 17, the same one `./run.sh` uses    | 127.0.0.1:5432 |

## Before the first run

- Docker Desktop is running.
- `server/.env` and `.env.postgres` exist (see `server/README.md`, "Setup" and "Database").

## Commands

```sh
docker compose --profile app up --build      # build and start everything 
docker compose --profile app down            # stop the app; data stays in the volumes
docker compose --profile app logs -f api     # backend logs
```

`docker compose up -d postgres` (what `./run.sh` does) still starts only the database.
Don't run `./run.sh` and the Docker app at the same time: both use port 3000.

## Data

- `mula-postgres`: the database, shared with `./run.sh`.
- `mula-workspaces`: each project's memory store and notes vault.
- `mula-connect-sessions`: Mula Connect's copy of each chat's Claude session, so the next turn (on any
  teammate's computer) remembers the chat after the api container is rebuilt.
- `mula-library`: each account's own agents (the inventory).
- `mula-users`: each account's `USER.md`.

Anything the api writes under `/app/.runtime` without a volume is erased when the api container is
recreated (any `up --build` that changes its image). A new data folder there needs a volume here.

Secrets are read at run time from `server/.env`; no image contains them.

An install from before 2026-12-03 also has a `mula-hermes` volume (the removed Hermes runtime's home).
Nothing uses it; once you no longer want its old sessions, `docker volume rm mula_mula-hermes`.

## Settings compose overrides for the api container

- `MULA_DATABASE_HOST=postgres`: the start script swaps `127.0.0.1` in `MULA_DATABASE_URL` for it.

## Public HTTPS for people who clone the repo

`./run-remote.sh` lets anyone with a clone use the VPS backend without an SSH key. On the VPS that
needs Caddy (profile `public` in `docker-compose.vps.yml`, config in `docker/Caddyfile.public`), which
gets certificates for two addresses. `https://<host>` is the backend: `/api/*`, `/health` and the
workspace MCP server with its OAuth sign-in; any other path there redirects to the web app.
`https://app.<host>` (`MULA_WEB_HOST`) is the web app (service `web`): the landing page, sign-up with the
invite code, and the app. The web app needs its own address because its `/api/*` routes are its own (they
forward to the backend under other paths). Nothing else is public.

Do these in this order, so the server is never public with open sign-up:

1. **Invite code first.** Add `MULA_INVITE_CODE=<at least 5 characters; `openssl rand -hex 16` is safest>` to `server/.env` and
   recreate `api`. Sign-up then needs the code (sign-in doesn't); share it privately, never in the repo.
2. **Host name.** In `~/mula/.env`: `MULA_PUBLIC_HOST=<ip with dashes>.sslip.io` (a free name that points
   at the IP), or your own domain with an A record to the VPS. The web app is at `app.<that host>` unless
   `MULA_WEB_HOST` says otherwise (with your own domain, add an A record for it too).
3. **Open 80 and 443** in the VPS firewall (`sudo ufw allow 80,443/tcp`) and in the cloud provider's
   firewall, if it has one.
4. **Start Caddy:**
   `docker compose -f docker-compose.yml -f docker-compose.vps.yml --profile public up -d caddy </dev/null`
5. **Start the web app:** `docker compose -f docker-compose.yml -f docker-compose.vps.yml --profile app up -d --build web </dev/null`
6. Check: `curl https://<host>/health` answers JSON with `"status": "ok"`, `https://app.<host>` opens the
   landing page, `https://<host>` redirects there, and `curl https://<host>/mcp` is 404.

If the host changes, update `DEFAULT_REMOTE_URL` in `scripts/run-remote.mjs`. To change the invite code, edit it
and recreate `api`; existing accounts keep working. To go private again: `docker compose ... stop caddy`
and `sudo ufw delete allow 80,443/tcp`.

Anyone you add to a project with Mula Connect's OpenRouter agent allowed can spend this server's
OpenRouter credit (`MULA_OPENROUTER_AGENT`, `server/src/features/connect/README.md`); give the invite code
only to people you'd trust with that.

## Customer Service on WhatsApp

Meta calls the backend at `https://<host>/api/channels/whatsapp/webhook/<id>`, through the public HTTPS
address above (Caddy passes `/api/*`). Two settings in `server/.env`, then recreate `api`:

- `MULA_SECRET_KEY=<openssl rand -hex 32>`: encrypts each workspace's WhatsApp token and app secret. New
  installs make one with that command. Keep it with your backups: if it changes, stored
  WhatsApp connections can't be read and must be connected again. Never put it in the repo.
- `MULA_PUBLIC_URL=https://<host>` (for example `https://43-173-36-209.sslip.io`, no path): the full
  webhook URL the channel API reports, to paste into Meta.

Optional: `MULA_WHATSAPP_GRAPH_VERSION` (default `v23.0`). The owner's steps in Meta's dashboard are in
`server/src/features/channels/whatsapp/README.md`. Since 2026-12-03 there are no AI replies and no setup
page in the app: each customer message opens a ticket in the Customer Service inbox, and the owner
answers by hand.
