// Mula Connect (server: features/connect): device keys for the helper on your computers, and a
// project's switch for running Claude on each sender's own computer.
import { PROJECT_HEADER, isProjectId } from "../../../common/services/project.ts";

export type DeviceKey = { id: string; label: string; created: string; last_used: string | null; revoked_at: string | null };
export type KeyList = { keys: DeviceKey[]; max_keys: number; online: boolean; server: string };

// The server's own address goes into a pasted shell command, so only a plain http(s)://host[:port] is accepted.
const SERVER_PATTERN = /^https?:\/\/[A-Za-z0-9.-]+(:[0-9]{1,5})?$/;
export type ProjectConnect = { enabled: boolean; online: boolean; role: string };

export const LABEL_LIMIT = 60;

/** The key's line in Settings: when it was last used, or that it is revoked. */
export function keyStatus(key: DeviceKey, now: Date = new Date()) {
  if (key.revoked_at) return "Revoked";
  if (!key.last_used) return "Not used yet";
  const minutes = Math.round((now.getTime() - new Date(key.last_used).getTime()) / 60_000);
  if (minutes < 2) return "Active now";
  if (minutes < 60) return `Last used ${minutes} minutes ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 48) return `Last used ${hours} hours ago`;
  return `Last used ${new Date(key.last_used).toLocaleDateString()}`;
}

/** What to run on the computer, with the key in the environment, never on the command line. The
 * key goes in its own line, so it isn't saved in the shell's history with the rest. */
export function setupCommands(serverUrl: string) {
  if (!SERVER_PATTERN.test(serverUrl)) throw new Error("The server sent an address Mula can't use.");
  return [
    "read -s MULA_CONNECT_KEY && export MULA_CONNECT_KEY",
    `export MULA_URL=${serverUrl}`,
    "server/.venv/bin/python server/scripts/mula_connect.py",
  ].join("\n");
}

async function call(path: string, init: RequestInit, fallback: string, projectId?: string) {
  const headers = new Headers(init.headers);
  if (projectId !== undefined) {
    if (!isProjectId(projectId)) throw new Error("That project wasn't found.");
    headers.set(PROJECT_HEADER, projectId);
  }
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

export async function listKeys(): Promise<KeyList> {
  const result = await (await call("/api/connect/keys", {}, "Couldn't load your connected computers.")).json();
  if (!result || !Array.isArray(result.keys) || typeof result.server !== "string" || !SERVER_PATTERN.test(result.server)) {
    throw new Error("The server sent keys Mula can't read.");
  }
  return result;
}

/** One agent in Settings → Coding agents (server: connect/linking.py). `login` is a masked label. */
export type LinkedAgent = { id: "claude" | "codex"; name: string; linked: boolean; login: string | null; linked_at: string | null };
export type LinkedAgents = { agents: LinkedAgent[]; online: boolean };

function checkedLinks(result: unknown): LinkedAgents {
  const value = result as LinkedAgents;
  if (!value || !Array.isArray(value.agents) || typeof value.online !== "boolean") {
    throw new Error("The server sent coding agents Mula can't read.");
  }
  return value;
}

export async function readLinkedAgents(): Promise<LinkedAgents> {
  return checkedLinks(await (await call("/api/me/linked-agents", {}, "Couldn't load your coding agents.")).json());
}

/** Links the login your Mula Connect helper reports for this agent. */
export async function linkAgent(agent: LinkedAgent["id"]): Promise<LinkedAgents> {
  return checkedLinks(await (await call(`/api/me/linked-agents/${agent}`, { method: "POST" }, "Couldn't add it.")).json());
}

export async function unlinkAgent(agent: LinkedAgent["id"]): Promise<LinkedAgents> {
  return checkedLinks(await (await call(`/api/me/linked-agents/${agent}`, { method: "DELETE" }, "Couldn't remove it.")).json());
}

/** The line under a linked or unlinked agent in Settings. */
export function linkStatus(agent: LinkedAgent) {
  if (agent.linked && agent.login) return `Linked: ${agent.login}`;
  if (agent.linked) return "Linked";
  return "Not linked";
}

/** What one-click Connect did on this computer (server/local-helper.ts → mula_connect.py --setup). */
export type SetupResult = {
  agents: Record<string, { linked: boolean; login: string | null; problem: string | null }>;
  added: { project: string; name: string; agent: string }[];
  skipped: { project: string; name: string; agent: string; reason: string }[];
};

/** Local web app: links this computer's login for `agent` and adds Mula's tools to it. */
export async function connectAgentHere(agent: LinkedAgent["id"]): Promise<SetupResult> {
  const response = await call("/api/local-connect/agent", { method: "POST", body: JSON.stringify({ agent }) }, "Couldn't connect it.");
  return response.json();
}

/** The line under an agent after a local Connect: what was linked, and how many projects got Mula's tools. */
export function setupSummary(result: SetupResult, agent: LinkedAgent["id"]) {
  const status = result.agents[agent];
  if (!status) return "Mula Connect didn't report on this agent.";
  if (!status.linked) return status.problem || "It isn't linked.";
  let app = "Claude Code";
  if (agent === "codex") app = "Codex";
  const added = result.added.filter((server) => server.agent === agent).length;
  let projects = `${added} projects`;
  if (added === 1) projects = "1 project";
  let summary = `Mula's tools added to ${app} for ${projects}.`;
  const skipped = result.skipped.filter((server) => server.agent === agent);
  if (skipped.length > 0) summary += ` Skipped ${skipped.map((server) => server.name).join(", ")}: ${skipped[0].reason}`;
  return summary;
}

