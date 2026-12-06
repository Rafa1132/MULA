import assert from "node:assert/strict";
import test from "node:test";
import { SECTORS, nextSector, sectorFromHash } from "../services/sectors.ts";
import { basicsProblems, emptyDraft, sharedProblems } from "../services/draft.ts";

test("the configuration has four sectors, in order", () => {
  assert.deepEqual(SECTORS.map((sector) => sector.id), ["agent", "stages", "shared", "deployment"]);
});

test("a sector comes from the URL's hash, else the first", () => {
  assert.equal(sectorFromHash("#stages"), "stages");
  assert.equal(sectorFromHash("deployment"), "deployment");
  assert.equal(sectorFromHash(""), "agent");
  assert.equal(sectorFromHash("#nope"), "agent");
});

test("arrow keys move between sectors and wrap around", () => {
  assert.equal(nextSector("agent", 1), "stages");
  assert.equal(nextSector("deployment", 1), "agent");
  assert.equal(nextSector("agent", -1), "deployment");
});

test("shared file problems are their own, and still block saving", () => {
  const draft = emptyDraft();
  assert.deepEqual(sharedProblems(draft), []);
  draft.shared = [{ id: "a", name: "voice", text: "" }, { id: "b", name: "voice", text: "" }];
  assert.equal(sharedProblems(draft).length, 1);
  assert.ok(basicsProblems(draft).includes(sharedProblems(draft)[0]));
});
