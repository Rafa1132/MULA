import test from "node:test";
import assert from "node:assert/strict";

test("gate check: deliberate failure", () => {
  assert.equal(1, 2);
});
