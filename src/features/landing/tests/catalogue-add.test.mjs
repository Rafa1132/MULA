import assert from "node:assert/strict";
import test from "node:test";
import { AGENT_NAME, addCatalogueAgent, addedAgentFrom, myAgentsHref } from "../services/catalogue-add.ts";

test("after adding, the link goes back to My agents and names the agent", () => {
  assert.equal(myAgentsHref("sales"), "/workspace?added=sales#agents");
  assert.equal(addedAgentFrom("?added=sales"), "sales");
});

test("My agents ignores a missing or unsafe added name", () => {
  for (const search of ["", "?added=", "?added=Sales", "?added=..%2Fx", "?added=a%20b", "?other=sales"]) {
    assert.equal(addedAgentFrom(search), "", search);
  }
});

test("agent names follow the server's folder rule", () => {
  for (const good of ["sales", "customer-service", "a1"]) assert.ok(AGENT_NAME.test(good), good);
  for (const bad of ["", "-x", "Sales", "a_b", "a/b", "..", "x".repeat(65)]) assert.ok(!AGENT_NAME.test(bad), bad);
});

test("adding refuses an unsafe name before any request", async () => {
  const calls = [];
  globalThis.fetch = async (url) => { calls.push(url); return new Response("{}"); };
  await assert.rejects(addCatalogueAgent("../etc"), /isn't in the Catalogue/);
  assert.deepEqual(calls, []);
});

test("adding posts to the account inventory and reads the server's reason on failure", async () => {
  const calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push([url, init.method]);
    if (url.endsWith("/nope")) return Response.json({ detail: "That agent isn't in the Catalogue." }, { status: 404 });
    return Response.json({ name: "sales", version: 1, description: "Sales review" }, { status: 201 });
  };
  assert.equal((await addCatalogueAgent("sales")).version, 1);
  assert.deepEqual(calls[0], ["/api/inventory/catalogue/sales", "POST"]);
  await assert.rejects(addCatalogueAgent("nope"), /isn't in the Catalogue/);
});

test("a server without the Catalogue route says it needs updating, not just Not Found", async () => {
  globalThis.fetch = async () => Response.json({ detail: "Not Found" }, { status: 404 });
  await assert.rejects(addCatalogueAgent("sales"), /needs updating/);
});

test("an ended session says to log in again", async () => {
  globalThis.fetch = async () => new Response("", { status: 401 });
  await assert.rejects(addCatalogueAgent("sales"), /Log in again/);
});
