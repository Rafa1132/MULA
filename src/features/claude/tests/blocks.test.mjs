import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { applyEvent, blocksText, isBlockEvent, MAX_BLOCKS, modelFromCommandResult, modelLabel, normalizeSaved, resultLine, tokensLabel, toolState } from "../services/blocks.ts";
import { canChange, folderError, isOwner, MAX_FOLDER, modesFor, readMode, REQUEST_ID, writeMode } from "../services/claude.ts";

test("the owner and editors get every mode, members Plan only, and never bypass", () => {
  for (const role of ["owner", "editor"]) {
    assert.ok(canChange(role));
    assert.deepEqual(modesFor(role).map((option) => option.value), ["manual", "acceptEdits", "auto", "plan"]);
  }
  for (const role of ["member", "", "admin"]) {
    assert.ok(!canChange(role));
    assert.deepEqual(modesFor(role).map((option) => option.value), ["plan"]);
  }
  for (const role of ["owner", "member"]) {
    assert.ok(!modesFor(role).some((option) => /bypass|dontAsk/i.test(option.value)));
  }
});

test("the picked mode is remembered, within what the viewer may pick", () => {
  const values = new Map();
  const storage = { getItem: (key) => values.get(key) ?? null, setItem: (key, value) => values.set(key, value) };
  assert.equal(readMode(storage, "owner"), "manual");
  assert.equal(readMode(storage, "member"), "plan");
  assert.equal(writeMode(storage, "auto"), true);
  assert.equal(readMode(storage, "owner"), "auto");
  assert.equal(readMode(storage, "editor"), "auto");
  assert.equal(readMode(storage, "member"), "plan", "a member never inherits Auto");
  values.set("mula.claude-permission-mode", "bypassPermissions");
  assert.equal(readMode(storage, "owner"), "manual");
  const blocked = { getItem: () => { throw new Error("blocked"); }, setItem: () => { throw new Error("blocked"); } };
  assert.equal(readMode(blocked, "owner"), "manual");
  assert.equal(writeMode(blocked, "auto"), false);
  assert.equal(readMode(null, "member"), "plan");
  assert.equal(writeMode(null, "auto"), false);
});

function fixture(name) {
  return JSON.parse(readFileSync(new URL(`./fixtures/${name}.json`, import.meta.url), "utf8"));
}

function build(events) {
  return events.reduce((blocks, event) => applyEvent(blocks, event), []);
}

// The server keeps a waiting prompt's request id only while it waits; saved blocks never have it.
function withoutRequestIds(blocks) {
  return blocks.map((block) => {
    const { request_id: _ignored, ...rest } = block;
    return rest;
  });
}

test("the browser builds exactly the blocks the server saves, for every real capture", () => {
  for (const name of ["read_only_bash", "permission_prompt", "slash_compact", "slash_clear", "slash_cost", "interrupt"]) {
    const { events, blocks } = fixture(name);
    assert.deepEqual(withoutRequestIds(build(events)), blocks, name);
  }
});

test("a tool turn is a tool row, then text, then the end-of-reply line", () => {
  const blocks = build(fixture("read_only_bash").events);
  assert.deepEqual(blocks.map((block) => block.type), ["tool", "text", "result"]);
  assert.equal(blocks[0].name, "Bash");
  assert.equal(toolState(blocks[0]), "Done");
  assert.match(blocksText(blocks), /hello\.txt/);
});

test("a denied edit shows as denied and failed output", () => {
  const blocks = build(fixture("permission_prompt").events);
  const tool = blocks.find((block) => block.type === "tool");
  assert.equal(tool.permission, "denied");
  assert.equal(toolState(tool), "Denied");
  assert.equal(tool.result.is_error, true);
});

test("a prompt waits as pending, with the id the answer is sent with, until it is answered", () => {
  const request = fixture("permission_prompt").events.find((event) => event.type === "permission_request");
  let blocks = build(fixture("permission_prompt").events.filter((event) => event.type === "tool_use"));
  blocks = applyEvent(blocks, request);
  const waiting = blocks.find((block) => block.type === "tool");
  assert.equal(waiting.permission, "pending");
  assert.equal(waiting.request_id, request.request_id);
  assert.equal(toolState(waiting), "Waiting for your OK");
  for (const [allow, expired, expected] of [[true, false, "allowed"], [false, false, "denied"], [false, true, "expired"]]) {
    const answered = applyEvent(blocks, { type: "permission_answered", request_id: request.request_id, allow, expired });
    assert.equal(answered.find((block) => block.type === "tool").permission, expected);
  }
});

