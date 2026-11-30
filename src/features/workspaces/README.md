# Workspaces (client)

The pages for ICM workspaces (server side: `server/src/features/icm/README.md`). They show only in Claude Code mode; `ModeSwitch` keeps the Hermes pages (`features/team`, `features/inventory`) otherwise. Not to be confused with `features/workspace` (singular), the account's list of projects.

Inside a project, people see workspaces as **Agents**: the sidebar item, page titles, cards, buttons and messages say "agent". Addresses (`/workspaces/…`), code names and the API keep "workspace", and so do the chat starters sent to the ICM builder, which works in workspaces.

| Route | Component | Shows |
|---|---|---|
| `/projects/<id>/workspaces` | `WorkspacesPage` | A dashed **New workspace** card first (owner): a name (saved as a folder name, previewed) and an optional "what it's for", then **Create** makes a Draft and opens its build chat. Then the workspace cards (Draft or Ready, origin, stages, runs). **Add from inventory**, **Upload .zip**, and **Set up ICM here** for a chosen folder without the template. |
| `/projects/<id>/workspaces/<name>` | `WorkspaceDetailPage` | Draft: **Continue building** and its build chats; runs wait until it is Ready. Ready: **Start a new run**, the runs with a stage strip each, **Edit workspace**, **Save to my inventory**, and any build chats. Both: **Download .zip** and the validator's findings. |
| `/projects/<id>/workspaces/<name>/chats/<chatId\|new>[?build=1]` | `WorkspaceChatPage` | The project chat (`features/project/ProjectChat` with `workspace` and `kind`), its own starters, and above the composer the stages (the harness's for a build chat), the status, and the chat's folder. They refresh after each reply. |
| `/projects/<id>/inventory` | `WorkspaceInventoryPage` | The workspaces saved in your account: **Add to this project**, **Download .zip**, **Upload .zip** (owner). |

`/projects/<id>/agents` still shows My agents in Hermes mode and moves on to Workspaces in Claude Code mode; `/workspaces` does the reverse in Hermes mode.

`services/workspaces.ts` holds every API call (all through `projectFetch`) and the pure helpers (name regex, `slugify`, zip pre-checks, labels, starters, links), tested in `tests/workspaces.test.mjs`. Styles: `workspaces.css` (`ws-` classes) on top of `features/chats/chats.css`; buttons are ink, never mint.
