// A project's teammates (server: features/workspaces/members.py). The workspace page lists every
// project, so each call names its project in the header itself rather than reading it from the URL.
import { PROJECT_HEADER, isProjectId } from "../../../common/services/project.ts";

export type TeamRole = "editor" | "member";
export type Role = "owner" | TeamRole;
// `openrouter_allowed`: may use the owner's OpenRouter credit as their coding agent (always true for the owner).
export type Teammate = { account_id: string; username: string; role: Role; you: boolean; openrouter_allowed: boolean };

export const ROLE_LABELS: Record<Role, string> = { owner: "Owner", editor: "Editor", member: "Member" };
export const ROLE_HINTS: Record<TeamRole, string> = {
  editor: "Can let Claude change the project's files",
  member: "Can read and chat in Plan only mode",
};
// Usernames as sign-up allows them (features/auth): 3–40 of a–z, 0–9, _ . -
export const USERNAME = /^[a-z0-9_.-]{3,40}$/;

/** A typed username the way the server stores it, or "" when it can't be one. */
export function cleanUsername(typed: string) {
  const username = typed.trim().toLowerCase();
  if (!USERNAME.test(username)) return "";
  return username;
}

async function call(projectId: string, path: string, init: RequestInit, fallback: string) {
  if (!isProjectId(projectId)) throw new Error("That project wasn't found.");
  const headers = new Headers(init.headers);
  headers.set(PROJECT_HEADER, projectId);
  if (init.body) headers.set("Content-Type", "application/json");
  const response = await fetch(path, { ...init, headers, cache: "no-store" });
  if (response.ok) return response;
  let detail = fallback;
  try {
    const failure = await response.json();
    if (typeof failure.detail === "string") detail = failure.detail;
  } catch {
    // Not JSON (a proxy error page); the fallback says what failed.
  }
  throw new Error(detail);
}

export async function listTeammates(projectId: string): Promise<Teammate[]> {
  const response = await call(projectId, "/api/project/members", {}, "Couldn't load the teammates.");
  const result = await response.json();
  if (!result || !Array.isArray(result.members)) throw new Error("The server sent teammates Mula can't read.");
  return result.members;
}

export async function addTeammate(projectId: string, username: string, role: TeamRole): Promise<Teammate> {
  const response = await call(projectId, "/api/project/members", { method: "POST", body: JSON.stringify({ username, role }) }, "Couldn't add that teammate.");
  return response.json();
}

export async function changeRole(projectId: string, accountId: string, role: TeamRole): Promise<Teammate> {
  const response = await call(projectId, `/api/project/members/${encodeURIComponent(accountId)}`, { method: "PATCH", body: JSON.stringify({ role }) },
    "Couldn't change that role.");
  return response.json();
}

/** Lets a teammate use (or stops them using) the owner's OpenRouter credit for their coding agent. */
export async function allowOpenRouter(projectId: string, accountId: string, allowed: boolean): Promise<Teammate> {
  const response = await call(projectId, `/api/project/members/${encodeURIComponent(accountId)}`,
    { method: "PATCH", body: JSON.stringify({ openrouter_allowed: allowed }) }, "Couldn't change that teammate's OpenRouter access.");
  return response.json();
}

export async function removeTeammate(projectId: string, accountId: string): Promise<void> {
  await call(projectId, `/api/project/members/${encodeURIComponent(accountId)}`, { method: "DELETE" }, "Couldn't remove that teammate.");
}
