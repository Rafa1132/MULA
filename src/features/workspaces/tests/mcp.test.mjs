import assert from "node:assert/strict";
import test from "node:test";
import { CLIENTS, setupFor, whereToPaste } from "../services/mcp.ts";

const URL = "http://127.0.0.1:8000/workspace-mcp/";
const SECRET = "mula_agent_" + "a1B2_c3-".repeat(5);

test("Claude Code gets one command with the key, at user scope", () => {
  const command = setupFor("claude-code", URL, SECRET);
  assert.equal(command, `claude mcp add --scope user --transport http mula-workspaces ${URL} --header "Authorization: Bearer ${SECRET}"`);
});

test("Codex gets config.toml lines, others the mcpServers JSON", () => {
  const codex = setupFor("codex", URL, SECRET);
  assert.ok(codex.startsWith("[mcp_servers.mula-workspaces]"));
  assert.ok(codex.includes(`http_headers = { "Authorization" = "Bearer ${SECRET}" }`));
  const other = JSON.parse(setupFor("other", "https://mula.example.com/workspace-mcp/", SECRET));
  assert.deepEqual(other.mcpServers["mula-workspaces"], {
    type: "http", url: "https://mula.example.com/workspace-mcp/", headers: { Authorization: `Bearer ${SECRET}` },
  });
});

test("nothing odd from the server reaches a pasted command", () => {
  for (const [url, secret] of [[URL, "mula_agent_x\"; rm -rf ~"], [URL, "mula_connect_" + "a".repeat(30)], ["http://evil/$(id)/workspace-mcp/", SECRET]]) {
    assert.throws(() => setupFor("claude-code", url, secret), undefined, `${url} ${secret}`);
  }
});

test("every client says where to paste", () => {
  for (const client of CLIENTS) assert.ok(whereToPaste(client.id).length > 10, client.id);
});

test("the Claude app is offered first and needs only the URL", async () => {
  const { CLIENTS: clients, CLAUDE_APP, whereToPaste: where } = await import("../services/mcp.ts");
  assert.equal(clients[0].id, CLAUDE_APP);
  assert.ok(where(CLAUDE_APP).includes("Add custom connector"));
});
