import assert from "node:assert/strict";
import test from "node:test";
import { GUIDE, guideStep, initialView } from "../services/guide.ts";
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
