# Chats

Many conversations per project, listed on the Chats page (`src/features/chats`). Used by the `claude-code` chat mode (`MULA_CHAT_RUNTIME`, see `features/operator/README.md`); in `hermes` mode a project has one conversation and this feature stays empty.

- `GET /api/chats` → `{runtime, chats:[{id, title, created_at, updated_at, message_count}]}`, newest activity first. `runtime` tells the page which chat mode the server runs.
- `GET /api/chats/{chat_id}` → the chat and its messages. A chat of another project, or a malformed id, is a 404.
- **A chat is created by its first message**, not by a button: the page's "Start New Chat" is a draft. `POST /api/agents/operator/chat` takes an optional `chat_id`; without one it creates a chat and reports its id in the stream's `session` event (and in `chat_id` of a non-streamed reply). Titles come from that first message (one line, 60 characters), never from model output.
- Storage: table `chats` and nullable `messages.chat_id` (migration `0007_chats`). The migration turns each project's existing Operator history into one chat. Messages from the `hermes` mode and from agents' own chats have no chat.
- History for a turn is read per chat (`accounts.history_for_chat`), so chats never see each other.

Tests: `server/src/features/chats/tests/test_chats.py`, and the backfill in `server/tests/database/test_schema.py`.
