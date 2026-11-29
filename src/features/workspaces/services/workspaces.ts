// Calls to /api/workspaces, /api/inventory/workspaces and /api/icm, plus the pure helpers the pages
// use. Every call carries the page's project (projectFetch); the server checks membership, and only
// the project's owner can create, add, save or upload workspaces.
import type { ChatKind, InventoryWorkspace, Issue, IssueCounts, StageStatus, WorkspaceDetail, WorkspaceList, WorkspaceRun, WorkspaceStatus } from "../types.ts";
import { projectFetch, projectPath } from "../../../common/services/project.ts";
import { readError } from "../../../common/services/readError.ts";
import { CHAT_ID } from "../../chats/services/chats.ts";

// Workspace names as the server accepts them. Checked here so a bad name never builds a URL.
export const WORKSPACE_NAME = /^[a-z0-9][a-z0-9-]{0,63}$/;
// The server's upload limit (features/icm/archive.py MAX_ZIP_BYTES).
export const MAX_ZIP_BYTES = 5_000_000;
// The server's limit on a new workspace's "what it's for" line (features/icm/workspaces.py).
export const MAX_DESCRIPTION = 300;

const FALLBACK = "Mula couldn't load your workspaces. Please try again.";

/** A failed call's message, plus the validator's findings when the server sent them. */
export class WorkspaceError extends Error {
  issues: Issue[];
  clashes: string[];
  constructor(message: string, issues: Issue[] = [], clashes: string[] = []) {
    super(message);
    this.issues = issues;
    this.clashes = clashes;
  }
}

/** Reads a failed response: a plain `detail`, or `{message, issues}` / `{message, clashes}`. */
export async function workspaceError(response: Response, fallback: string): Promise<WorkspaceError> {
  if (response.status === 401) return new WorkspaceError("Your session expired. Sign in again.");
  let body: unknown = null;
  try {
    body = await response.clone().json();
  } catch {
    return new WorkspaceError(fallback);
  }
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (detail && typeof detail === "object" && !Array.isArray(detail)) {
    const shaped = detail as { message?: unknown; issues?: unknown; clashes?: unknown };
    let message = fallback;
    if (typeof shaped.message === "string") message = shaped.message;
    return new WorkspaceError(message, readIssues(shaped.issues), readStrings(shaped.clashes));
  }
  return new WorkspaceError(await readError(response, fallback));
}

function readIssues(value: unknown): Issue[] {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is Issue => Boolean(item) && typeof item.message === "string" && typeof item.check === "string"
    && (item.level === "error" || item.level === "warning") && typeof item.path === "string");
}

function readStrings(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is string => typeof item === "string");
}

async function call(path: string, init: RequestInit = {}, fallback = FALLBACK): Promise<Response> {
  const response = await projectFetch(path, { cache: "no-store", ...init });
  if (!response.ok) throw await workspaceError(response, fallback);
  return response;
}

function checkedName(name: string): string {
  if (!WORKSPACE_NAME.test(name)) throw new WorkspaceError("That workspace wasn't found.");
  return name;
}

/** Which chat mode the server runs: "claude-code" shows workspaces; "hermes" keeps the old pages. */
export async function chatRuntime(signal?: AbortSignal): Promise<string> {
  const result = await (await call("/api/chats", { signal })).json();
  if (!result || typeof result.runtime !== "string") throw new WorkspaceError("The server sent a reply Mula can't read.");
  return result.runtime;
}

export async function listWorkspaces(signal?: AbortSignal): Promise<WorkspaceList> {
  const result = await (await call("/api/workspaces", { signal })).json();
  if (!result || !Array.isArray(result.workspaces)) throw new WorkspaceError("The server sent workspaces Mula can't read.");
  return result;
}

export async function getWorkspace(name: string, signal?: AbortSignal): Promise<WorkspaceDetail> {
  return (await call(`/api/workspaces/${checkedName(name)}`, { signal })).json();
}

export async function createWorkspace(name: string, description: string): Promise<WorkspaceDetail> {
  return (await call("/api/workspaces", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name: checkedName(name), description: description.trim() }),
  }, "The workspace couldn't be created.")).json();
}

export async function getWorkspaceRun(chatId: string, signal?: AbortSignal): Promise<WorkspaceRun> {
  if (!CHAT_ID.test(chatId)) throw new WorkspaceError("That chat wasn't found.");
  return (await call(`/api/workspaces/chats/${chatId}`, { signal })).json();
}

export async function saveToInventory(name: string): Promise<InventoryWorkspace> {
  return (await call(`/api/workspaces/${checkedName(name)}/save`, { method: "POST" }, "The workspace couldn't be saved.")).json();
}

export async function listInventory(signal?: AbortSignal): Promise<{ workspaces: InventoryWorkspace[]; role: string }> {
  const result = await (await call("/api/inventory/workspaces", { signal })).json();
  if (!result || !Array.isArray(result.workspaces)) throw new WorkspaceError("The server sent an inventory Mula can't read.");
  return result;
}

export async function addFromInventory(name: string): Promise<void> {
  await call(`/api/inventory/workspaces/${checkedName(name)}/add`, { method: "POST" }, "The workspace couldn't be added.");
}

