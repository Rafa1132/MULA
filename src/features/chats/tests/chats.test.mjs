import assert from "node:assert/strict";
import test from "node:test";
import { CHAT_ID, chatHref, formatChatDate, messageCount, NEW_CHAT, splitLines } from "../services/chats.ts";

const PROJECT = "6d5c2141-efd5-40d9-8327-8f4dd8a1736f";

test("chat ids are 32 lowercase hex characters, and a bad one never builds a URL", () => {
  assert.ok(CHAT_ID.test("0123456789abcdef0123456789abcdef"));
  for (const bad of ["", NEW_CHAT, "../x", "0123456789ABCDEF0123456789ABCDEF", "a".repeat(31), "a".repeat(33), "a".repeat(31) + "/"]) {
    assert.ok(!CHAT_ID.test(bad), JSON.stringify(bad));
  }
});

test("a chat opens at its own page inside its project, and a draft at /chats/new", () => {
  assert.equal(chatHref(PROJECT, "0123456789abcdef0123456789abcdef"), `/projects/${PROJECT}/chats/0123456789abcdef0123456789abcdef`);
  assert.equal(chatHref(PROJECT, NEW_CHAT), `/projects/${PROJECT}/chats/new`);
});

test("dates read as a short local date and time, and junk reads as nothing", () => {
  const text = formatChatDate("2026-08-06T13:22:00Z", "en-US");
  assert.match(text, /2026/);
  assert.match(text, /Aug/);
  assert.equal(formatChatDate("not a date"), "");
  assert.equal(formatChatDate(""), "");
});

test("message counts are singular for one", () => {
  assert.equal(messageCount(1), "1 message");
  assert.equal(messageCount(0), "0 messages");
  assert.equal(messageCount(4), "4 messages");
});

test("a live stream is read in whole lines, even when a chunk splits one", () => {
  let state = splitLines("", '{"type":"turn_started","author":"sari"}\n{"type":"tok');
  assert.deepEqual(state.lines, ['{"type":"turn_started","author":"sari"}']);
  assert.equal(state.rest, '{"type":"tok');
  state = splitLines(state.rest, 'en"}\n\n{"type":"ping"}\n');
  assert.deepEqual(state.lines, ['{"type":"token"}', '{"type":"ping"}'], "blank lines are skipped");
  assert.equal(state.rest, "");
});
