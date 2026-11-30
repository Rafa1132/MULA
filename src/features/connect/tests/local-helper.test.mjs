import assert from "node:assert/strict";
import test from "node:test";
import { isLocalRequest, keyFile, localConnectAvailable, venvPython } from "../server/local-helper.ts";

function request(method, headers) {
  return new Request("http://127.0.0.1:3000/api/local-connect", { method, headers });
}

test("only this computer's own page may start Mula Connect", () => {
  assert.ok(isLocalRequest(request("GET", { host: "127.0.0.1:3000" })));
  assert.ok(isLocalRequest(request("POST", { host: "127.0.0.1:3000", origin: "http://127.0.0.1:3000" })));
  assert.ok(isLocalRequest(request("POST", { host: "localhost:3000", origin: "http://localhost:3000" })));
  // Another site, even one whose name points at 127.0.0.1 (DNS rebinding), or a change with no origin.
  assert.ok(!isLocalRequest(request("POST", { host: "127.0.0.1:3000", origin: "https://evil.example" })));
  assert.ok(!isLocalRequest(request("POST", { host: "127.0.0.1:3000" })));
  assert.ok(!isLocalRequest(request("GET", { host: "evil.example:3000" })));
  assert.ok(!isLocalRequest(request("POST", { host: "43-173-36-209.sslip.io", origin: "https://43-173-36-209.sslip.io" })));
});

test("a saved key's file name is only ever a plain username", () => {
  assert.equal(keyFile("/mula", "rafa"), "/mula/.runtime/connect/rafa.key");
  for (const bad of ["../etc", "a/b", ".hidden", "", "x".repeat(65), "Rafa"]) {
    assert.equal(keyFile("/mula", bad), null, bad);
  }
});

test("a hosted copy of the web app never starts programs", () => {
  const saved = process.env.MULA_LOCAL_CONNECT;
  delete process.env.MULA_LOCAL_CONNECT;
  assert.equal(localConnectAvailable(), false);
  process.env.MULA_LOCAL_CONNECT = "true";
  assert.equal(localConnectAvailable(), true);
  if (saved === undefined) delete process.env.MULA_LOCAL_CONNECT;
  else process.env.MULA_LOCAL_CONNECT = saved;
});

test("the helper starts with the venv's Python on every system", () => {
  assert.ok(venvPython("/mula", "darwin").endsWith(["server", ".venv", "bin", "python"].join("/")));
  assert.ok(venvPython("/mula", "linux").endsWith("bin/python"));
  assert.ok(venvPython("/mula", "win32").includes("Scripts") && venvPython("/mula", "win32").endsWith("python.exe"));
});

test("only a well-formed --setup answer reaches the page", async () => {
  const { isAgent, setupResult } = await import("../server/local-helper.ts");
  assert.ok(isAgent("claude") && isAgent("codex") && !isAgent("gemini") && !isAgent(undefined));
  const line = JSON.stringify({ agents: { claude: { linked: true, login: "ra…", problem: null }, gemini: { linked: true } },
    added: [{ project: "Shop", name: "shop-mcp", agent: "claude", secret: "never shown" }], skipped: "nope" });
  const result = setupResult(`some log line\n${line}\n`);
  assert.deepEqual(Object.keys(result.agents), ["claude"]);
  assert.deepEqual(result.added, [{ project: "Shop", name: "shop-mcp", agent: "claude" }], "only known fields pass");
  assert.deepEqual(result.skipped, []);
  assert.throws(() => setupResult("Traceback (most recent call last)"));
});