export async function uploadWorkspace(file: File, addToProject: boolean): Promise<InventoryWorkspace & { added: boolean }> {
  const problem = zipProblem(file);
  if (problem) throw new WorkspaceError(problem);
  let path = "/api/inventory/workspaces";
  if (addToProject) path += "?add=true";
  return (await call(path, { method: "POST", headers: { "Content-Type": "application/zip" }, body: file }, "The workspace couldn't be uploaded.")).json();
}

export async function setUpTemplate(): Promise<void> {
  await call("/api/icm/template", { method: "POST" }, "The ICM files couldn't be set up.");
}

/** Downloads a workspace's .zip (from this project, or from the inventory) through the browser. */
export async function downloadWorkspace(name: string, from: "project" | "inventory"): Promise<void> {
  let path = `/api/workspaces/${checkedName(name)}/download`;
  if (from === "inventory") path = `/api/inventory/workspaces/${checkedName(name)}/download`;
  const blob = await (await call(path, {}, "The workspace couldn't be downloaded.")).blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `${name}.zip`;
  link.click();
  URL.revokeObjectURL(url);
}

// --- pure helpers --------------------------------------------------------------------------------

/** What the owner typed as a name, as the folder name the server needs: "Weekly sales report!" → "weekly-sales-report". */
export function slugify(typed: string): string {
  return typed.toLowerCase().normalize("NFKD").replace(/[̀-ͯ]/g, "")
    .replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 64).replace(/-+$/g, "");
}

/** Why a picked file can't be uploaded, or "" if it can. */
export function zipProblem(file: { name: string; size: number }): string {
  if (!file.name.toLowerCase().endsWith(".zip")) return "Choose a .zip file of a workspace.";
  if (file.size === 0) return "That file is empty.";
  if (file.size > MAX_ZIP_BYTES) return "That file is too big; workspaces are at most 5 MB.";
  return "";
}

/** "weekly-sales-report" → "Weekly Sales Report". */
export function displayName(name: string): string {
  return name.split("-").filter(Boolean).map((word) => word[0].toUpperCase() + word.slice(1)).join(" ");
}

/** "01-collect" → "01 Collect". */
export function stageLabel(stage: string): string {
  const match = /^(\d{2})[-_](.+)$/.exec(stage);
  if (!match) return stage;
  return `${match[1]} ${displayName(match[2].replace(/_/g, "-"))}`;
}

/** "2 of 3 stages done", or "Not started" when none are. */
export function progressLabel(stages: StageStatus[]): string {
  const done = stages.filter((stage) => stage.complete).length;
  if (stages.length === 0) return "";
  if (done === 0) return "Not started";
  if (done === stages.length) return "All stages done";
  return `${done} of ${stages.length} stages done`;
}

/** "1 problem", "2 problems", "1 warning", or "" when it's clean. Errors are named first. */
export function issueLabel(counts: IssueCounts): string {
  if (counts.errors === 1) return "1 problem";
  if (counts.errors > 1) return `${counts.errors} problems`;
  if (counts.warnings === 1) return "1 warning";
  if (counts.warnings > 1) return `${counts.warnings} warnings`;
  return "";
}

export function countIssues(issues: Issue[]): IssueCounts {
  const errors = issues.filter((issue) => issue.level === "error").length;
  return { errors, warnings: issues.length - errors };
}

export function statusLabel(status: WorkspaceStatus): string {
  if (status === "draft") return "Draft";
  return "Ready";
}

/** The tag under a workspace card's name. */
export function originLabel(inventoryVersion: number | null): string {
  if (inventoryVersion === null) return "This project";
  return `V${inventoryVersion} · In your inventory`;
}

/**
 * The starters a workspace's empty chat offers. Picking one only fills the message box. A build chat
 * on a Draft starts the harness; on a Ready workspace it is an edit; a run chat starts at stage 01.
 */
export function workspaceSuggestions(kind: ChatKind, status: WorkspaceStatus): { title: string; text: string }[] {
  if (kind === "build" && status === "draft") {
    return [
      { title: "Describe the job", text: "Here is the job I want this workspace to do, start to finish. Start with discovery and ask me what you need to know:\n\n" },
      { title: "Turn my steps into stages", text: "Here is how I do this job today, step by step. Help me turn it into stages:\n\n" },
      { title: "How does this work?", text: "Explain how you will build this workspace: the five stages, and what I approve along the way." },
    ];
  }
  if (kind === "build") {
    return [
      { title: "Change a stage", text: "I want to change how one of this workspace's stages works:\n\n" },
      { title: "Add a stage", text: "I want to add a stage to this workspace. Here is what it should do:\n\n" },
      { title: "Review it", text: "Read this workspace and tell me what could be clearer or simpler. Change nothing yet." },
    ];
  }
  return [
    { title: "Start the first stage", text: "Start this run at stage 01. Tell me what you need from me first." },
    { title: "Run setup", text: "Walk me through this workspace's setup questionnaire before we start." },
    { title: "What do you do?", text: "Explain your stages, what each one needs from me and what it produces." },
  ];
}

export function workspacesHref(projectId: string): string {
  return projectPath(projectId, "/workspaces");
}

export function workspaceHref(projectId: string, name: string): string {
  return projectPath(projectId, `/workspaces/${name}`);
}

/** A workspace chat's page. A new build chat ("new" with `build`) adds ?build=1. */
export function workspaceChatHref(projectId: string, name: string, chatId: string, build = false): string {
  const path = projectPath(projectId, `/workspaces/${name}/chats/${chatId}`);
  if (build && chatId === "new") return `${path}?build=1`;
  return path;
}
