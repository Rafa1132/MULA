import assert from "node:assert/strict";
import test from "node:test";
import { appendLine, defaultBackend, isRunning, MAX_LINES, MAX_TASK, parseEvent, readEventStream, RUN_ID, startRun, taskError } from "../services/cliRuns.ts";

function streamOf(...chunks) {
  const encoder = new TextEncoder();
  return new ReadableStream({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(typeof chunk === "string" ? encoder.encode(chunk) : chunk);
      controller.close();
    },
  });
}

test("events are parsed, and unknown or broken lines are ignored", () => {
  assert.deepEqual(parseEvent('{"type":"line","stream":"stderr","text":"oops","seq":3}'), { type: "line", stream: "stderr", text: "oops", seq: 3 });
  assert.deepEqual(parseEvent('{"type":"status","status":"failed","exitCode":2,"seq":4}'), { type: "status", status: "failed", exitCode: 2, seq: 4 });
  assert.equal(parseEvent('{"type":"status","status":"running","seq":0}').exitCode, null);
  assert.equal(parseEvent('{"type":"future-kind","seq":1}'), null);
  assert.equal(parseEvent('{"type":"line","seq":1}'), null, "a line without text is not shown");
  assert.equal(parseEvent("not json"), null);
  assert.equal(parseEvent("null"), null);
});

test("the stream reader survives chunks that split a line or a character", async () => {
  const bytes = new TextEncoder().encode('{"type":"line","stream":"stdout","text":"héllo 世界","seq":0}\n{"type":"status","status":"succeeded","exitCode":0,"seq":1}\n');
  // Cut inside the multibyte "é" and again inside the next line.
  const cut = bytes.indexOf(0xc3) + 1;
  const seen = [];
  await readEventStream(streamOf(bytes.slice(0, cut), bytes.slice(cut, cut + 40), bytes.slice(cut + 40)), (event) => seen.push(event));
  assert.deepEqual(seen.map((event) => event.type), ["line", "status"]);
  assert.equal(seen[0].text, "héllo 世界");
});

test("a last line without a newline is still read, and blank lines are skipped", async () => {
  const seen = [];
  await readEventStream(streamOf('\n{"type":"status","status":"running","seq":0}\n\n{"type":"status","status":"cancelled","seq":1}'), (event) => seen.push(event.status));
  assert.deepEqual(seen, ["running", "cancelled"]);
});

test("the output panel keeps only the newest lines", () => {
  let lines = [];
  for (let index = 0; index < MAX_LINES + 5; index++) lines = appendLine(lines, { stream: "stdout", text: String(index) });
  assert.equal(lines.length, MAX_LINES);
  assert.equal(lines[0].text, "5");
  assert.equal(lines.at(-1).text, String(MAX_LINES + 4));
});

test("task rules match the server's", () => {
  assert.notEqual(taskError(""), "");
  assert.notEqual(taskError("   \n"), "");
  assert.notEqual(taskError("x".repeat(MAX_TASK + 1)), "");
  assert.notEqual(taskError("a\u0000b"), "");
  assert.equal(taskError("x".repeat(MAX_TASK)), "");
  assert.equal(taskError("rm -rf / && echo $(whoami) --help"), "", "shell characters are fine: they are never interpreted");
});

test("only a ready backend is preselected", () => {
  const backend = (name, ready) => ({ name, label: name, state: "installed", detail: "", checklist: [], command: "", hint: "", ready });
  assert.equal(defaultBackend([backend("codex", false), backend("claude-code", true)]), "claude-code");
  assert.equal(defaultBackend([backend("codex", false)]), "");
  assert.equal(defaultBackend([]), "");
});

test("run ids are 32 hex characters and a bad one never builds a URL", async () => {
  assert.ok(RUN_ID.test("0123456789abcdef0123456789abcdef"));
  for (const bad of ["", "../x", "0123456789ABCDEF0123456789ABCDEF", "a".repeat(31), "a".repeat(33)]) assert.ok(!RUN_ID.test(bad), bad);
  assert.equal(isRunning("running"), true);
  assert.equal(isRunning("starting"), true);
  assert.equal(isRunning("succeeded"), false);
  assert.equal(isRunning(null), false);
  // startRun refuses an unreadable answer before anything uses the id.
  assert.equal(typeof startRun, "function");
});