export type SetupCode = { code: string; command: string; expires_in: number };
const CODE_PATTERN = /^[A-Za-z0-9]{4}-[A-Za-z0-9]{4}$/;
const COMMAND_PATTERN = /^curl -fsSL https?:\/\/[A-Za-z0-9.-]+(:[0-9]{1,5})?\/api\/connect\/connect\.sh \| bash -s -- [A-Za-z0-9]{4}-[A-Za-z0-9]{4} (claude|codex)$/;

/** Checks the server's code and command before the page shows a line people paste into Terminal. */
export function checkedSetupCode(result: unknown): SetupCode {
  const value = result as SetupCode;
  if (!value || typeof value.code !== "string" || !CODE_PATTERN.test(value.code) || typeof value.command !== "string"
    || !COMMAND_PATTERN.test(value.command) || !value.command.includes(` ${value.code} `) || typeof value.expires_in !== "number") {
    throw new Error("The server sent a command Mula won't show. Reload and try again.");
  }
  return value;
}

/** Hosted site: a one-time code and the one line to paste on the computer that has the agent. */
export async function makeSetupCode(agent: LinkedAgent["id"]): Promise<SetupCode> {
  const response = await call("/api/me/setup-codes", { method: "POST", body: JSON.stringify({ agent }) }, "Couldn't make a setup command.");
  return checkedSetupCode(await response.json());
}

/** A new key; `secret` is shown this once. */
export async function createKey(label: string): Promise<{ key: DeviceKey; secret: string }> {
  const response = await call("/api/connect/keys", { method: "POST", body: JSON.stringify({ label }) }, "Couldn't make a key.");
  return response.json();
}

export async function revokeKey(keyId: string): Promise<void> {
  await call(`/api/connect/keys/${encodeURIComponent(keyId)}`, { method: "DELETE" }, "Couldn't revoke that key.");
}

/** This computer's own Mula Connect, started by the local web app (server/local-helper.ts). */
export type LocalConnect = { available: boolean; running: boolean; online: boolean; detail?: string };

export async function readLocalConnect(): Promise<LocalConnect> {
  return (await call("/api/local-connect", {}, "Couldn't check this computer's connection.")).json();
}

/** Connects this computer: reuses its saved key or makes one. `onlyIfSaved` never makes a new key. */
export async function connectThisComputer(onlyIfSaved = false): Promise<LocalConnect> {
  const response = await call("/api/local-connect", { method: "POST", body: JSON.stringify({ onlyIfSaved }) }, "Couldn't connect this computer.");
  return response.json();
}

/** True for the server's refusal to send while the sender's helper is offline (connect/jobs.py). */
export function needsConnect(message: string) {
  return message.startsWith("Open Mula Connect on your computer");
}

export async function readProjectConnect(projectId: string): Promise<ProjectConnect> {
  return (await call("/api/project/connect", {}, "Couldn't read where Claude runs.", projectId)).json();
}

export async function switchProjectConnect(projectId: string, enabled: boolean): Promise<ProjectConnect> {
  const response = await call("/api/project/connect", { method: "PATCH", body: JSON.stringify({ enabled }) }, "Couldn't change where Claude runs.", projectId);
  return response.json();
}

// Each person's coding agent (server: features/connect/agents.py). Saved on the account; the choices
// say which ones this person can use in this project, and why not.
export const AGENT_IDS = ["claude", "codex", "local", "openrouter"] as const;
export type AgentId = (typeof AGENT_IDS)[number];
export type AgentChoice = { id: AgentId; label: string; detail: string; available: boolean; reason: string | null };
export type CodingAgent = { agent: AgentId | null; choices: AgentChoice[] };

function checkedCodingAgent(result: unknown): CodingAgent {
  const value = result as CodingAgent | null;
  if (!value || !Array.isArray(value.choices)) throw new Error("The server sent coding agents Mula can't read.");
  if (value.agent !== null && !AGENT_IDS.includes(value.agent)) throw new Error("The server sent coding agents Mula can't read.");
  return value;
}

export async function readCodingAgent(projectId: string): Promise<CodingAgent> {
  const response = await call("/api/project/coding-agent", {}, "Couldn't load your coding agent.", projectId);
  return checkedCodingAgent(await response.json());
}

export async function chooseCodingAgent(projectId: string, agent: AgentId): Promise<CodingAgent> {
  const response = await call("/api/project/coding-agent", { method: "PUT", body: JSON.stringify({ agent }) }, "Couldn't save your coding agent.", projectId);
  return checkedCodingAgent(await response.json());
}

/** True for the server's refusal to send before a coding agent is chosen (connect/agents.py). */
export function needsAgent(message: string) {
  return message === "Choose your coding agent first.";
}

/**
 * A short reminder of how the chosen agent works with the permission modes, or "" when there is
 * nothing to add. Codex can't ask before acting, so Manual and Plan run it read-only
 * (server: connect/codex.py SANDBOX_FOR_MODE).
 */
export function agentHint(view: CodingAgent | null) {
  if (view && view.agent === "codex") {
    return "ChatGPT can't ask first: in Manual and Plan it only reads; pick Accept edits or Auto to let it change files.";
  }
  return "";
}

/** The chosen agent's name, or "" when none is chosen. */
export function agentLabel(view: CodingAgent | null) {
  if (!view || view.agent === null) return "";
  const choice = view.choices.find((item) => item.id === view.agent);
  if (!choice) return "";
  return choice.label;
}
