import assert from "node:assert/strict";
import test from "node:test";
import {
  agentName, basicsProblems, emptyDraft, fromSpec, fromStages, emptyInput, emptyStage, moveStage, outputFile, referenceFile, removeStage,
  restoreDraft, showsOverview, slugify, stageFolder, stagePlan, toSpec, wiringProblems,
} from "../services/draft.ts";

/** Two stages: Collect writes notes.md, Write reads it (Layer 4) and a shared voice file (Layer 3). */
function sample() {
  const draft = emptyDraft();
  draft.title = "Weekly Digest";
  draft.description = "Turns notes into a digest.";
  draft.shared = [{ id: "voice", name: "Brand voice", text: "Plain words." }];
  const collect = emptyStage("Collect");
  collect.process = ["Ask for the notes"];
  collect.outputs[0].artifact = "Notes";
  collect.inputs = [{ ...emptyInput("user"), what: "The notes" }];
  const write = emptyStage("Write");
  write.process = ["Write it", "  "];
  write.outputs[0].artifact = "Digest";
  write.inputs = [
    { ...emptyInput("4"), fromStage: collect.id, fromOutput: collect.outputs[0].id },
    { ...emptyInput("3"), file: "voice" },
  ];
  draft.stages = [collect, write];
  return draft;
}

test("names and file names follow the server's rules", () => {
  assert.equal(slugify("Weekly Sales!  Report"), "weekly-sales-report");
  assert.equal(slugify("---"), "");
  assert.equal(agentName({ ...emptyDraft(), title: "Weekly Digest" }), "weekly-digest");
  assert.equal(agentName({ ...emptyDraft(), title: "Weekly Digest", name: "digest" }), "digest");
  assert.equal(outputFile({ id: "o", artifact: "Sales Table", kind: "csv" }, 0), "sales-table.csv");
  assert.equal(outputFile({ id: "o", artifact: "", kind: "md" }, 2), "output-3.md");
  assert.equal(referenceFile({ id: "f", name: "Rules.md", text: "" }, 0), "rules.md");
  assert.equal(stageFolder({ ...emptyStage(), title: "" }, 8), "09-stage");
});

test("a complete draft has nothing to fix and maps to the server's spec", () => {
  const draft = sample();
  assert.deepEqual(basicsProblems(draft), []);
  assert.deepEqual(wiringProblems(draft), []);
  const spec = toSpec(draft);
  assert.equal(spec.name, "weekly-digest");
  assert.deepEqual(spec.shared, [{ file: "brand-voice.md", text: "Plain words." }]);
  assert.deepEqual(spec.stages[1].inputs[0], { layer: "4", what: "", why: "", stage: 0, output: 0 });
  assert.deepEqual(spec.stages[1].inputs[1], { layer: "3", what: "", why: "", source: "shared", file: "brand-voice.md" });
  assert.deepEqual(spec.stages[1].process, ["Write it"]);
  assert.deepEqual(spec.stages[0].outputs, [{ artifact: "Notes", file: "notes.md", format: "Markdown" }]);
});

test("moving a card keeps its inputs and flags one that now reads a later stage", () => {
  const draft = sample();
  const [collect, write] = draft.stages;
  draft.stages = moveStage(draft.stages, 1, 0);
  assert.deepEqual(draft.stages.map((stage) => stage.title), ["Write", "Collect"]);
  // The input still names Collect by id; the page says what to do instead of rewiring it.
  assert.equal(draft.stages[0].inputs[0].fromStage, collect.id);
  const problems = wiringProblems(draft);
  assert.equal(problems.length, 1);
  assert.equal(problems[0].stage, write.id);
  assert.match(problems[0].message, /comes after it/);
  // Moving it back fixes it.
  assert.deepEqual(wiringProblems({ ...draft, stages: moveStage(draft.stages, 0, 1) }), []);
});

test("moving out of range changes nothing", () => {
  const { stages } = sample();
  for (const [from, to] of [[0, 0], [-1, 0], [0, 5], [3, 1]]) assert.equal(moveStage(stages, from, to), stages);
});

test("removing a stage leaves the inputs that read it without a source, to be fixed", () => {
  const draft = sample();
  draft.stages = removeStage(draft.stages, draft.stages[0].id);
  assert.equal(draft.stages.length, 1);
  assert.equal(draft.stages[0].inputs[0].fromStage, "");
  assert.match(wiringProblems(draft)[0].message, /none is chosen/);
});

