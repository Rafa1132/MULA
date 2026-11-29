import assert from "node:assert/strict";
import test from "node:test";
import { channelItems, cliItemId, cliItems, isCliItem, isUsable } from "../services/inventory.ts";
import { WORKSPACE } from "./fixtures.mjs";

const backend = (name, state, extra = {}) => ({
  name, label: name, state, detail: `${name} is ${state}.`, checklist: [], command: "", hint: "", ready: state === "logged_in", ...extra,
});

function byId(backends) {
  return new Map(cliItems(backends, WORKSPACE).map((entry) => [entry.id, entry]));
}

test("there are exactly two CLI connector cards, Claude Code and Codex", () => {
  const items = byId([backend("claude-code", "logged_in"), backend("codex", "needs_setup"), backend("generic", "needs_setup")]);
  assert.deepEqual([...items.keys()], [cliItemId("claude-code"), cliItemId("codex")]);
  assert.ok([...items.keys()].every(isCliItem));
  assert.ok(!isCliItem("connector:whatsapp"));
});

test("each login state maps to an inventory status", () => {
  const items = byId([backend("claude-code", "logged_in"), backend("codex", "installed", { command: "codex login", ready: false })]);
  assert.equal(items.get("connector:claude-code").status, "connected");
  assert.ok(isUsable(items.get("connector:claude-code")));
  assert.equal(items.get("connector:codex").status, "installed");
  assert.match(items.get("connector:codex").setupHint, /Run: codex login/, "the exact command is shown");
  assert.equal(byId([backend("claude-code", "needs_setup"), backend("codex", "error")]).get("connector:codex").status, "error");
});

test("a ready CLI shows no setup hint", () => {
  assert.equal(byId([backend("claude-code", "logged_in"), backend("codex", "logged_in")]).get("connector:claude-code").setupHint, "");
});

test("a failed or incomplete read is shown as an error, never hidden", () => {
  for (const entry of byId(null).values()) {
    assert.equal(entry.status, "error");
    assert.match(entry.setupHint, /Reload/);
  }
  const missing = byId([backend("claude-code", "logged_in")]).get("connector:codex");
  assert.equal(missing.status, "error");
  assert.doesNotMatch(missing.setupHint, /Reload/, "a server that doesn't list it is not a failed read");
});

test("a CLI can change data, so agents that use one are asked to get approval", () => {
  for (const entry of byId([backend("claude-code", "logged_in"), backend("codex", "logged_in")]).values()) {
    assert.deepEqual(entry.sideEffects, ["changes_data"]);
    assert.equal(entry.type, "connector");
    assert.equal(entry.sample, false);
  }
});

test("channelItems adds CLI cards only when the CLI state was read", () => {
  const base = { whatsapp: null, knowledgeEntries: 0 };
  assert.equal(channelItems(base, WORKSPACE).length, 2);
  assert.equal(channelItems({ ...base, cli: [backend("claude-code", "logged_in")] }, WORKSPACE).length, 4);
  assert.equal(channelItems({ ...base, cli: null }, WORKSPACE).length, 4);
});
