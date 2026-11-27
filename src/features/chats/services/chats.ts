// Calls to /api/chats. Every call carries the page's project (projectFetch); the server checks the
// account may open it and only ever returns that project's chats.
import type { ChatDetail, ChatList } from "../types.ts";
import { projectFetch, projectPath } from "../../../common/services/project.ts";
import { readError } from "../../../common/services/readError.ts";

// The server's chat ids: 32 hex characters. Checked here so a bad id never builds a URL.
export const CHAT_ID = /^[0-9a-f]{32}$/;
// The address of a chat that doesn't exist yet: a draft, created by its first message.
export const NEW_CHAT = "new";

const FALLBACK = "Mula couldn't load your chats. Please try again.";

async function request(path: string, signal?: AbortSignal) {
  const response = await projectFetch(path, { cache: "no-store", signal });
  if (!response.ok) throw new Error(await readError(response, FALLBACK));
  return response;
}

export async function listChats(signal?: AbortSignal): Promise<ChatList> {
  const result = await (await request("/api/chats", signal)).json();
  if (!result || !Array.isArray(result.chats) || typeof result.runtime !== "string") throw new Error("The server sent chats Mula can't read.");
  return result;
}

export async function getChat(chatId: string, signal?: AbortSignal): Promise<ChatDetail> {
  if (!CHAT_ID.test(chatId)) throw new Error("That chat wasn't found.");
  return (await request(`/api/chats/${chatId}`, signal)).json();
}

/** Where a chat opens: its own page, or the draft page for NEW_CHAT. */
export function chatHref(projectId: string, chatId: string) {
  return projectPath(projectId, `/chats/${chatId}`);
}

/** A chat's last activity as a short local date and time. "" when the server sent something unreadable. */
export function formatChatDate(value: string, locale = "en-US"): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleString(locale, { dateStyle: "medium", timeStyle: "short" });
}

/** "1 message" / "4 messages". */
export function messageCount(count: number): string {
  if (count === 1) return "1 message";
  return `${count} messages`;
}