test("missing basics and duplicate file names are reported before the server is asked", () => {
  const draft = sample();
  draft.title = "";
  draft.name = "Bad Name";
  draft.shared.push({ id: "again", name: "brand voice", text: "" });
  draft.stages[0].outputs.push({ id: "o2", artifact: "notes", kind: "md" });
  const basics = basicsProblems(draft);
  assert.ok(basics.some((problem) => /Give the agent a name/.test(problem)));
  assert.ok(basics.some((problem) => /lowercase/.test(problem)));
  assert.ok(basics.some((problem) => /shared files have the same name/.test(problem)));
  assert.ok(wiringProblems(draft).some((problem) => /same file name/.test(problem.message)));
});

test("a saved draft comes back only when it has the shape the page writes", () => {
  const draft = sample();
  assert.deepEqual(restoreDraft(JSON.stringify(draft)), draft);
  for (const raw of [null, "", "{", "[]", "null", JSON.stringify({ ...draft, stages: "x" }),
    JSON.stringify({ ...draft, stages: [{ ...draft.stages[0], outputs: [{ id: "o", artifact: "a", kind: "exe" }] }] })]) {
    assert.equal(restoreDraft(raw), null, String(raw));
  }
});

/** What the server sends back for a saved agent: every input field filled in, as compose.AgentSpec dumps it. */
function savedSpec(draft) {
  const spec = toSpec(draft);
  return { ...spec, stages: spec.stages.map((stage) => ({ ...stage, inputs: stage.inputs.map((input) => ({
    source: "", file: "", stage: -1, output: -1, ...input })) })) };
}

test("a saved agent becomes a draft that saves the same files", () => {
  const spec = savedSpec(sample());
  const draft = fromSpec(spec);
  assert.ok(draft);
  assert.deepEqual(toSpec(draft), toSpec(sample()));
  assert.deepEqual(wiringProblems(draft), []);
  // Wiring survives as ids, so moving the cards afterwards behaves as in the builder.
  assert.equal(draft.stages[1].inputs[0].fromStage, draft.stages[0].id);
  assert.equal(draft.stages[1].inputs[1].file, draft.shared[0].id);
});

test("a saved agent whose file names the draft would change isn't edited as stages", () => {
  const renamedOutput = savedSpec(sample());
  renamedOutput.stages[0].outputs[0].file = "weekly.md";
  assert.equal(fromSpec(renamedOutput), null);
  const otherFormat = savedSpec(sample());
  otherFormat.stages[0].outputs[0].format = "Markdown list";
  assert.equal(fromSpec(otherFormat), null);
  const longShared = savedSpec(sample());
  longShared.shared[0].file = `${"a".repeat(62)}.md`;
  assert.equal(fromSpec(longShared), null);
});

test("the builder keeps the name new for itself", () => {
  assert.ok(basicsProblems({ ...sample(), name: "new" }).some((problem) => /reserved/.test(problem)));
});

test("any agent's stages are drafted keeping their output names and format text", () => {
  // Like the Catalogue's Sales: "Findings" saved as findings.md with its own Format text.
  const saved = [
    { title: "Collect", summary: "", process: ["Ask"], references: [],
      inputs: [{ layer: "3", what: "", why: "Currency", source: "shared", file: "shop.md", stage: -1, output: -1 }],
      outputs: [{ artifact: "Orders", file: "orders.md", format: "Markdown table, plus a note" }] },
    { title: "Analyse", summary: "Find what sells.", process: ["Total it"], references: [{ file: "rules.md", text: "# Rules" }],
      inputs: [{ layer: "4", what: "", why: "The orders", source: "", file: "", stage: 0, output: 0 }],
      outputs: [{ artifact: "Sales findings", file: "findings.md", format: "Short sections" }] },
  ];
  const draft = fromStages(saved.map((stage, index) => ({ folder: `0${index + 1}-stage`, stage })), [{ file: "shop.md", text: "# Shop" }]);
  assert.ok(draft);
  const stages = toSpec(draft).stages;
  assert.deepEqual(stages[0].outputs, saved[0].outputs);
  assert.deepEqual(stages[1].outputs, saved[1].outputs);
  assert.deepEqual(stages[0].inputs[0], { layer: "3", what: "", why: "Currency", source: "shared", file: "shop.md" });
  assert.deepEqual(stages[1].inputs[0], { layer: "4", what: "", why: "The orders", stage: 0, output: 0 });
  // The shared files keep their text, so the Shared files list edits them as for a new agent.
  assert.deepEqual(toSpec(draft).shared, [{ file: "shop.md", text: "# Shop" }]);
  // Changing the format renames only the extension, and the description gives way to the format's name.
  draft.stages[0].outputs[0].kind = "csv";
  assert.deepEqual(toSpec(draft).stages[0].outputs[0], { artifact: "Orders", file: "orders.csv", format: "CSV table" });
});

