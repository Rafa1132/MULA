# Claude Code chat

The project chat as Claude Code with an interface (`MULA_CHAT_RUNTIME=claude-code`). Each chat is a real Claude Code session: slash commands, skills, tools, `/compact` and resumable history behave as in a terminal, and Mula is the GUI. No Operator persona, Mula tools, memory or agent requests are involved; Hermes is untouched.

## How a turn works

- **One process per turn**, resuming the chat's session: `--session-id <uuid>` on the first turn, `--resume <uuid>` after. Nothing idles between turns and a restart loses nothing. The session id is stored on `chats.claude_session_id` only once Claude confirms it started (`init`); `/clear` starts a new conversation and the new id replaces it.
- Mula runs `claude -p --input-format stream-json --output-format stream-json --verbose --include-partial-messages --permission-prompt-tool stdio --setting-sources user,project` (arguments in `cli_adapters/backends.json`, backend `claude-session`). The message goes to **standard input**, so text like `/cost` or `--help` is data, never an argument. A message starting with `/` is a slash command and is sent unchanged.
- **Your own setup loads** (`user,project` settings): your custom commands, skills, CLAUDE.md, hooks and MCP servers, as in your terminal. Your hooks and MCP servers run under `-p` without a trust prompt, so only use folders you trust.
- **Edits and commands ask first.** With `--permission-prompt-tool stdio` the CLI sends a `can_use_tool` request; the chat shows an Allow / Deny card; only the project **owner** or an **editor** can answer (`POST /api/claude/chats/{chat}/permissions/{request}`). In a project with **Mula Connect** on, the turn runs on the sender's own computer instead (`features/connect`), and only the **sender** can answer its prompts. An unanswered prompt is **denied after 10 minutes**, and a closed page denies it and stops the process. (Read-only commands such as `ls` and file reads are allowed by Claude Code without asking.)
- **Permission modes** per turn: `manual` (ask), `acceptEdits`, `auto`, `plan`. In `auto`, Claude Code's own safety check allows routine actions and holds back risky ones (refused, or sent as a prompt); Mula never approves by itself. Only the owner and editors can choose a mode other than `plan`: a **member** talks to Claude in Plan only mode (403 otherwise, before anything is saved; roles in `features/workspaces/members.py`). There is deliberately **no** way to request `bypassPermissions` or `dontAsk`.
- **Stop** is an interrupt (`POST .../interrupt`), like Esc: the reply ends and the session stays.
- **Environment:** a fresh one from the backend's allowlist. No OpenRouter, Anthropic API key or Mula keys, so the CLI uses your own login. Each turn runs in its own process group, killed whole on cancel, timeout (30 min), output overrun (50 MB / 8 MB line) or a closed page. The kill switch (`/api/cli/killswitch`) stops live turns too.

## Where it works

`projects.working_dir`: NULL means the project's **private folder** (`workspaces/<project>/files/`); an owner can choose a real folder (`PUT /api/claude/folder`, validated: absolute, exists, not `/`, home, the Mula repository or `.runtime`). If a chosen folder disappears, turns fail with a 409; they never fall back silently.

## The `/` menu

`GET /api/claude/commands` starts a throwaway process in the project's folder, sends the CLI's `initialize` request (no model call) and returns its commands, models and permission mode, cached for 5 minutes. Without Claude it returns a short built-in list marked `source: "built-in"`. Terminal-only commands (`/help`, `/login`, `/theme`, …) are returned with `available: false`. Seen against claude 2.1.311: `/cost` (alias of `/usage`), `/context`, `/compact`, `/clear` work; `/help` answers "isn't available in this environment"; an unknown `/x` is sent to the model as text.

## Files

`protocol.py` (pure: what Mula sends, and parsing the CLI's lines into normalized events), `blocks.py` (a reply's saved blocks), `runner.py` (the process, permissions, interrupt, kill), `commands.py`, `service.py` (folder, session, readiness), `routes.py`.

## The protocol is pinned by real captures

`tests/fixtures/*.jsonl` are lines recorded from the real CLI (2.1.311, scrubbed of paths and the account). `protocol.py` is the only module that knows the control messages, which are not a public API: if a newer CLI changes them, re-capture and update this file. `tests/support/fake_claude.py` is a stand-in that speaks the protocol for the runner and route tests. `scripts/export_claude_fixtures.py` regenerates the browser tests' fixtures.

## Not verified against the real CLI

The **Allow** reply (`{"behavior":"allow","updatedInput":…}`) follows the SDK's source; only Deny was exercised for real. Bash sandboxing (`--settings`) under `-p` was not tested, so it is not enabled.

Tests: `python -m unittest src.features.claude_code.tests.test_protocol src.features.claude_code.tests.test_runner src.features.claude_code.tests.test_routes`.
