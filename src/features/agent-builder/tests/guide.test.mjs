import assert from "node:assert/strict";
import test from "node:test";
import { GUIDE, guideStep, initialView, progressOf, progressSummary } from "../services/guide.ts";
import { SECTORS } from "../services/sectors.ts";

test("every sector has a guided step with a title and a hint", () => {
  for (const sector of SECTORS) {
    assert.ok(GUIDE[sector.id].title, `${sector.id} needs a title`);
    assert.ok(GUIDE[sector.id].hint, `${sector.id} needs a hint`);
  }
});

test("guided steps move one sector at a time and stop at either end", () => {
  assert.equal(guideStep("agent", 1), "stages");
  assert.equal(guideStep("stages", 1), "shared");
  assert.equal(guideStep("shared", -1), "stages");
  assert.equal(guideStep("deployment", 1), "deployment");
  assert.equal(guideStep("agent", -1), "agent");
});

test("a new agent opens guided, a saved one opens as the structure", () => {
  assert.equal(initialView(null, true), "guided");
  assert.equal(initialView(null, false), "structure");
});

test("the person's saved choice wins over the default", () => {
  assert.equal(initialView("structure", true), "structure");
  assert.equal(initialView("guided", false), "guided");
});

test("an unknown stored value is ignored in favour of the default", () => {
  assert.equal(initialView("sideways", true), "guided");
  assert.equal(initialView("", false), "structure");
});

test("progress counts the required steps only, so shared files don't count", () => {
  assert.deepEqual(progressOf({}), { done: 0, total: 3, next: "agent" });
  assert.deepEqual(progressOf({ agent: true }), { done: 1, total: 3, next: "stages" });
  assert.deepEqual(progressOf({ agent: true, stages: true }), { done: 2, total: 3, next: "deployment" });
  assert.deepEqual(progressOf({ agent: true, stages: true, deployment: true, shared: false }), { done: 3, total: 3, next: null });
});

test("a step finished out of order still counts, and the next is the first one left", () => {
  assert.deepEqual(progressOf({ deployment: true }), { done: 1, total: 3, next: "agent" });
});

test("the progress line says how many steps are left, and that it's ready at the end", () => {
  assert.equal(progressSummary({ done: 1, total: 3, next: "stages" }), "1 of 3 required steps done: 2 steps to go, next Stages.");
  assert.equal(progressSummary({ done: 2, total: 3, next: "deployment" }), "2 of 3 required steps done: 1 step to go, next Check.");
  assert.equal(progressSummary({ done: 3, total: 3, next: null }), "All 3 required steps are done. Save when you're ready.");
});
