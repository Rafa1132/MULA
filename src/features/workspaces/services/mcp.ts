// One-click coding-agent connections (server: features/workspace_mcp). Connecting makes a key that
// opens only this project's workspace MCP server; the page then shows a setup with the key already in
// it, to paste once into Claude Code, Codex or another MCP client. The key is shown that one time.
import { PROJECT_HEADER, isProjectId } from "../../../common/services/project.ts";

export type AgentClient = "claude-code" | "codex" | "other";
export type AgentConnection = { id: string; label: string; created: string; last_used: string | null; revoked_at: string | null };
export type ConnectionList = { connections: AgentConnection[]; url: string; name: string; role: string };
export type NewConnection = { connection: AgentConnection; secret: string; url: string; name: string; client: AgentClient };

// The Claude app (and claude.ai) signs in itself: you paste the server's URL and approve on Mula's
// sign-in page (OAuth, server: workspace_mcp/oauth.py), so it needs no key from this page.
export const CLAUDE_APP = "claude-app";
export type PanelChoice = AgentClient | typeof CLAUDE_APP;
export const CLIENTS: { id: PanelChoice; label: string }[] = [
  { id: CLAUDE_APP, label: "Claude app" },
  { id: "claude-code", label: "Claude Code" },
  { id: "codex", label: "Codex" },
  { id: "other", label: "Other MCP client" },
];

// What the server sends; checked before it goes into a command someone will paste in a terminal.
const SECRET = /^mula_agent_[A-Za-z0-9_-]{20,80}$/;
// The project's own address: /workspace-mcp/<project id>/<name>-mcp (the plain /workspace-mcp/ still works).
const URL_PATTERN = /^https?:\/\/[A-Za-z0-9.:[\]-]+\/workspace-mcp\/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\/[a-z0-9-]{1,60})?$/;
// The server's name for this project's connection, like mula-mcp (server: workspace_mcp/routes.py mcp_name).
const NAME_PATTERN = /^[a-z0-9][a-z0-9-]{0,44}$/;

function checked(name: string, url: string, secret: string) {
  if (!NAME_PATTERN.test(name) || !URL_PATTERN.test(url) || !SECRET.test(secret)) throw new Error("The server sent a connection Mula can't use.");
  return { name, url, secret };
}

/** The setup to paste for `client`. Claude Code gets one terminal command (user scope, so the key stays
 * out of project folders that might be committed); Codex gets lines for ~/.codex/config.toml; any other
 * client gets the common mcpServers JSON. */
export function setupFor(client: AgentClient, name: string, url: string, secret: string) {
  const safe = checked(name, url, secret);
  if (client === "claude-code") {
    return `claude mcp add --scope user --transport http ${safe.name} ${safe.url} --header "Authorization: Bearer ${safe.secret}"`;
  }
  if (client === "codex") {
    return [
      `[mcp_servers.${safe.name}]`,
      `url = "${safe.url}"`,
      `http_headers = { "Authorization" = "Bearer ${safe.secret}" }`,
    ].join("\n");
  }
  const config = { mcpServers: { [safe.name]: { type: "http", url: safe.url, headers: { Authorization: `Bearer ${safe.secret}` } } } };
  return JSON.stringify(config, null, 2);
}

// A short random tag that makes each Claude app connector's address new to Claude (a-z, 0-9).
const TAG_CHARS = "abcdefghijklmnopqrstuvwxyz0123456789";
const TAG_LENGTH = 4;

export function connectorTag(random: (bytes: Uint8Array) => Uint8Array = (bytes) => crypto.getRandomValues(bytes)) {
  const bytes = random(new Uint8Array(TAG_LENGTH));
  return Array.from(bytes, (byte) => TAG_CHARS[byte % TAG_CHARS.length]).join("");
}

/**
 * The Claude app's connector: the project's address and name with `tag` added (mula-mcp → mula-mcp-k3f9).
 * The Claude app refuses an address it already has, even after the connector was removed there, and
 * Mula can't change the Claude account. Mula reads only the project id from the address, so every
 * tagged address opens the same project and never collides with an earlier one.
 */
export function claudeAppConnector(url: string, name: string, tag: string) {
  if (!/^[a-z0-9]{1,8}$/.test(tag) || !URL_PATTERN.test(url) || !NAME_PATTERN.test(name) || url.endsWith("/")) {
    throw new Error("The server sent an address Mula can't use.");
  }
  return { url: `${url}-${tag}`, name: `${name}-${tag}` };
}

/** Where to paste it, in a sentence. */
export function whereToPaste(client: PanelChoice, name: string) {
  if (client === CLAUDE_APP) return `In the Claude app or claude.ai: Settings → Connectors → Add custom connector. Name it ${name}, paste this URL, then sign in to Mula and choose this project.`;
  if (client === "claude-code") return "Run this once in a terminal. Then start claude anywhere and type /mcp to see Mula connected.";
  if (client === "codex") return "Add these lines to ~/.codex/config.toml, then restart Codex.";
  return "Add this to your client's MCP settings (Cursor, Windsurf, VS Code and most others use this shape).";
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

export async function listConnections(projectId: string): Promise<ConnectionList> {
  const result = await (await call(projectId, "/api/project/agent-connections", {}, "Couldn't load your coding agents.")).json();
  if (!result || !Array.isArray(result.connections)) throw new Error("The server sent connections Mula can't read.");
  return result;
}

export async function connectAgent(projectId: string, client: AgentClient): Promise<NewConnection> {
  const response = await call(projectId, "/api/project/agent-connections", { method: "POST", body: JSON.stringify({ client }) },
    "Couldn't connect the agent.");
  return response.json();
}

export async function disconnectAgent(projectId: string, connectionId: string) {
  if (!/^[0-9a-f-]{36}$/.test(connectionId)) throw new Error("That connection wasn't found.");
  await call(projectId, `/api/project/agent-connections/${connectionId}`, { method: "DELETE" }, "Couldn't disconnect the agent.");
}