test("an answer for an unknown prompt changes nothing", () => {
  const blocks = build(fixture("read_only_bash").events);
  assert.deepEqual(applyEvent(blocks, { type: "permission_answered", request_id: "nope", allow: true }), blocks);
});

test("a prompt with no tool row gets its own row", () => {
  const blocks = applyEvent([], { type: "permission_request", request_id: "r1", tool: "Write", tool_use_id: "t1", summary: "a.txt", input: "{}" });
  assert.equal(blocks.length, 1);
  assert.equal(blocks[0].permission, "pending");
});

test("streamed text joins into one block, and a tool splits it", () => {
  let blocks = applyEvent([], { type: "token", content: "Hel" });
  blocks = applyEvent(blocks, { type: "token", content: "lo" });
  assert.deepEqual(blocks, [{ type: "text", text: "Hello" }]);
  blocks = applyEvent(blocks, { type: "tool_use", id: "t", name: "Read", summary: "a", input: "{}" });
  blocks = applyEvent(blocks, { type: "token", content: "Done" });
  assert.deepEqual(blocks.map((block) => block.type), ["text", "tool", "text"]);
  assert.equal(blocksText(blocks), "HelloDone");
});

test("applying an event never changes the blocks it was given", () => {
  const before = build([{ type: "token", content: "a" }]);
  const copy = JSON.parse(JSON.stringify(before));
  applyEvent(before, { type: "token", content: "b" });
  assert.deepEqual(before, copy);
});

test("events that aren't part of a reply are ignored, and the block list is bounded", () => {
  assert.deepEqual(applyEvent([], { type: "session", chat_id: "x" }), []);
  assert.deepEqual(applyEvent([], { type: "init", model: "m" }), []);
  assert.ok(isBlockEvent("tool_use"));
  assert.ok(!isBlockEvent("done"));
  let blocks = [];
  for (let index = 0; index < MAX_BLOCKS + 50; index++) blocks = applyEvent(blocks, { type: "tool_use", id: String(index), name: "Read", summary: "", input: "" });
  assert.equal(blocks.length, MAX_BLOCKS);
});

test("saved blocks are checked: junk is dropped, not rendered", () => {
  assert.equal(normalizeSaved(null), undefined);
  assert.equal(normalizeSaved("x"), undefined);
  const saved = normalizeSaved([
    { type: "text", text: "hi" }, { type: "mystery" }, null, 5, { type: "text" },
    { type: "tool", id: "t", name: "Bash", summary: "ls", input: "{}", result: { content: "x", is_error: false }, permission: "bogus" },
    { type: "result", tokens: "lots", turns: 2, denied_tools: ["Write", 3] },
  ]);
  assert.deepEqual(saved.map((block) => block.type), ["text", "tool", "result"]);
  assert.equal(saved[1].permission, null, "an unknown permission state is not trusted");
  assert.equal(saved[2].tokens, null);
  assert.deepEqual(saved[2].denied_tools, ["Write"]);
});

test("a server-saved reply round-trips through normalizeSaved unchanged", () => {
  for (const name of ["read_only_bash", "permission_prompt", "slash_compact", "slash_clear"]) {
    const { blocks } = fixture(name);
    assert.deepEqual(normalizeSaved(blocks), blocks, name);
  }
});

test("a tool's state in words", () => {
  const tool = { type: "tool", id: "t", name: "Bash", summary: "", input: "", result: null, permission: null };
  assert.equal(toolState(tool), "Running");
  assert.equal(toolState({ ...tool, result: { content: "", is_error: false } }), "Done");
  assert.equal(toolState({ ...tool, result: { content: "", is_error: true } }), "Failed");
  assert.equal(toolState({ ...tool, permission: "expired" }), "Not answered");
});

test("token counts read like people say them", () => {
  assert.equal(tokensLabel(23793), "24k");
  assert.equal(tokensLabel(1234), "1.2k");
  assert.equal(tokensLabel(9999), "10.0k");
  assert.equal(tokensLabel(850), "850");
  assert.equal(tokensLabel(0), "0");
  assert.equal(tokensLabel(null), "?");
});

