// What /api/chats sends (server/src/features/chats). A chat is one conversation in a project, made
// by its first message; its title is that message, shortened.

export type ChatSummary = {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  message_count: number;
};

// "claude-code": the Chats page is the project's chat. "hermes": one conversation per project.
export type ChatRuntime = "claude-code" | "hermes";

export type ChatList = { runtime: ChatRuntime; chats: ChatSummary[] };

// `blocks` is a Claude Code reply's saved activity (features/claude); other messages have none.
export type ChatMessageRecord = { id: number | string; role: "user" | "assistant"; text: string; note?: string | null; blocks?: unknown };

export type ChatDetail = { id: string; title: string; messages: ChatMessageRecord[] };