test("a stage the cards can't show keeps its place, and the agent's own files can be read by path", () => {
  // Like the Catalogue's Video Editor: references under resources/, and a build stage edited as a file.
  const saved = [
    { folder: "01-intake", stage: { title: "Intake", summary: "", process: ["Ask"], references: [],
      inputs: [{ layer: "3", what: "Section for the platform", why: "Limits", source: "agent", file: "resources/platforms.md", stage: -1, output: -1 }],
      outputs: [{ artifact: "Brief", file: "brief.md", format: "Markdown" }] } },
    { folder: "02-build", stage: null },
    { folder: "03-check", stage: { title: "Check", summary: "", process: ["Check it"], references: [],
      inputs: [{ layer: "4", what: "", why: "The brief", source: "", file: "", stage: 0, output: 0 }],
      outputs: [{ artifact: "Notes", file: "notes.md", format: "Markdown" }] } },
  ];
  const draft = fromStages(saved, [], ["resources/platforms.md", "resources/transitions.md"]);
  assert.ok(draft);
  assert.equal(draft.stages[1].asFile, "stages/02-build/CONTEXT.md");
  assert.deepEqual(wiringProblems(draft), []);
  const stages = toSpec(draft).stages;
  assert.deepEqual(stages[0].inputs[0], { layer: "3", what: "Section for the platform", why: "Limits", source: "agent", file: "resources/platforms.md" });
  assert.deepEqual(stages[2].inputs[0], { layer: "4", what: "", why: "The brief", stage: 0, output: 0 });
  // Choosing another of the agent's files reads it by its path.
  draft.stages[0].inputs[0].file = draft.others[1].id;
  assert.equal(toSpec(draft).stages[0].inputs[0].file, "resources/transitions.md");
});

test("a saved agent's stages save as a plan: kept folders move, new stages have none", () => {
  const saved = [
    { folder: "01-intake", stage: { title: "Intake", summary: "", process: ["Ask"], references: [], inputs: [],
      outputs: [{ artifact: "Brief", file: "brief.md", format: "Markdown" }] } },
    { folder: "02-build", stage: null },
  ];
  const draft = fromStages(saved, []);
  assert.ok(draft);
  // Moving the build stage first: it keeps its name in its new place, and stays a file (no fields).
  draft.stages = moveStage(draft.stages, 1, 0);
  assert.equal(stageFolder(draft.stages[0], 0), "01-build");
  assert.equal(stageFolder(draft.stages[1], 1), "02-intake");
  const added = emptyStage("Review clips");
  added.process = ["Watch"];
  added.outputs[0].artifact = "Notes";
  draft.stages.push(added);
  assert.equal(stageFolder(added, 2), "03-review-clips");
  const plan = stagePlan(draft);
  assert.deepEqual(plan.map((item) => item.folder), ["02-build", "01-intake", ""]);
  assert.equal(plan[0].stage, null);
  assert.equal(plan[1].stage.title, "Intake");
  assert.equal(plan[2].stage.outputs[0].file, "notes.md");
});

test("the routing overview box shows only for an agent that already has an overview", () => {
  const empty = emptyDraft();
  assert.equal(showsOverview(null, empty), false, "a new agent: CONTEXT.md lists the stages by number");
  const withOverview = { ...emptyDraft(), overview: "Run Collect, then Write." };
  assert.equal(showsOverview(withOverview, withOverview), true, "a saved overview can still be edited");
  assert.equal(showsOverview(withOverview, empty), true, "clearing it keeps the box until saved");
  assert.equal(showsOverview(null, withOverview), true, "a restored draft that had one");
  assert.equal(showsOverview({ ...emptyDraft(), overview: "  " }, empty), false);
});

test("the description is the agent's only description: no separate purpose", () => {
  const draft = emptyDraft();
  assert.equal("purpose" in draft, false);
  draft.title = "Weekly Digest";
  draft.description = "Turns notes into a digest.";
  assert.equal("purpose" in toSpec(draft), false, "the server opens AGENTS.md with the description");
  assert.equal(basicsProblems(draft).some((problem) => problem.includes("purpose")), false);
  // A draft kept in this browser before the change still comes back.
  const older = { ...draft, purpose: "Writes the weekly digest." };
  assert.ok(restoreDraft(JSON.stringify(older)));
});