test("the end-of-reply line shows tokens and never a price", () => {
  assert.equal(resultLine({ turns: 1, tokens: { input: 21139, output: 83 } }), "21k tokens read · 83 written");
  assert.equal(resultLine({ turns: 3, tokens: { input: 1500, output: 410 } }), "3 turns · 1.5k tokens read · 410 written");
  assert.equal(resultLine({ turns: 1, tokens: null }), "", "one turn with no usage has nothing to add");
  assert.equal(resultLine({ turns: 0, tokens: { input: 0, output: 0 } }), "", "a command that never reached the model has nothing to add");
  for (const block of [{ turns: 2, tokens: { input: 5000, output: 90 } }, { turns: 1, tokens: { input: 5, output: 5 } }]) {
    assert.doesNotMatch(resultLine(block), /[$≈]|cost|USD/i);
  }
});

test("the reply's result block carries tokens from the event, and no cost", () => {
  const event = { type: "result", turns: 2, tokens: { input: 21139, output: 83 }, denied_tools: [], cost: 0.12 };
  const [block] = applyEvent([], event);
  assert.deepEqual(block, { type: "result", turns: 2, tokens: { input: 21139, output: 83 }, denied_tools: [] });
  assert.ok(!("cost" in block));
});

test("replies saved before tokens were shown still load, without their cost", () => {
  const [old] = normalizeSaved([{ type: "result", cost: 0.09, turns: 2, denied_tools: [] }]);
  assert.deepEqual(old, { type: "result", turns: 2, tokens: null, denied_tools: [] });
  assert.equal(resultLine(old), "2 turns");
  const [bad] = normalizeSaved([{ type: "result", turns: 1, tokens: { input: "x", output: 3 }, denied_tools: [] }]);
  assert.equal(bad.tokens, null, "unreadable tokens are dropped, not shown");
});

test("a model is named the way people know it, from the id Claude Code reports", () => {
  const models = [
    { value: "default", name: "Default (recommended)", resolved: "claude-sonnet-5-5" },
    { value: "opus", name: "Opus 5.5", resolved: "claude-opus-5-5" },
    { value: "sonnet", name: "Sonnet 5.5", resolved: "claude-sonnet-5-5" },
  ];
  assert.equal(modelLabel("claude-opus-5-5", models), "Opus 5.5");
  assert.equal(modelLabel("claude-sonnet-5-5", models), "Sonnet 5.5", "not 'Default', which could be any model");
  assert.equal(modelLabel("claude-mystery-9", models), "claude-mystery-9", "an unknown id is shown as it is");
  assert.equal(modelLabel("Sonnet 5.5", models), "Sonnet 5.5", "an already-friendly name is left alone");
  assert.equal(modelLabel("", models), "");
  assert.equal(modelLabel("claude-opus-5-5", []), "claude-opus-5-5", "before the list has loaded");
});

test("/model's answer names the model that was switched to", () => {
  assert.equal(modelFromCommandResult("Set model to Sonnet 5.5 for this session only"), "Sonnet 5.5");
  assert.equal(modelFromCommandResult("Set model to `Sonnet 5.5` for this session only"), "Sonnet 5.5", "markdown ticks are ignored");
  assert.equal(modelFromCommandResult("Set model to Opus 5.5."), "Opus 5.5");
  assert.equal(modelFromCommandResult("Set model to claude-fable-5-2"), "claude-fable-5-2");
  assert.equal(modelFromCommandResult("Unknown model: nope"), "", "an error answer changes nothing");
  assert.equal(modelFromCommandResult(""), "");
  assert.equal(modelFromCommandResult("You said: Set model to Opus 5.5 please"), "", "only an answer that starts with it counts");
});

test("folder paths are checked before they are sent", () => {
  assert.equal(folderError("/Users/me/repo"), "");
  assert.equal(folderError("~/repo"), "");
  assert.notEqual(folderError(""), "");
  assert.notEqual(folderError("   "), "");
  assert.notEqual(folderError("relative/path"), "");
  assert.notEqual(folderError("/" + "a".repeat(MAX_FOLDER)), "");
});

test("request ids are short safe tokens, and only an owner is one", () => {
  assert.ok(REQUEST_ID.test("467f15a0-de1a-4d4d-8fa6-44a0f5dba8d5"));
  for (const bad of ["", "../x", "a b", "a/b", "x".repeat(81), "bad!id"]) assert.ok(!REQUEST_ID.test(bad), bad);
  assert.ok(isOwner("owner"));
  assert.ok(!isOwner("member"));
  assert.ok(!isOwner(""));
});
