# ICM workspaces (server)

Mula's take on Jake Van Clief's Interpretable Context Methodology ([RinDig/Interpretable-Context-Methodology](https://github.com/RinDig/Interpretable-Context-Methodology), MIT, vendored at `server/icm/upstream/`, revision in `revision.txt`). **One workspace is one ICM workflow. A chat with it either runs it (one chat, one run) or builds/edits it with Mula's harness.**

> "Workspace" here means an ICM workspace inside a project. Older code also says workspace for a project (`features/workspaces`, `.runtime/workspaces/<project>/`, the Sidebar's `"workspace"` section for Chat); those are unrelated.

## Files in a project folder

```
<project>/
├── AGENTS.md, CLAUDE.md ("@AGENTS.md")   Layer 0, from server/icm/project/ (the owner's once written)
├── .mula-icm                             the template was installed once; never re-installed
├── .mula/harness/                        Mula's builder harness (server/icm/harness/), replaced when it changes
├── .claude/skills/<workspace>/           one workspace (a Claude Code skill)
│   ├── AGENTS.md, CLAUDE.md ("@AGENTS.md") Layer 0: folder map, triggers, routing, what to load
│   ├── CONTEXT.md                        Layer 1: task routing, shared resources
│   ├── SKILL.md                          frontmatter name + description; points to AGENTS.md
│   ├── setup/questionnaire.md            fills {{PLACEHOLDERS}} once
│   ├── shared/                           Layer 3 for every stage
│   └── stages/NN-name/CONTEXT.md         Inputs (Layer | Source | File | Section | Why) / Process / Outputs …
└── icm/<workspace>/
    ├── <YYYY-MM-DD>-<chat8>/NN-name/output/      a run chat (Layer 4)
    └── builds/<YYYY-MM-DD>-<chat8>/NN-name/output/  a build or edit chat's notes
```

In the Inputs table, Layer `3` paths are relative to the workspace folder, Layer `4` paths name an earlier stage's `NN-x/output/…` in the same run, and `user` is the conversation. Outputs are always under the stage's own `output/`. The canonical format is `server/icm/harness/references/workspace-format.md`.

## Draft and Ready

**New workspace** (`POST /api/workspaces {name, description}`) writes only `SKILL.md`. The validator then reports `no-stages`, so the workspace is a **Draft**. Its build chat runs the harness, which writes the stages straight into the workspace folder, with the owner approving each write. As soon as the validator finds no errors, the workspace is **Ready** and run chats are allowed (a run chat on a Draft is 409). A build chat on a Ready workspace is an edit: the harness reads what's there and changes only what the owner asks.

## Modules

| File | Does |
|---|---|
| `validator.py` | `validate_workspace(folder)` → `Issue`s. Errors: frontmatter, missing sections, Layer column, Layer 3 files that don't exist, Layer 4 paths to a later stage, outputs outside `output/`, `..`/absolute/symlink paths, placeholders without a question, inline conditionals. Warnings: line limits (80 / 200), em dashes, naming, unused questions. Pure; reads at most 1000 files of 256 KB. |
| `install.py` | `ensure_project_template` (private folders, from `claude_code/service.private_folder`; logs and never raises): installs AGENTS.md/CLAUDE.md once, keeps `.mula/harness/` equal to Mula's copy (swapped in by renames), and removes the old `.claude/skills/agent-builder/` only if every file matches `server/icm/legacy/agent-builder.sha256`. `install_template` is the owner's button for a chosen folder (409 with the clashes). |
| `workspaces.py` | Lists workspaces with their status; `create_draft`; run and build folders; stage status (COMPLETE when `output/` has files); the two fixed `--append-system-prompt` notes, built only from the validated name and Mula's own paths. |
| `files.py` | Copies a folder into a project through a staging folder and a rename; never overwrites, never follows symlinks. |
| `archive.py` | Zip export (workspace folder only, never runs) and untrusted import: 5 MB / 20 MB unpacked / 300 entries, text files only (plus `.ts`/`.tsx` inside `tools/<name>/`), one top-level folder, no links or escapes. `node_modules/` and `.tools/`, which running an agent locally adds, are skipped. |
| `tools.py` | An agent's tools (`tools.json`): a Node.js runtime (installed from nodejs.org, SHA-256 checked, into `~/.mula/tools/`) or an npm project in `tools/<name>/` with its lockfile, installed once per computer into `~/.mula/tools/<id>-<fingerprint>` (a hash of the project's files, so agents with the same project share one install and a changed project gets a new one; `npm ci --ignore-scripts`, fixed preparation steps such as Remotion's browser, then a `mula-installed.json` mark). Data only, never commands. `guide` writes `setup/tools.md`, the steps any AI follows before the first stage, asking the owner once; `library.put` rewrites it on every save. The validator errors on a bad declaration or a source file outside `tools/<name>/`, and warns when the steps are stale or `AGENTS.md` doesn't route to them. Design: `docs/design/agent-tools.md`. |
| `compose.py` | The agent builder's generator: `AgentSpec` (each layer's fields, as `/agents/new` sends them) → `{path: text}` for SKILL.md, AGENTS.md, CLAUDE.md, CONTEXT.md, `shared/`, and each `stages/NN-slug/CONTEXT.md` with its references. Stage order is list order; a Layer 4 input names an earlier stage and output by position and becomes that output's path. Free text is kept to one line and stripped of `|` and backticks inside tables. Pure; `ComposeError` for wiring that can't run. `read_back` / `editable_spec` parse an agent in that shape back into an `AgentSpec`, only when composing it gives exactly the same files (else the dashboard edits files). |
| `library.py` | The per-account inventory (`library_workspaces` table, files in `.runtime/library/<account>/<name>/`); saving bumps the version. A project's Draft can't be saved here; an agent from the builder can be a Draft (parts left for later), saved a piece at a time (`require_savable`: a Ready agent stays Ready) and never added to a project until it's Ready. Listings and the dashboard carry its `status`. |
| `routes.py` | `/api/workspaces`, `/api/inventory/workspaces`, `/api/icm/template`. Writes are owner only; another project's workspace or chat is 404. `GET /api/inventory/mine` lists the signed-in account's own inventory with no project, for the Workspace page's Agents section. `POST /api/inventory/catalogue/{name}` copies a Catalogue agent (`server/icm/catalogue/<name>/`, validated first) into that inventory, also with no project. `POST /api/inventory/agents` saves an agent from the agent builder (composed, then validated; with no description or no stages it is saved as a Draft; 409 if the name is taken); `POST /api/inventory/agents/check` returns the validator's findings and the files it would write, and saves nothing. The dashboard: `GET /api/inventory/agents/{name}` (files, findings, `spec` or null), `PUT /api/inventory/agents/{name}` (the whole agent, renaming it if the name changed; only for agents `editable_spec` reads whole, else 409) and `PUT /api/inventory/agents/{name}/stages` (any agent's stages in a new order, with stages added, removed or changed: kept folders are renumbered keeping their names, every mention of them in the agent's files is rewritten, unchanged stages keep their text; `compose.restructure`) and `PUT /api/inventory/agents/{name}/stages/{folder}` (one stage's contract and references, for any agent whose stage `read_stages` reads back exactly; other files untouched; a stage may read the agent's other files by path, `other_files` in the detail) `PUT /api/inventory/agents/{name}/identity` (name, title and description for any agent: renames the folder, keeping the version, and rewrites the headings that name it) and `PUT /api/inventory/agents/{name}/file` (one existing text file); every save is validated and bumps the version. `GET /api/inventory/agents/{name}/download` is the saved agent as a .zip with no project, the same zip as the project-scoped inventory download. |

## Chats with a workspace

`POST /api/chat` with `workspace` and `kind` (`run` or `build`). The first message creates the chat (`chats.workspace`, `chats.kind`, `chats.run_path`, migration `0010_workspaces`) and its stage output folders, then runs Claude Code with the matching note. General chats have `workspace` NULL and are the only ones the Chats page lists.

## Outside coding agents

Claude Code, Codex and other MCP clients can read, run and build these workspaces through the workspace MCP server at `/workspace-mcp/` (`features/workspace_mcp/README.md`). Its runs and builds are ordinary workspace chats here.

## Tests

`server/src/features/icm/tests/` (validator, archive, install, compose, tools, routes). Run from `server/`: `.venv/bin/python -m unittest discover -s src/features/icm -t .`.
