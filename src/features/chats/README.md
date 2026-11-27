# Chats (frontend)

The project's Chats page and the page for one chat, for the `claude-code` chat mode (server: `server/src/features/chats`).

- `/projects/<id>/chats`: **Start New Chat** card plus one card per chat (title = its first message, last activity, message count). `ChatsPage` redirects to the single-conversation page when the server runs the `hermes` chat mode.
- `/projects/<id>/chats/<chatId>`: one chat, in `ProjectChat` (`features/project`) with a `chatId`. `new` is a draft: the first message creates the chat, and the address is replaced with its id. The old `/projects/<id>` page redirects here in the `claude-code` mode.
- Pure helpers (`services/chats.ts`: `CHAT_ID`, `chatHref`, `formatChatDate`, `messageCount`) are tested in `tests/chats.test.mjs`.
- Styling uses the app's theme tokens (`chats.css`); cards are links and a status is words, never colour alone.
