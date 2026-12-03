import assert from "node:assert/strict";
import test from "node:test";
import { addCard, archiveCard, CARD_ID, changeCard, cleanDraft, loadCard, moveCard, readError } from "../services/board.ts";

const PROJECT = "6d5c2141-efd5-40d9-8327-8f4dd8a1736f";

function withPage(calls, answer) {
  globalThis.window = { location: { pathname: `/projects/${PROJECT}/board` } };
  globalThis.fetch = async (url, init) => {
    calls.push({ url, init });
    return answer();
  };
}

test("card ids are checked; anything else never builds a URL", async () => {
  assert.ok(CARD_ID.test("t_ae9b8693"));
  assert.ok(CARD_ID.test("t_3f9c0a1b2d4e5f60"));
  for (const bad of ["t_xyz", "x_ae9b8693", "t_ae9b8693/../x", "t_AE9B8693", ""]) assert.equal(CARD_ID.test(bad), false, bad);
  const calls = [];
  withPage(calls, () => Response.json({}));
  await assert.rejects(loadCard("../../api/team"), /isn't on this board/);
  assert.equal(calls.length, 0);
});

test("calls carry the page's project, and a move is a PATCH of only the column", async () => {
  const calls = [];
  withPage(calls, () => Response.json({ id: "t_ae9b8693" }));
  await moveCard("t_ae9b8693", "in_progress");
  assert.equal(calls[0].url, "/api/board/cards/t_ae9b8693");
  assert.equal(calls[0].init.method, "PATCH");
  assert.deepEqual(JSON.parse(calls[0].init.body), { column: "in_progress" });
  assert.equal(new Headers(calls[0].init.headers).get("X-Mula-Project"), PROJECT);
});

test("a new card sends trimmed text and the assignee, or null for nobody", async () => {
  assert.deepEqual(cleanDraft({ title: "  Restock  ", notes: " five ", assignee: "" }), { title: "Restock", notes: "five", assignee: null });
  const calls = [];
  withPage(calls, () => Response.json({ id: "t_ae9b8693" }, { status: 201 }));
  await addCard({ title: " Order boxes ", notes: "", assignee: "agent:operator" });
  assert.deepEqual(JSON.parse(calls[0].init.body), { title: "Order boxes", notes: "", assignee: { kind: "agent", id: "operator" } });
  await changeCard("t_ae9b8693", { title: "Order boxes", notes: "", assignee: `member:${PROJECT}` });
  assert.deepEqual(JSON.parse(calls[1].init.body).assignee, { kind: "member", id: PROJECT });
});

test("archive accepts an empty 204 answer", async () => {
  const calls = [];
  withPage(calls, () => new Response(null, { status: 204 }));
  await archiveCard("t_ae9b8693");
  assert.equal(calls[0].url, "/api/board/cards/t_ae9b8693/archive");
});

test("errors show the server's message, or a readable fallback", async () => {
  assert.equal(await readError(Response.json({ detail: "Choose one of the project's teammates or agents, or nobody." }, { status: 422 })),
    "Choose one of the project's teammates or agents, or nobody.");
  assert.equal(await readError(new Response("<html>", { status: 502 })), "The Board couldn't do that. Please try again.");
  assert.equal(await readError(Response.json({ detail: "Not Found" }, { status: 404 })), "The Board couldn't do that. Please try again.");
  assert.match(await readError(new Response("", { status: 401 })), /session expired/);
});
