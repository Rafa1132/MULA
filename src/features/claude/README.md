# Claude Code chat (frontend)

The chat screen for `MULA_CHAT_RUNTIME=claude-code` (server: `server/src/features/claude_code`), used by the Chats pages.

- **`/` menu**: `ChatComposer` takes an optional `commands` list (from `GET /api/claude/commands`). Typing `/` at the start opens a listbox (arrows, Enter/Tab to pick, Esc to close); terminal-only commands are listed but can't be picked. Whatever is typed is sent to Claude Code unchanged.
- **Tool rows and Allow / Deny**: a reply is an ordered list of blocks (`services/blocks.ts`): text, tool rows (collapsed one-liners that expand to input and output), a permission card while Claude Code waits, and notices for `/compact` and `/clear`. Only the owner and editors see the buttons (`canChange`). The reducer mirrors `server/src/features/claude_code/blocks.py`; `tests/fixtures` are generated from the server's parser (`server/scripts/export_claude_fixtures.py`) so both are tested against the same expected output.
- **Stop** interrupts (Esc), keeping the chat and its session; if the reply doesn't end within 5 seconds the connection is cut.
- **Status bar** above the composer: working folder, model, and how edits and commands are treated (ask / allow edits / auto / plan only). Auto is Claude Code's own mode: its safety check allows routine actions and holds back risky ones; members are offered Plan only, the owner and editors every mode (`modesFor(role)`). The last choice is remembered in this browser (`readMode` / `writeMode`, key `mula.claude-permission-mode`). There is no "allow everything" choice.
- **Working folder** (`FolderPanel`, on the Chats page): private by default; the owner can choose a real folder.
