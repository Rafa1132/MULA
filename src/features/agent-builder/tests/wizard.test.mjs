import assert from "node:assert/strict";
import test from "node:test";
import { emptyDraft, emptyInput, emptyStage, missingParts, toSpec } from "../services/draft.ts";
import { WIZARD_STEPS, nextProblems, skipDropsWork, skipProblems, skipStep, stepAfter, stepBefore } from "../services/wizard.ts";

function named() {
  return { ...emptyDraft(), title: "Weekly Digest" };
}

test("the window has three steps, in order", () => {
  assert.deepEqual(WIZARD_STEPS.map((step) => step.id), ["agent", "stages", "shared"]);
  assert.equal(stepAfter("agent"), "stages");
  assert.equal(stepAfter("shared"), null);
  assert.equal(stepBefore("agent"), null);
  assert.equal(stepBefore("shared"), "stages");
});

test("the agent name and folder name can't be skipped; the description can", () => {
  const blank = emptyDraft();
  assert.ok(skipProblems("agent", blank).includes("Give the agent a name."));
  assert.deepEqual(skipProblems("agent", { ...named(), name: "new" }), ["“new” is reserved. Choose another folder name."]);
  assert.deepEqual(skipProblems("agent", named()), []);
  // Next needs the description too.
  assert.deepEqual(nextProblems("agent", named()), ["Describe what the agent does and when to use it."]);
  assert.deepEqual(nextProblems("agent", { ...named(), description: "Digests notes." }), []);
  // Stages and shared files never stop a skip.
  assert.deepEqual(skipProblems("stages", blank), []);
  assert.deepEqual(skipProblems("shared", blank), []);
});

test("Next on Stages needs complete stages", () => {
  assert.deepEqual(nextProblems("stages", { ...named(), stages: [] }), ["Add at least one stage, or skip this step for now."]);
  // The window starts with one blank card, which has to be filled in to go on by Next.
  assert.ok(nextProblems("stages", named()).length > 0);
  const stage = emptyStage("Collect");
  stage.process = ["Ask for the notes"];
  stage.outputs[0].artifact = "Notes";
  assert.deepEqual(nextProblems("stages", { ...named(), stages: [stage] }), []);
});

test("skipping leaves that part empty, and makes the agent a Draft", () => {
  const draft = { ...named(), description: "Digests notes." };
  assert.equal(skipStep("agent", draft).description, "");
  assert.deepEqual(skipStep("stages", draft).stages, []);
  const skipped = skipStep("stages", skipStep("agent", draft));
  assert.deepEqual(missingParts(skipped), ["Describe what the agent does and when to use it.", "Add at least one stage."]);
  // What the server gets: an empty description and no stages, which it saves as a Draft.
  const spec = toSpec(skipped);
  assert.equal(spec.description, "");
  assert.deepEqual(spec.stages, []);
});

test("skipping shared files drops the stage inputs that read them", () => {
  const stage = emptyStage("Write");
  stage.inputs = [{ ...emptyInput("3"), file: "voice" }, { ...emptyInput("user"), what: "The notes" }];
  const draft = { ...named(), shared: [{ id: "voice", name: "Brand voice", text: "Plain." }], stages: [stage] };
  const skipped = skipStep("shared", draft);
  assert.deepEqual(skipped.shared, []);
  assert.deepEqual(skipped.stages[0].inputs.map((input) => input.layer), ["user"]);
});

test("Skip for now warns only when it leaves out something written", () => {
  assert.equal(skipDropsWork("agent", named()), false);
  assert.equal(skipDropsWork("agent", { ...named(), description: "x" }), true);
  // The blank starting card isn't work.
  assert.equal(skipDropsWork("stages", named()), false);
  assert.equal(skipDropsWork("stages", { ...named(), stages: [emptyStage("Collect")] }), true);
  assert.equal(skipDropsWork("shared", named()), false);
});

test("the progress shows each step as current, done, skipped or still ahead", async () => {
  const { progress, stepNumber, stepState } = await import("../services/wizard.ts");
  const outcomes = { agent: "done", stages: "skipped" };
  assert.equal(stepState("agent", "shared", outcomes), "done");
  assert.equal(stepState("stages", "shared", outcomes), "skipped");
  assert.equal(stepState("shared", "shared", outcomes), "current");
  assert.equal(stepState("shared", "agent", {}), "upcoming");
  // Going Back keeps what a later step was left as.
  assert.equal(stepState("stages", "agent", outcomes), "skipped");
  assert.equal(stepNumber("stages"), 2);
  assert.equal(progress({}), 0);
  assert.equal(progress(outcomes), 2 / 3);
});
