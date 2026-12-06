// The agent builder's calls to the server (features/icm/routes.py): /check for the Review step's
// findings, and the save itself. Both are for the signed-in account and need no project.
import type { AgentSpec, Identity, SavedSpec } from "./draft.ts";
import { PROJECT_HEADER } from "../../../common/services/project.ts";

export type Finding = { level: "error" | "warning"; path: string; check: string; message: string };
export type SavedAgent = { name: string; version: number; description: string };

export const OLD_SERVER = "This Mula server can't build agents yet. It needs updating to the latest version.";

/** The server's reason for a failed call: a message, and the validator's findings when it sent them. */
export class BuilderError extends Error {
  findings: Finding[];
  constructor(message: string, findings: Finding[] = []) {
    super(message);
    this.findings = findings;
  }
}

async function send(method: "POST" | "PUT" | "DELETE", path: string, body: unknown, headers: Record<string, string> = {}) {
  const response = await fetch(path, {
    method, cache: "no-store", headers: { "Content-Type": "application/json", ...headers }, body: JSON.stringify(body),
  });
  if (response.status === 401) throw new BuilderError("Your session has ended. Log in again; your draft is kept in this browser.");
  // A removal answers 204 with no body, so there is nothing to parse.
  if (response.status === 204) return null;
  if (response.ok) return response.json();
  let message = "That didn't work. Please try again.";
  let findings: Finding[] = [];
  try {
    const failure = await response.json();
    if (typeof failure.detail === "string") message = failure.detail;
    if (failure.detail && typeof failure.detail.message === "string") message = failure.detail.message;
    if (failure.detail && Array.isArray(failure.detail.issues)) findings = failure.detail.issues;
    // FastAPI's own 404 for a route it doesn't have: the Mula server is older than this page.
    if (response.status === 404 && failure.detail === "Not Found") message = OLD_SERVER;
    // Pydantic's list of field errors: something the page should have caught; say which field.
    if (response.status === 422 && Array.isArray(failure.detail)) message = fieldMessage(failure.detail);
  } catch {
    // Not JSON (a proxy error page); the fallback says what failed.
  }
  throw new BuilderError(message, findings);
}

function fieldMessage(errors: { loc?: unknown[]; msg?: string }[]) {
  const first = errors[0];
  if (!first) return "Some of what you wrote can't be saved.";
  const where = (first.loc ?? []).filter((part) => part !== "body").join(" › ");
  return `Some of what you wrote can't be saved (${where}: ${first.msg ?? "invalid"}).`;
}

export type Check = { issues: Finding[]; files: Record<string, string> };

/** The validator's findings and the files Mula would write for the agent as written. Saves nothing. */
export async function checkAgent(spec: AgentSpec): Promise<Check> {
  return send("POST", "/api/inventory/agents/check", spec);
}

/** Saves the agent into the account's agents. Refused (409) if one with that name is already there. */
export async function createAgent(spec: AgentSpec): Promise<SavedAgent> {
  return send("POST", "/api/inventory/agents", spec);
}

// --- a saved agent's dashboard -------------------------------------------------------------------------

// `preview`: not saved yet, shown from the server's preview (or, without text, only planned).
export type AgentFile = { path: string; bytes: number; text: string | null; preview?: boolean };
export type AgentDetail = SavedAgent & {
  updated_at: string;
  files: AgentFile[];
  // The agent's stages as builder fields, or null when it has files the stage editor doesn't cover.
  spec: SavedSpec | null;
  // Every stage folder in order, with its fields when it can be configured as a card (else null).
  stages: { folder: string; stage: SavedSpec["stages"][number] | null }[];
  // The shared files a stage can read as Layer 3 inputs.
  shared: string[];
  // The agent's other files a stage can read by path (`resources/platforms.md`). Older servers omit it.
  other_files?: string[];
  issues: Finding[];
  // "draft" while the validator finds errors (parts left for later, say): it can't be added to a project.
  // Older servers omit it.
  status?: "draft" | "ready";
};

export class NotFound extends Error {}

export async function fetchAgent(name: string): Promise<AgentDetail> {
  const response = await fetch(`/api/inventory/agents/${encodeURIComponent(name)}`, { cache: "no-store" });
  if (response.status === 404) throw new NotFound("That agent isn't in your agents.");
  if (response.status === 401) throw new BuilderError("Your session has ended. Log in again.");
  if (!response.ok) throw new BuilderError("The agent couldn't be loaded. Please try again.");
  return response.json();
}

/** Saves stage changes as the agent's next version. */
export async function updateAgent(name: string, spec: AgentSpec): Promise<SavedAgent> {
  return send("PUT", `/api/inventory/agents/${encodeURIComponent(name)}`, spec);
}

/** Replaces one of the agent's text files; saved as the next version if the validator finds no errors. */
export async function editAgentFile(name: string, path: string, text: string): Promise<SavedAgent> {
  return send("PUT", `/api/inventory/agents/${encodeURIComponent(name)}/file`, { path, text });
}

/** One stage in its new place: its saved folder (empty for a new one), and its fields (null keeps its files). */
export type StagePlanItem = { folder: string; stage: AgentSpec["stages"][number] | null };

/**
 * Saves any agent's stages in a new order, with stages added, removed or changed, as its next version.
 * The server renumbers the folders and rewrites every mention of them in the agent's files. `shared`, when
 * given, replaces the agent's shared files as a set; left out, they stay as they are.
 */
export async function saveStages(name: string, stages: StagePlanItem[], shared?: AgentSpec["shared"]): Promise<SavedAgent> {
  let body: { stages: StagePlanItem[]; shared?: AgentSpec["shared"] } = { stages };
  if (shared) body = { stages, shared };
  return send("PUT", `/api/inventory/agents/${encodeURIComponent(name)}/stages`, body);
}

/** Renames any agent (folder name and display name) and changes its description; other files stay. */
export async function updateIdentity(name: string, identity: Identity): Promise<SavedAgent> {
  return send("PUT", `/api/inventory/agents/${encodeURIComponent(name)}/identity`, identity);
}

/** Removes the saved agent from the account's inventory. Projects that already added it keep their copy. */
export async function removeAgent(name: string): Promise<void> {
  await send("DELETE", `/api/inventory/agents/${encodeURIComponent(name)}`, {});
}

/** The saved agent as a .zip. A plain link to it downloads the file: the browser sends the login cookie. */
export function downloadHref(name: string): string {
  return `/api/inventory/agents/${encodeURIComponent(name)}/download`;
}

/**
 * Copies the saved agent into one of the account's projects. That route belongs to the project, so the call
 * names it in the project header (common/services/project.ts); the server checks the account may add to it.
 */
export async function addToProject(name: string, projectId: string): Promise<void> {
  await send("POST", `/api/inventory/workspaces/${encodeURIComponent(name)}/add`, {}, { [PROJECT_HEADER]: projectId });
}
