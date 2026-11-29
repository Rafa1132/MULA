import assert from "node:assert/strict";
import test from "node:test";
import { CLIENTS, setupFor, whereToPaste } from "../services/mcp.ts";

const PROJECT = "0b6f3c1e-8a2d-4f5e-9c7b-1d2e3f4a5b6c";
const URL = `http://127.0.0.1:8000/workspace-mcp/${PROJECT}/mula-mcp`;
const SECRET = "mula_agent_" + "a1B2_c3-".repeat(5);

test("Claude Code gets one command with the key, at user scope", () => {
  const command = setupFor("claude-code", "mula-mcp", URL, SECRET);
  assert.equal(command, `claude mcp add --scope user --transport http mula-mcp ${URL} --header "Authorization: Bearer ${SECRET}"`);
});

test("Codex gets config.toml lines, others the mcpServers JSON", () => {
  const codex = setupFor("codex", "mula-mcp", URL, SECRET);
  assert.ok(codex.startsWith("[mcp_servers.mula-mcp]"));
  assert.ok(codex.includes(`http_headers = { "Authorization" = "Bearer ${SECRET}" }`));
  const other = JSON.parse(setupFor("other", "mula-mcp", "https://mula.example.com/workspace-mcp/", SECRET));
  assert.deepEqual(other.mcpServers["mula-mcp"], {
    type: "http", url: "https://mula.example.com/workspace-mcp/", headers: { Authorization: `Bearer ${SECRET}` },
  });
});

test("nothing odd from the server reaches a pasted command", () => {
  for (const [url, secret] of [[URL, "mula_agent_x\"; rm -rf ~"], [URL, "mula_connect_" + "a".repeat(30)], ["http://evil/$(id)/workspace-mcp/", SECRET],
    [`http://127.0.0.1:8000/workspace-mcp/${PROJECT}/x;id`, SECRET], ["http://127.0.0.1:8000/workspace-mcp/nope/mula-mcp", SECRET]]) {
    assert.throws(() => setupFor("claude-code", "mula-mcp", url, secret), undefined, `${url} ${secret}`);
  }
  for (const name of ["Mula MCP", "x; rm -rf ~", "", "-mcp"]) {
    assert.throws(() => setupFor("claude-code", name, URL, SECRET), undefined, name);
  }
});

test("every client says where to paste", () => {
  for (const client of CLIENTS) assert.ok(whereToPaste(client.id, "mula-mcp").length > 10, client.id);
});

test("the Claude app is offered first and needs only the URL", async () => {
  const { CLIENTS: clients, CLAUDE_APP, whereToPaste: where } = await import("../services/mcp.ts");
  assert.equal(clients[0].id, CLAUDE_APP);
  assert.ok(where(CLAUDE_APP, "mula-mcp").includes("Name it mula-mcp"));
});

test("each Claude app connector gets an address Claude hasn't seen, for the same project", async () => {
  const { claudeAppConnector, connectorTag } = await import("../services/mcp.ts");
  assert.deepEqual(claudeAppConnector(URL, "mula-mcp", "k3f9"), { url: `${URL}-k3f9`, name: "mula-mcp-k3f9" });
  assert.match(connectorTag(), /^[a-z0-9]{4}$/);
  assert.equal(connectorTag((bytes) => bytes.fill(0)), "aaaa");
  assert.notEqual(connectorTag(), connectorTag(), "random each time (a 1 in 1.7 million repeat)");
  for (const [url, name, tag] of [[URL, "mula-mcp", "K3F9"], [URL, "mula-mcp", "a;b"], ["http://127.0.0.1:8000/workspace-mcp/", "mula-mcp", "k3f9"], [URL, "x; rm", "k3f9"]]) {
    assert.throws(() => claudeAppConnector(url, name, tag), undefined, `${url} ${name} ${tag}`);
  }
});

test("each app gets the setup shape it reads, with the key only in its header", async () => {
  const { setupFor: setup, isSignInApp, CHATGPT, CLAUDE_APP: claude, whereToPaste: where } = await import("../services/mcp.ts");
  const bearer = { Authorization: `Bearer ${SECRET}` };
  assert.deepEqual(JSON.parse(setup("cursor", "mula-mcp", URL, SECRET)), { mcpServers: { "mula-mcp": { url: URL, headers: bearer } } });
  assert.deepEqual(JSON.parse(setup("vscode", "mula-mcp", URL, SECRET)), { servers: { "mula-mcp": { type: "http", url: URL, headers: bearer } } });
  assert.deepEqual(JSON.parse(setup("gemini-cli", "mula-mcp", URL, SECRET)), { mcpServers: { "mula-mcp": { httpUrl: URL, headers: bearer } } });
  assert.deepEqual(JSON.parse(setup("windsurf", "mula-mcp", URL, SECRET)), { mcpServers: { "mula-mcp": { serverUrl: URL, headers: bearer } } });
  assert.ok(isSignInApp(CHATGPT) && isSignInApp(claude) && !isSignInApp("cursor"));
  assert.ok(where(CHATGPT, "mula-mcp").includes("OAuth"));
});
