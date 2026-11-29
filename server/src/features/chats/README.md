# Chats

Many conversations per project, listed on the Chats page (`src/features/chats`). Used by the `claude-code` chat mode (`MULA_CHAT_RUNTIME`, see `features/operator/README.md`); in `hermes` mode a project has one conversation and this feature stays empty.

- `GET /api/chats` → `{runtime, chats:[{id, title, created_at, updated_at, message_count}]}`, newest activity first. `runtime` tells the page which chat mode the server runs.
- `GET /api/chats/{chat_id}` → the chat, its messages (each user message has `author`, the sender's username; replies and older messages have `null`) and `answering` (who is talking to Claude in it right now, or `null`). A chat of another project, or a malformed id, is a 404.
- **Shared chats are live** (`live.py`). Everyone on a project sees its chats, and `GET /api/chats/{chat_id}/watch` streams a teammate's turn to every other open page as NDJSON: `turn_started {author, text}`, then the turn's own events (`token`, `tool_use`, `permission_request`, …), then `turn_ended` once the reply is saved (the page reloads the chat). Also `answering {author}` on connect mid-turn, and `ping` at once on connect and every 15 s while idle. It lives in the backend process's memory (one process); a page that drops reconnects and reloads, so nothing is lost. At most 50 pages per chat (429), and a stalled page is dropped rather than buffered. A turn whose page left before its stream began still ends on watching pages at the next ping, since the runner is the source of truth for who is answering.
- **A chat is created by its first message**, not by a button: the page's "Start New Chat" is a draft. `POST /api/agents/operator/chat` takes an optional `chat_id`; without one it creates a chat and reports its id in the stream's `session` event (and in `chat_id` of a non-streamed reply). Titles come from that first message (one line, 60 characters), never from model output.
- Storage: table `chats` and nullable `messages.chat_id` (migration `0007_chats`). The migration turns each project's existing Operator history into one chat. Messages from the `hermes` mode and from agents' own chats have no chat.
- History for a turn is read per chat (`accounts.history_for_chat`), so chats never see each other.

Tests: `server/src/features/chats/tests/test_chats.py`, and the backfill in `server/tests/database/test_schema.py`.
