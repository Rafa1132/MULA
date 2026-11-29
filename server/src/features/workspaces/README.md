# Workspaces and projects (server)

A **workspace** is what an account signs into; it holds **projects**. Each project is one business with its own Operator conversation, agents and their settings, map layout, forecasts, agent requests, memory store and vault (`.runtime/workspaces/<project>/memory/`) and runtime profile (`mula-<project>`). The tables are in migration `0002_workspaces_projects`.

## What it does

- **Sign-up** creates the account's workspace in the same transaction (`create_workspace`). It has no project until the owner makes one.
- **Projects** are created by the workspace owner with an optional name (`clean_name`: trimmed, blank means none, up to 80 characters) and an optional description (up to 300 characters), either with **New project** or by confirming a project the assistant proposed (`orchestrator/proposals.py`). A workspace holds up to `MAX_PROJECTS` (20); `insert_project` checks it under a lock on the workspace row, so two requests can't both take the last place (409). A project with no name is shown as "Untitled project" (`public_project` returns both `name` and `display_name`) until the owner renames it. Creating a project provisions its runtime profile; if that fails the request returns 503 and the project still exists, and the next start of `./run.sh` provisions it.
- **Access:** `access.current_project` is the dependency every project feature uses. It reads the `X-Mula-Project` header and returns the project only when the signed-in account has a `project_members` row for it: no header is 400 ("Open a project first."), an unknown project or one the account isn't a member of is 404, so other accounts' project ids are never confirmed. Only owners can rename (403 for members).
- **Existing data:** the migration gives every existing account a workspace and one project whose id is the account id, holding its conversation. The memory folder and runtime profile were already named after that id, so nothing moved on disk.

## Endpoints

| Method | Path | Notes |
|---|---|---|
| GET | `/api/workspace` | `{ id, name, projects, max_projects }` for the signed-in account |
| GET | `/api/projects` | The projects the account belongs to, oldest first |
| POST | `/api/projects` | `{ name?, description? }`; 201 with the project; 409 when the workspace is full |
| PATCH | `/api/projects/{id}` | `{ name }`; empty clears it (Untitled). Owner only |
| GET | `/api/project` | The project in `X-Mula-Project`, with the account's `role` |

## Files

| File | Purpose |
|---|---|
| `service.py` | Workspace and project records, names, membership, profile provisioning |
| `access.py` | `current_project`, the project-scoping dependency |
| `members.py` | Teammates: roles, adding by username, removing |
| `routes.py` | The endpoints above |
| `tests/test_workspaces.py` | Naming and Untitled, membership (400/404), per-project memory and conversation, migration backfill |
| `tests/test_members.py` | Adding, roles, owner-only rules, removing and leaving |

## Teammates (`members.py`)

- **Roles** (`project_members.role`, migration `0011_project_teammates`): `owner` (made the project; manages teammates), `editor` (may let Claude Code change the project: Allow / Deny, file-changing modes, Auto) and `member` (sees the project and its chats; talks to Claude in Plan only mode). `members.can_change(project)` is the check the Claude Code routes use.
- **Adding** is by Mula username (the teammate signs up first); no invite links or emails. The owner can't be demoted or removed, and a teammate can leave. Removing someone ends their access on their next request, since every project request checks membership.
- A shared project appears in the teammate's own project list (`GET /api/projects`), with their role.

| Method | Path | Notes |
|---|---|---|
| GET | `/api/project/members` | `{ members: [{account_id, username, role, you}], role }`, owner first. Any teammate |
| POST | `/api/project/members` | `{ username, role: editor\|member }` → 201. Owner only; unknown username 404, already on it 409 |
| PATCH | `/api/project/members/{account_id}` | `{ role }`. Owner only; the owner's own role 409 |
| DELETE | `/api/project/members/{account_id}` | 204. The owner removes anyone else; anyone may remove themself (leave) |

## Not yet

Running teammates' turns on their own computers with their own Claude login, with the project's files synced from Mula (Mula Connect, planned), and a GitHub connection per project ("Coming soon" on `/workspace`). Archiving a project (`archived_at`) has no endpoint yet.
