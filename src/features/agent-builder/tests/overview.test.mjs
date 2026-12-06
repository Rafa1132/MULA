import assert from "node:assert/strict";
import test from "node:test";
import { agentState, savedLine, stageChips, titleFromFolder } from "../services/overview.ts";

test("a Draft stays a Draft, errors need fixing, and otherwise the agent is Ready", () => {
  assert.equal(agentState("draft", true), "Draft");
  assert.equal(agentState("draft", false), "Draft");
  assert.equal(agentState("ready", true), "Needs fixing");
  assert.equal(agentState(undefined, false), "Ready");
});

test("the line under the name says the state and when it was saved", () => {
  assert.equal(savedLine("Ready", "12/6/2026"), "Ready · Saved 12/6/2026");
  assert.equal(savedLine("Draft", ""), "Draft");
});

test("stages are numbered from 01 in run order, and an unnamed one is still labelled", () => {
  assert.deepEqual(stageChips(["Intake", " Plan ", ""]), [
    { number: "01", title: "Intake" },
    { number: "02", title: "Plan" },
    { number: "03", title: "Untitled stage" },
  ]);
  assert.deepEqual(stageChips([]), []);
  // A stage named by its folder reads as a title.
  assert.deepEqual(stageChips(["04-render"]), [{ number: "01", title: "Render" }]);
});

test("a stage folder reads as a title", () => {
  assert.equal(titleFromFolder("03-spec"), "Spec");
  assert.equal(titleFromFolder("04_render_video"), "Render video");
  assert.equal(titleFromFolder("notes"), "Notes");
  assert.equal(titleFromFolder("01-"), "01-");
});
