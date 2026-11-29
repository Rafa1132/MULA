// Calls to /api/claude. Every call carries the page's project (projectFetch); the server checks the
// account may open it, and only the project's owner can approve an edit or change the folder.
import type { SlashCommand } from "../../chat/services/slash.ts";
import type { FolderView, ModelOption, PermissionMode } from "../types.ts";
import { projectFetch } from "../../../common/services/project.ts";
import { readError } from "../../../common/services/readError.ts";
import { CHAT_ID } from "../../chats/services/chats.ts";

// Permission request ids as Claude Code makes them. Checked here so a bad id never builds a URL.
export const REQUEST_ID = /^[A-Za-z0-9_-]{1,80}$/;
export const MAX_FOLDER = 1024;

const FALLBACK = "Claude Code couldn't do that. Please try again.";

export const MODES: { value: PermissionMode; label: string }[] = [
  { value: "manual", label: "Ask me before edits and commands" },
  { value: "acceptEdits", label: "Allow file edits, ask before commands" },
  { value: "auto", label: "Auto: allow routine actions, hold back risky ones" },
  { value: "plan", label: "Plan only, change nothing" },
];

/** Whether this role may let Claude Code change the project: answer Allow / Deny and pick modes
 * other than Plan only. The owner and editors can (server: features/workspaces/members.py). */
export function canChange(role: string) {
  return role === "owner" || role === "editor";
}

/** The modes this viewer may pick. A member talks to Claude in Plan only mode; the owner and
 * editors get every mode, Auto included (the server enforces the same). */
export function modesFor(role: string) {
  if (canChange(role)) return MODES;
  return MODES.filter((option) => option.value === "plan");
}

/** This browser's localStorage, or null where it is blocked (some private windows throw on access). */
export function browserStorage(): Storage | null {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

// The last mode picked in this browser, so a chosen Auto stays on in the next chat and visit.
const MODE_KEY = "mula.claude-permission-mode";

/** The remembered mode, if it is still one this viewer may pick; otherwise the first one they may
 * (manual, or plan for a member). Browser storage can be missing or blocked, so every read is guarded. */
export function readMode(storage: Pick<Storage, "getItem"> | null, role: string): PermissionMode {
  const allowed = modesFor(role);
  const fallback = allowed[0].value;
  let saved: string | null = null;
  try {
    if (storage !== null) saved = storage.getItem(MODE_KEY);
  } catch {
    return fallback;
  }
  const match = allowed.find((option) => option.value === saved);
  if (match) return match.value;
  return fallback;
}

/** Returns false when the choice could not be saved, so it lasts this page only. */
export function writeMode(storage: Pick<Storage, "setItem"> | null, mode: PermissionMode) {
  try {
    if (storage === null) return false;
    storage.setItem(MODE_KEY, mode);
    return true;
  } catch {
    return false;
  }
}

export type CommandsResponse = {
  commands: SlashCommand[];
  models: ModelOption[];
  permission_mode: string;
  source: "claude" | "built-in";
  folder: FolderView;
  // The viewer's role in the project; only "owner" can approve edits and change the folder.
  role: string;
};

async function request(path: string, init: RequestInit = {}) {
  const response = await projectFetch(path, { cache: "no-store", ...init });
  if (!response.ok) throw new Error(await readError(response, FALLBACK));
  return response;
}

export async function loadCommands(signal?: AbortSignal): Promise<CommandsResponse> {
  const result = await (await request("/api/claude/commands", { signal })).json();
  if (!result || !Array.isArray(result.commands)) throw new Error("The server sent commands Mula can't read.");
  return result;
}

export async function answerPermission(chatId: string, requestId: string, allow: boolean): Promise<void> {
  if (!CHAT_ID.test(chatId)) throw new Error("That chat wasn't found.");
  if (!REQUEST_ID.test(requestId)) throw new Error("That request isn't waiting any more.");
  await request(`/api/claude/chats/${chatId}/permissions/${requestId}`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ allow }),
  });
}

export async function interruptChat(chatId: string): Promise<void> {
  if (!CHAT_ID.test(chatId)) throw new Error("That chat wasn't found.");
  await request(`/api/claude/chats/${chatId}/interrupt`, { method: "POST" });
}

export async function getFolder(signal?: AbortSignal): Promise<FolderView & { role: string }> {
  return (await request("/api/claude/folder", { signal })).json();
}

/** `null` goes back to the project's private folder. */
export async function setFolder(path: string | null): Promise<FolderView & { role: string }> {
  return (await request("/api/claude/folder", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ path }) })).json();
}

/** Same rules as the server's, so a mistake shows before anything is sent. "" means fine. */
export function folderError(path: string): string {
  const text = path.trim();
  if (!text) return "Give the folder's full path.";
  if (text.length > MAX_FOLDER) return "That path is too long.";
  if (!text.startsWith("/") && !text.startsWith("~")) return "Start with / or ~, for example /Users/you/my-repo.";
  return "";
}

export function isOwner(role: string) {
  return role === "owner";
}
