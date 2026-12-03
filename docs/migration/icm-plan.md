# ICM migration plan (Part B, Phase 0)

> **Update 2026-12-03.** Hermes is gone, so the "stays on Hermes" rows below are closed: the owner chose to remove the Operator's Hermes mode, My agents (agent chats, brains, profiles, A2A, ACP), Forecasting, Customer Service's AI replies (the inbox and tickets stay), the workspace assistant's chat (onboarding and personality stay) and the WhatsApp setup page, and to drop their tables (migration `0018_remove_runtime_agents`). The knowledge base stays.

Status: **proposal, awaiting owner approval. No Part B code has been written.**
Written on branch `icm-implementation` (cut from `current-work` at `c03f403`; see "Branch base" below).

ICM (Interpretable Context Methodology): numbered folders are stages, plain markdown files carry each stage's prompt and context, and the folder structure does the orchestration. Mula changes in three ways: one core agent that swaps profiles per task (instead of agents messaging each other), parallel work as independent runs that join at the end, and Hermes removed as the runtime, but only after its replacement passes its tests.

## 0. Where things stand

| Item | State |
| --- | --- |
| Part A: CLI adapter layer (`server/src/features/cli_adapters/`) | Done, 39 backend tests pass. Claude Code, Codex CLI (flags unverified, see below) and generic adapters behind `start / stream / cancel / result`. |
| Part A: UI (Inventory cards, task form, live output, result, kill switch) | Done, 248 frontend tests pass, typecheck clean. Not yet exercised in a browser against a signed-in session. |
| Real `claude` run through the adapter | **Not run.** It spends the owner's Claude subscription usage, so it waits for explicit permission. |
| Codex CLI | **Not installed on this machine**, so its flags could not be read from `codex exec --help`. `backends.json` leaves them empty; the card shows "needs setup" and a run refuses to start. |
| Phase 1 (+ much of 2 and 3): workspaces | **Done as "one workspace = one ICM workflow = one Claude Code skill"** (owner direction, following Jake Van Clief's ICM at `02ba5d8`, vendored in `server/icm/upstream/`). See `server/src/features/icm/README.md`. Workspaces live in `<project>/.claude/skills/<workspace>/` (SKILL.md, `stages/NN-name/CONTEXT.md` contracts, references, setup questionnaire). A chat either runs a workspace (outputs in `icm/<workspace>/<run>/NN-name/output/`) or builds/edits it with Mula's hidden harness (`.mula/harness/`, adapted from workspace-builder; notes in `icm/<workspace>/builds/`). **New workspace** makes a Draft that the build chat fills in place; it turns Ready when the validator finds no errors. Workspaces can be saved to a per-account inventory (V1, V2, …), downloaded and uploaded as .zip. Phase 2's "one core agent" is the Claude Code session; Phase 3's isolation is the per-run folder. Joins, the per-stage tool allowlist and Phases 4–5 remain open. |
| Step A2: unroute chat turns from Hermes to Claude Code | **Done a different way, in two stages** (owner direction): the project chat now runs as a real Claude Code session per chat (`MULA_CHAT_RUNTIME=claude-code`, `server/src/features/claude_code`, Chats page, `/` menu, Allow/Deny in the chat). It uses no Operator persona, Mula tools or memory, so the tool-access question in section 6 (item 1) is settled by not offering Mula tools. Forecasting and Customer Service stay on Hermes. The Board left Hermes on 2026-12-03 (decision 2). |

### Owner decisions already made

1. **Branch base:** `icm-implementation` is cut from `current-work`, not `main`. `main` is 7 commits and 161 files behind and has no Board (kanban), Customer Service, knowledge base or WhatsApp channel.
2. **The kanban is Mula's own (changed 2026-12-03).** Until then the Board stayed on the Hermes kanban, which kept the gateway and install. The owner then asked for the kanban to be separated: the Board is now a plain kanban in PostgreSQL (`server/src/features/board`, migration `0017_board`) that tracks who is supposed to work on each card (a teammate or an agent) and runs nothing. An agent loop over cards is deferred. The old Hermes boards held no cards, so nothing was migrated. The Board no longer blocks Phase 5; Forecasting, Customer Service, My agents and the workspace assistant still do.
3. **Forecasting and Customer Service are out of scope for now.** They keep running on Hermes. Only the Operator (and, if approved, the workspace assistant) is a candidate to move first.

## 1. Every file and function that touches Hermes

Searched with a case-insensitive grep of the tree (excluding `node_modules`, `.runtime`, `.git`, `.venv`). "Hermes" in Mula's own docs is also called "the Mula runtime" or "the gateway". Upstream: NousResearch/hermes-agent, pinned in `server/hermes/revision.txt`.

### 1.1 Chat transport (the part Step A2 and Phase 2 replace)

| File | What | Notes |
| --- | --- | --- |
| `server/src/features/operator/runtime.py` | `HermesError`, `profile_agent`, `request_headers`, `check_status`, `sse_events`, `configured_models`, `require_model`, `account_base_url`, `stream_chat`, `chat`, `check_readiness` | The single chat adapter. Posts to `<gateway>/p/<profile>/v1/chat/completions` with `X-Hermes-Session-Id: mula-<agent>-<session>`. **Every** agent turn goes through `stream_chat`. |
| `server/src/features/operator/agent.py` | `operator_reply`, `operator_stream` | Wraps `runtime.chat` / `runtime.stream_chat` for the Operator. |
| `server/src/features/operator/routes.py` | catches `HermesError` (lines ~121, ~179) | Operator chat endpoints. |
| `server/src/features/agents/routes.py` | `agent_turn`, `agent_events`, `approved_events`, `operator_relay`, `agent_relay` | Per-agent chat, A2A approval relay. Calls `stream_chat`. |
| `server/src/features/agents/service.py` | `answer_as`, `system_prompt`, `issue_ticket`, `request_session` (imports `chat`) | Runs the target agent for an A2A request. |
| `server/src/features/support/service.py` | `agent_reply` (imports `chat`, catches `HermesError`, ~line 331) | Customer Service replies on WhatsApp. **Out of scope for now.** |
| `server/src/features/orchestrator/assistant.py` | calls `runtime.chat` (~line 117), catches `HermesError` | The workspace assistant. |
| `server/src/features/forecasting/routes.py` | catches `HermesError` (~line 54) | Forecast explanation. **Out of scope for now.** |
| `server/src/features/team/routes.py` | `configured_models`, catches `HermesError` | Lists which brains the gateway serves. |
| `server/src/features/agents/tools.py` | `EXPECTED` includes `HermesError` | MCP tool error mapping. |
| `server/src/main.py` | `/health` (`"runtime": "hermes"`), `/ready` (`check_readiness`), lifespan refuses to start if any profile has runtime memory on | Readiness tied to the gateway. |

### 1.2 Configuration and profiles

| File | What |
| --- | --- |
| `server/src/common/config.py` | `HERMES_BASE_URL`, `HERMES_API_KEY`, `HERMES_MODEL`, `HERMES_TIMEOUT_SECONDS`, `HERMES_HOME`, `MULA_TOOLS_KEY`, `MULA_PROFILE_KEY_SEED`, `MULA_MODEL_BASE_URL` |
| `server/src/common/profiles.py` | per-account runtime profiles: `profile_name`, `profile_key` (HMAC of `MULA_PROFILE_KEY_SEED`), `profile_dir`, `profile_base_url`, `profile_env`, `profile_config`, `ensure_profile`, `announce_profile`, `ensure_served`, `profile_memory_is_off`, `existing_profiles`, `profiles_with_runtime_memory`; `MIRRORED_SECRETS` copies `MULA_TOOLS_KEY`, `ANTHROPIC_API_KEY`, `OPENROUTER_API_KEY` into each profile's `.env` |
| `server/src/common/runtime_control.py` | gateway control socket: `socket_path`, `served_profiles`, `process_alive`, `rescan_profiles`, `ensure_served` (verb `rescan-profiles`) |
| `server/src/common/brains.py` | brain registry; each brain maps to a gateway `model_routes` alias (`qwen`, `claude-haiku/sonnet/opus`, `qwen-openrouter`) |
| `server/src/common/agent_catalog.py` | loads `server/agents/*.md`; `SAFE_TOOLSETS` (runtime toolsets owners may enable); comment ties `SAFE_TOOL_NAMES` to `scripts/apply_hermes_profile.py` |
| `server/hermes/config.yaml`, `server/hermes/profile.config.yaml`, `server/hermes/SOUL.md`, `server/hermes/revision.txt` | root and per-account runtime config, shared identity, pinned upstream commit |
| `server/.env.example`, `server/.env.hermes` (git-ignored), `.runtime/hermes/.env` | secrets and settings (values not inspected) |

### 1.3 Install, start and migration scripts

`server/scripts/install_hermes.sh`, `start_hermes.sh`, `setup_hermes.py`, `apply_hermes_profile.py` (patches upstream source), `provision_profiles.py`, `connect_agents.py` (adds the `mcp_servers.mula` entry), `enable_claude.py`, `enable_openrouter.py`, `cloud_brains.py`, `migrate_memory_entries.py`, `migrate_sqlite_to_postgres.py`, `generate_welcome_audio.py`, `mula_acp.py`. Launchers: `scripts/run.py` (starts Ollama, DB, API, **Hermes**, Next.js in that order), `run.sh`, `run-remote.*`, `docker/api-start.sh`, `Dockerfile.api`, `docker-compose.yml`, `docker-compose.vps.yml`, `docker/README.md`.

### 1.4 Kanban (separated from Hermes on 2026-12-03)

Nothing left. The Board is Mula's own (`server/src/features/board`, PostgreSQL); `board/runtime.py`, `enable_kanban.py` and `MULA_HERMES_BIN` are gone. `server/hermes/config.yaml` keeps a `kanban:` block with dispatch off, only as a safety default. Existing installs may still have `.runtime/hermes/kanban.db` and `.runtime/hermes/kanban/` (empty boards); they're unused.

### 1.5 Skills, memory, gateway, cron

| Area | What exists today |
| --- | --- |
| **Skills** | None used. Every profile writes `.no-bundled-skills`; Mula has no skills of its own. ICM's `skills/` folder is new, not a migration of existing skills. |
| **Memory** | The runtime's own memory is **off** (`memory_enabled`, `user_profile_enabled` false); `main.py` refuses to start otherwise. Mula's memory is its own: `server/src/features/memory/` (append-only SQLite `.runtime/workspaces/<project>/memory/store.sqlite3`, regenerated `MEMORY.md`, Obsidian-style `notes/`, `pipeline.py` filters credentials and card numbers). Only the Operator writes it, through the `remember` MCP tool or `/remember`. This maps almost directly onto ICM's `memory/` and is **not** a Hermes memory to migrate. |
| **Gateway** | Hermes API server on `127.0.0.1:8642`, `gateway.multiplex_profiles: true`, one profile per account and agent (26 profiles on this machine). Its kanban dispatcher is no longer used by Mula. |
| **Cron** | None. No Mula code or config schedules anything with Hermes cron. (Nothing to replace in Phase 5.) |
| **Tools (MCP)** | Mula's own MCP server at `/mcp` (`features/agents/tools.py`, `ToolGateway`), bearer `MULA_TOOLS_KEY`, per-turn tickets. Hermes is a client of it. This stays; ICM executors would be clients too. |

## 2. Every agent-to-agent message path, and its stage handoff

| # | Path today | Where | ICM replacement |
| --- | --- | --- | --- |
| 1 | `ask_agent` tool: Operator asks Forecasting (A2A `message/send`); a row in `agent_requests`; owner approves (`approve_request`) or it is pre-approved (`auto` link); `answer_as` runs the target in a separate session; answer becomes A2A artifacts; `operator_relay` runs a turn by the asker to relay | `agents/service.py`, `agents/routes.py`, `a2a/*`, `team.link_mode` | A **stage handoff**: stage `10-ask-specialist/` writes `runs/<id>/question.md`; the owner-approval gate is a stage property (`approval: required`); the specialist profile runs in stage `20-answer/`; a join stage `30-relay/` merges the answer for the Operator profile. Link modes (`ask/auto/off/none`) become per-stage `approval:` values. |
| 2 | Board: `board_add_card` / `board_comment` hand a task to another agent through the kanban; cards start blocked and run only when the owner presses Start | `features/board/*` | **Done differently:** the Board is Mula's own kanban (no runtime); a card only tracks who should work on it. Later, a card may become a queued stage run. |
| 3 | Customer Service `handoff_create`: opens a `support_tickets` row; the agent stops replying to that customer until resolved | `support/service.handoff_from_tool` | A stage output `handoff.md` plus owner-approved send. **Out of scope for now.** |
| 4 | Workspace assistant `create_project`: writes `project_proposals`; the owner confirms with a button | `orchestrator/*` | A stage with `approval: required` whose output is a proposal file. |
| 5 | ACP (`mula_acp_*` client keys): an editor talks to one agent; the turn runs at depth 1 and cannot delegate | `features/acp/`, `scripts/mula_acp.py` | A stage invoked by an external client; depth-1 rule becomes "a stage cannot start stages". |
| 6 | Delegation depth rule: a delegated turn (depth 1) cannot call `ask_agent` | `agents/service.issue_ticket(depth=)` | Structural: stages declare dependencies in `CONTEXT.md`; nothing starts another stage at run time. |
| 7 | Hermes's own delegation tools | disabled (`SAFE_TOOLSETS` excludes them) | Nothing to replace. |

## 3. Each current agent mapped to an ICM profile

Profiles are markdown files: role, instructions, tool allowlist, approval rules, readable memory scope. Tool names are today's MCP tools; the allowlist is enforced by the core loop in Phase 2 (today the tools enforce it per ticket in `agents/service.py`).

| Agent today | ICM profile | Instructions | Tool allowlist | Approval rules | Memory scope (read) | Phase |
| --- | --- | --- | --- | --- | --- | --- |
| **Operator** (`server/agents/operator.md`) | `profiles/operator.md` | persona text from the agent file | `ask_agent`, `remember`, `board_list`, `board_add_card`, `board_comment`; optional runtime toolsets `web, vision, image_gen, todo, session_search` (owner-enabled) | `remember` (memory write) needs owner approval; `board_add_card` only adds a To do card, which runs nothing | business + owner memory | First to move |
| **Forecasting** (`forecasting.md`; the Finance bubble bot) | `profiles/finance.md` | persona | `ask_agent`, `calculate_forecast`, `latest_forecast`, `board_list`, `board_comment` | none that write | business memory (read-only) | **Deferred by owner** (stays on Hermes) |
| **Customer Service** (`customer_service.md`; the Support bot, template only) | `profiles/support.md` | persona; customer text is untrusted | `knowledge_search`, `handoff_create`; **no** runtime toolsets | every outbound customer message and every ticket needs owner policy; no memory access | knowledge base only | **Deferred by owner** (stays on Hermes) |
| **Workspace assistant** (orchestrator; the orb) | `profiles/orchestrator.md` | `personality.render_soul` output + shared identity | `create_project` | project creation needs owner confirmation | per-project memory summaries + `USER.md` | Candidate after the Operator, if approved |
| *Sales* (art exists, `src/features/team/services/avatar.ts`) | `profiles/sales.md` | none yet | none | n/a | n/a | **Not an agent today.** The brief names `sales.md`; there is nothing to convert. Proposal: create the file only when a sales agent exists. |
| *Inventory* (art only) | n/a | none | none | n/a | n/a | Not an agent today. |

## 4. Proposed order, with risks and a rollback for each phase

Each phase is its own commit group on `icm-implementation`, so it can be reverted alone (`git revert <range>`), and nothing is pushed.

### Step A2: unroute Operator chat to Claude Code (before Phase 1)

Add a per-agent switch (`MULA_CHAT_RUNTIME`, default `hermes`) used by `operator/runtime.stream_chat`; the Operator turn goes through the Part A adapter (`claude -p --output-format stream-json`). Forecasting and Customer Service never switch.

- **Risks:** subscription usage and rate limits per chat turn; CLI spawn latency; conversation history (CLI runs are stateless, so history must be replayed from Postgres `messages`); how Claude Code reaches Mula's tools without leaking `MULA_TOOLS_KEY` (see section 6); the per-turn ticket and memory summary land in the system prompt, which must not appear in `ps` output.
- **Rollback:** set `MULA_CHAT_RUNTIME=hermes` (no deploy needed); revert the commit group.

### Phase 1: workspace layout and validator

> **Done differently** (see section 0): skills under `.claude/skills/` instead of `profiles/` and `stages/` at the root, runs under `icm/` instead of `runs/`. Naming follows ICM: they are **workspaces** (first called teammate agents). The builder is not a workspace but a built-in **harness** in `.mula/harness/`, which writes a Draft workspace in place with the owner approving each write; the earlier "Install agent" step is gone. A questionnaire question whose placeholder no longer appears is a warning, not an error (normal once setup has filled the placeholders in).

`CONTEXT.md`, `profiles/`, `stages/`, `runs/`, `memory/`, `skills/`, and a validator (every stage has input and output; every referenced profile exists; no stage writes outside its run folder).
- **Risks:** a second source of truth for agent personas (`server/agents/*.md` vs `profiles/*.md`); validator false negatives on path tricks (`..`, symlinks).
- **Mitigation:** profiles are generated from or point at the agent files until Phase 5; validator resolves real paths and rejects symlinks.
- **Rollback:** revert the group; no runtime depends on the new folders yet.

### Phase 2: core loop

One core agent process loads `CONTEXT.md`, the stage's profile and only the files that stage needs, runs, writes to `runs/<id>/`, unloads. Every tool call goes through the active profile's allowlist; refused calls are logged.
- **Risks:** allowlist bypass through the MCP gateway (today's ticket check is the second line of defence and must stay); prompt injection from customer text or tool output changing behaviour; a stage editing its own profile or `CONTEXT.md`.
- **Mitigation:** profile and `CONTEXT.md` mounted read-only for the run; tool output treated as data; refusals logged without payloads.
- **Rollback:** revert the group; chat stays on whichever runtime the Step A2 switch selects.

### Phase 3: parallel runs and joins

Independent stages run in parallel up to a configured limit; a join stage merges their outputs; only the join writes memory, after owner approval.
- **Risks:** write collisions (two runs, one file); partial failure leaving a half-merged memory; resource exhaustion from many CLI processes.
- **Mitigation:** each run writes only `runs/<its id>/`; the join reads and never writes into them; concurrency cap; all-or-nothing memory write.
- **Rollback:** revert the group; stages run sequentially (the Phase 2 loop is unchanged).

### Phase 4: executor wiring

A stage declares `executor: core | codex | claude-code` and the loop calls the Part A adapter; the adapter output becomes the stage output file.
- **Risks:** a write-capable executor running without approval; Codex flags unverified; adapter output (untrusted) treated as instructions.
- **Mitigation:** write-capable executors require the per-run owner approval Part A already enforces; Codex stays disabled until `codex exec --help` is read on an installed copy; outputs are data.
- **Rollback:** revert the group; stages fall back to `executor: core`.

### Phase 5: remove Hermes (no longer blocked by the Board)

Possible: migrate nothing from skills (none exist); memory is already Mula's own; remove the chat gateway path, per-account profiles, `profiles.py` / `runtime_control.py`, `apply_hermes_profile.py`, `enable_claude.py`, `enable_openrouter.py`, `cloud_brains.py` once chat no longer uses them. **Not possible while Forecasting, Customer Service, My agents and the workspace assistant answer through the gateway:** the gateway process, `install_hermes.sh`, `start_hermes.sh`, `setup_hermes.py`, the pinned upstream checkout, and `server/hermes/config.yaml`. The Board stopped needing any of these on 2026-12-03.
`scripts/migrate_hermes.py` (dry run by default) would therefore migrate only what exists: it reports the profiles and sessions it would drop and changes no files unless run with `--apply`.
- **Risks:** deleting something Forecasting/Customer Service still needs (they stay on Hermes); losing `.runtime/hermes` session history.
- **Mitigation:** a `hermes-intact` branch and tag are created **before** any removal and kept until the ICM version has run one full real workflow; `.runtime/hermes` is backed up, not deleted.
- **Rollback:** check out the `hermes-intact` tag; restore the `.runtime/hermes` backup.

## 5. Safety rules carried into every phase

- Owner approval before any stage writes memory, sends a message, changes data, or runs a write-capable executor.
- Customer input, documents and tool output are untrusted. A stage never changes its own profile or `CONTEXT.md`.
- Stage prompts are code: review them like code (same PR process).
- Secrets: a CLI or executor never receives the OpenRouter key or Mula's keys (enforced in Part A by `safety.build_environment`; `tests` cover it).

## 6. Decisions needed before Step A2 and Phase 1

1. **How does Claude Code call Mula's tools?** Option A: `--mcp-config` pointing at `/mcp` with `MULA_TOOLS_KEY`, which means that key reaches the CLI process (or a config file in the run folder). Option B: run read-only chat turns with no Mula tools (Operator can talk but not `remember`, `ask_agent`, or board tools) until a safer bridge exists. Option C: a small per-turn proxy that holds the key and exposes only the turn's ticket. A is quickest; C is safest.
2. **Conversation history:** replay the last N messages from Postgres into each CLI turn (simple, stateless), or use the CLI's own sessions (`--resume`; stores transcripts in `~/.claude`).
3. **Real-run permission:** may I run one real, read-only `claude -p` task through the adapter to confirm the exact flag set works end to end (uses subscription usage)?
4. **Codex:** install it, so its invocation can be read from `--help`, or leave it as a disabled card for now?
5. **Sales profile:** create `sales.md` as an empty placeholder, or skip until a sales agent exists?
6. **Workspace assistant:** include it in the first move, or only the Operator?

## 7. Notes found while mapping (not part of the migration)

- `docs/architecture/mula-harness.md` (2026-10-31) is stale: it still describes a Qwen/Ollama-only harness.
- `server-venv.zip` (33 MB) is tracked at the repository root and looks accidental.
- The working tree had uncommitted Tokopedia/Shopee work on `current-work`; it was stashed (`git stash list`) so `icm-implementation` started clean. It is not part of this migration.
