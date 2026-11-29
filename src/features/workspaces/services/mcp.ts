// One-click coding-agent connections (server: features/workspace_mcp). Connecting makes a key that
// opens only this project's workspace MCP server; the page then shows a setup with the key already in
// it, to paste once into Claude Code, Codex or another MCP client. The key is shown that one time.
import { PROJECT_HEADER, isProjectId } from "../../../common/services/project.ts";

// Apps that take a key in their settings; the server makes one per connection (workspace_mcp/routes.py).
export type AgentClient = "claude-code" | "codex" | "cursor" | "vscode" | "gemini-cli" | "windsurf" | "other";
export type AgentConnection = { id: string; label: string; created: string; last_used: string | null; revoked_at: string | null };
export type ConnectionList = { connections: AgentConnection[]; url: string; name: string; role: string };
export type NewConnection = { connection: AgentConnection; secret: string; url: string; name: string; client: AgentClient };

// Apps with their own sign-in (the Claude app and claude.ai, ChatGPT): you paste the project's address
// and approve on Mula's sign-in page (OAuth, server: workspace_mcp/oauth.py), so they need no key here.
// Any other app that signs in to MCP servers the same way works with that address too.
export const CLAUDE_APP = "claude-app";
export const CHATGPT = "chatgpt";
export type SignInApp = typeof CLAUDE_APP | typeof CHATGPT;
export type PanelChoice = AgentClient | SignInApp;
export const CLIENTS: { id: PanelChoice; label: string }[] = [
  { id: CLAUDE_APP, label: "Claude app" },
  { id: CHATGPT, label: "ChatGPT" },
  { id: "claude-code", label: "Claude Code" },
  { id: "codex", label: "Codex" },
  { id: "cursor", label: "Cursor" },
  { id: "vscode", label: "VS Code" },
  { id: "gemini-cli", label: "Gemini CLI" },
  { id: "windsurf", label: "Windsurf" },
  { id: "other", label: "Other MCP client" },
];

/** True for an app that signs in itself and only needs the project's address. */
export function isSignInApp(choice: PanelChoice): choice is SignInApp {
  return choice === CLAUDE_APP || choice === CHATGPT;
}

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
 * out of project folders that might be committed); Codex gets lines for ~/.codex/config.toml; the others
 * get their own JSON shape (VS Code says "servers", Gemini CLI "httpUrl", Windsurf "serverUrl"); any
 * other client gets the common mcpServers JSON. */
export function setupFor(client: AgentClient, name: string, url: string, secret: string) {
  const safe = checked(name, url, secret);
  const headers = { Authorization: `Bearer ${safe.secret}` };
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
  if (client === "cursor") return JSON.stringify({ mcpServers: { [safe.name]: { url: safe.url, headers } } }, null, 2);
  if (client === "vscode") return JSON.stringify({ servers: { [safe.name]: { type: "http", url: safe.url, headers } } }, null, 2);
  if (client === "gemini-cli") return JSON.stringify({ mcpServers: { [safe.name]: { httpUrl: safe.url, headers } } }, null, 2);
  if (client === "windsurf") return JSON.stringify({ mcpServers: { [safe.name]: { serverUrl: safe.url, headers } } }, null, 2);
  return JSON.stringify({ mcpServers: { [safe.name]: { type: "http", url: safe.url, headers } } }, null, 2);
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
  if (client === CHATGPT) return `In ChatGPT: Settings → Apps & Connectors → Advanced, turn on Developer mode, then Create. Name it ${name}, paste this URL, choose OAuth, then sign in to Mula and choose this project.`;
  if (client === "claude-code") return "Run this once in a terminal. Then start claude anywhere and type /mcp to see Mula connected.";
  if (client === "codex") return "Add these lines to ~/.codex/config.toml, then restart Codex.";
  if (client === "cursor") return "Add this to ~/.cursor/mcp.json (Cursor Settings → MCP → Add new global MCP server), merging with any servers already there.";
  if (client === "vscode") return "In VS Code: Command Palette → MCP: Open User Configuration, and merge this in. Copilot's agent mode then lists Mula's tools.";
  if (client === "gemini-cli") return "Add this to ~/.gemini/settings.json, merging with any servers already there, then restart gemini.";
  if (client === "windsurf") return "Add this to ~/.codeium/windsurf/mcp_config.json (Windsurf Settings → Cascade → MCP servers), then refresh.";
  return "Add this to your app's MCP settings. Most apps use this shape; if yours names the fields differently, keep the URL and the Authorization header.";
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
