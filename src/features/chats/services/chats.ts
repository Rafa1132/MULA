// Calls to /api/chats. Every call carries the page's project (projectFetch); the server checks the
// account may open it and only ever returns that project's chats.
import type { ChatDetail, ChatList, WatchEvent } from "../types.ts";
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

/** Splits NDJSON text into whole lines, keeping a trailing partial line for the next chunk. Pure. */
export function splitLines(pending: string, chunk: string): { lines: string[]; rest: string } {
  const parts = (pending + chunk).split("\n");
  const rest = parts.pop() ?? "";
  return { lines: parts.filter((line) => line.trim() !== ""), rest };
}

/** Follows teammates' turns in a chat until `signal` aborts or the server ends the stream (then the
 * caller reconnects and reloads). Unreadable lines are skipped: one bad line shouldn't end it. */
export async function watchChat(chatId: string, onEvent: (event: WatchEvent) => void, signal: AbortSignal): Promise<void> {
  if (!CHAT_ID.test(chatId)) throw new Error("That chat wasn't found.");
  const response = await request(`/api/chats/${chatId}/watch`, signal);
  if (!response.body) throw new Error("Live updates are unavailable in this browser.");
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let pending = "";
  try {
    while (true) {
      const result = await reader.read();
      if (result.done) return;
      const split = splitLines(pending, decoder.decode(result.value, { stream: true }));
      pending = split.rest;
      for (const line of split.lines) {
        let event: unknown;
        try {
          event = JSON.parse(line);
        } catch {
          continue;
        }
        if (event && typeof event === "object" && typeof (event as WatchEvent).type === "string") onEvent(event as WatchEvent);
      }
    }
  } finally {
    reader.releaseLock();
  }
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
