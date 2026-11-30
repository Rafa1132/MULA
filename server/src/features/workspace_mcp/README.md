# Workspace MCP server

A project's ICM workspaces (`features/icm`) for outside coding agents such as Claude Code and Codex, over MCP's Streamable HTTP transport at **`/workspace-mcp/`** on the Mula server (port 8000; the Next.js app doesn't proxy it). The agent works in its own session with its own model; Mula holds the files. This is separate from the internal MCP server at `/mcp` (`features/agents/tools.py`), which only Mula's runtime may call.

## Connecting an agent (one click)

The quickest way for Claude Code and Codex is **Settings → Coding agents → Connect**, which links the login and adds every project's server at once, with no key to paste (`connect/README.md`, "One-click Connect"). The per-project setup below stays for other apps and for doing it by hand.

On a project's Workspaces page, **Connect a coding agent** → pick Claude Code, Codex or Other → **Connect**. Mula makes an **agent key** (`mula_agent_…`, `connect_keys.purpose = 'agent'`, migration `0013_agent_keys`) and shows, once, a setup with the server address and key already in it:

- **Claude Code:** one `claude mcp add --scope user …` command. User scope keeps the key out of project folders that might be committed.
- **Codex:** lines for `~/.codex/config.toml`.
- **Other clients:** the usual `mcpServers` JSON.

The setups are built in `src/features/workspaces/services/mcp.ts`, which checks the key and URL shapes before putting them into a command. Each connection is listed on that page with **Disconnect**, which stops the key at once.

An agent key opens **only this server, and only its own project**. It needs no project header, a different project in the header is a 404, and the Mula Connect helper's routes refuse it. So a key copied out of an agent's config file can't reach the person's other projects. It is stored as a SHA-256 hash, like every Connect key; the client keeps the plain key in its own config.

| Method | Path | Notes |
|---|---|---|
| GET | `/api/project/agent-connections` | `{connections, url, role}`: your active agent keys for this project and the server address |
| POST | `/api/project/agent-connections` | `{client: claude-code\|codex\|cursor\|vscode\|gemini-cli\|windsurf\|other}` → 201 `{connection, secret, url, client}`; the secret appears only here. At most 10 per person per project |
| DELETE | `/api/project/agent-connections/{id}` | Disconnects (revokes) |

Each project has its own address, `/workspace-mcp/<project id>/<project name>-mcp` (for example `/workspace-mcp/0b6f…/mula-mcp`), on `http://127.0.0.1:8000` until `MULA_PUBLIC_URL` is set, then on `<MULA_PUBLIC_URL>`. The id decides the project, so two projects with the same name never clash and renaming one never breaks a connection; the name part is only there to be readable. `tools.ProjectPath` serves every form at the one MCP endpoint and passes the id along in a header only it sets (a client's own copy is dropped). An agent key on another project's address is a 404. The plain `/workspace-mcp/` still works, with the project from the key or `X-Mula-Project`. The hosted Caddy config (`docker/Caddyfile.public`) passes `/workspace-mcp/*` on to the API, and the SDK's DNS-rebinding check also allows that host.

## Signing in with OAuth (apps that only take a URL)

The Claude app's and claude.ai's **Add custom connector** take a name and a URL, with no headers, so the server also speaks MCP's OAuth (`oauth.py`, `oauth_routes.py`, migration `0014_mcp_oauth`). Paste the project's address from the Workspaces page, and the app:

1. gets a 401 whose `WWW-Authenticate` names the protected-resource metadata (`/.well-known/oauth-protected-resource` plus the address's path; for a project's address, the approval page then offers only that project), which names this server as the authorization server (`/.well-known/oauth-authorization-server`, issuer = the site root);
2. registers itself (`POST /oauth/register`, dynamic client registration; redirect URIs must be HTTPS, or HTTP to localhost);
3. opens `/oauth/authorize` with PKCE (S256 only). That page is plain HTML served by the API, because on the VPS only the API is public. The person signs in with their Mula username and password (the same 5-tries lock as the web sign-in, `auth.service.verify_password`), picks a project and presses **Allow**;
4. swaps the one-time code (5 minutes, single use, PKCE-checked, redirect URI must match) for an access token at `POST /oauth/token`.

The access token **is an agent key** for that project, labelled with the app's name. It shows in the project's Connect a coding agent list, and Disconnect revokes it. It doesn't expire on its own, so there are no refresh tokens. The page escapes every value, can't be framed, runs no scripts, and never redirects to an address the app didn't register.

The panel's **Claude app** choice shows only the URL to paste.

## A linked agent is required

Nothing is linked by default. Each person adds their own **Claude** and/or **ChatGPT** login in **Settings → Coding agents** (`connect/linking.py`, migration `0016_linked_agents`); the Mula Connect helper on their computer reports which login it sees, and only a fingerprint reaches Mula. On **every tool call** (`tools.caller_project`), after the membership check:

- a connection made for Claude (Claude Code, or an OAuth app named like Claude / claude.ai) needs **Claude** linked;
- one made for ChatGPT (Codex, or an app named like ChatGPT / OpenAI / Codex) needs **ChatGPT** linked;
- any other app (Cursor, VS Code, Gemini CLI, Windsurf, Other) and a computer key need **at least one** linked agent.

Otherwise the tool answers "Link Claude to your Mula account (Settings → Coding agents) to use these tools." The key stays valid, so linking again makes the same connection work without reconnecting; removing the link stops it at once. Each key's agent is `connect_keys.agent`, set from its app's name when it is made (`linking.agent_for_client`) and filled in for older keys by the migration. A Claude Code or Codex connection can't be made, and the OAuth page refuses a Claude or ChatGPT app, until that agent is linked.

## Signing in (both kinds of key)

- `Authorization: Bearer mula_agent_…`: an agent key (above).
- `Authorization: Bearer mula_connect_…`: a computer key from Settings → Connect a computer. It also needs `X-Mula-Project: <project id>`, since it isn't tied to one project.
- Membership is checked on **every tool call**, so a removed teammate loses access immediately. A project they aren't on is the same 404 as a missing one.
- The gateway also checks the key before MCP runs, so a wrong or revoked key fails at connect time with 401.

## Roles

| Role | May |
|---|---|
| owner, editor | everything below |
| member | read only (as in Mula, where members chat in Plan mode only) |

Writes also wait (409, "… is changing this project's files") while a Mula Connect turn holds the project's lease (`connect/lease.py`).

## Tools

| Tool | Does |
|---|---|
| `list_workspaces` | Workspaces with stages and Draft/Ready status |
| `read_workspace` | SKILL.md, every file, validator findings |
| `read_workspace_file` | One workspace file |
| `validate_workspace` | The validator's findings; no errors = Ready |
| `list_runs` | A workspace's runs and builds with stage progress |
| `read_run_file` | A file in a run's folder (earlier stages' outputs, ICM Layer 4) |
| `read_harness_file` | Mula's builder harness (`.mula/harness/`); SKILL.md also lists its files |
| `list_chats` | The project's chats, newest first: general chats and every workspace's runs and builds, with message counts (up to 100) |
| `read_chat` | A chat's context (workspace run or build and its stages, who is answering now) and its latest messages with authors and the tools Claude used (one-line summaries; tool inputs and full results stay in Mula). Up to 200 messages and about 200,000 characters per call; `before` pages back. Any role may read |
| `start_run` | `kind=run` (Ready workspaces only) or `kind=build`. Creates an ordinary workspace chat titled "Run/Build by <user> over MCP", so it shows on the workspace page |
| `write_output` | Saves a file into a stage's `output/` of that run or build (replaces) |
| `create_workspace` | A new Draft (SKILL.md only) |
| `write_workspace_file` | Creates or replaces a workspace file, returns the validator's findings |
| `delete_workspace_file` | Deletes a workspace file (never SKILL.md) |

Prompts `run_workspace` and `build_workspace` show up in Claude Code as `/mcp__mula-workspaces__…` slash commands.

## Limits and safety (`files.py`)

- Paths are relative, without `..`, a leading `/`, `~` or `\`, at most 300 characters.
- Nothing on the way may be a symbolic link. Links are refused, never followed, and left out of listings.
- Text only. Workspace files are capped at 256 KB (the validator's cap); stage outputs at 1 MB.
- Writes go to a temporary file and are renamed into place.

## Not yet

- Until Mula is hosted (M3: public HTTPS with `MULA_PUBLIC_URL`), the server listens on 127.0.0.1 only, so only agents on this computer can connect.
- Codex's setup follows its documented config keys but hasn't been tried here (Codex isn't installed on this machine).

## Tests

`tests/test_workspace_mcp.py` makes real JSON-RPC calls over HTTP. From `server/`: `.venv/bin/python -m unittest src.features.workspace_mcp.tests.test_workspace_mcp`.

## Which apps connect

Any app that speaks MCP over Streamable HTTP. The Workspaces panel has a ready setup for each of these:

- **Sign in by themselves (OAuth, no key):** the Claude app and claude.ai, ChatGPT (developer mode connectors), and any other app that discovers MCP sign-in from a 401. They get the project's address with a fresh tag.
- **A key in their settings:** Claude Code (a command), Codex (`config.toml`), Cursor, VS Code (`servers`), Gemini CLI (`httpUrl`), Windsurf (`serverUrl`), and a common `mcpServers` JSON for the rest.

Sign-in return addresses may be HTTPS, HTTP to this computer, or a desktop app's own scheme (`cursor://…`, `com.example.app:/…`, RFC 8252); schemes a browser would run itself (`javascript:`, `data:`, `file:` …) are refused. PKCE is required for every app.
