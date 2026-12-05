import assert from "node:assert/strict";
import test from "node:test";
import { EXPLORER_WIDTH, clampExplorerWidth, restoreExplorerWidth } from "../services/layout.ts";

test("the explorer's width stays within limits and leaves the editor room", () => {
  assert.equal(clampExplorerWidth(300.4, 1600), 300);
  assert.equal(clampExplorerWidth(50, 1600), EXPLORER_WIDTH.min);
  assert.equal(clampExplorerWidth(2000, 1600), EXPLORER_WIDTH.max);
  // A narrow window: the editor keeps 320px, but the explorer never goes under its minimum.
  assert.equal(clampExplorerWidth(500, 800), 480);
  assert.equal(clampExplorerWidth(500, 400), EXPLORER_WIDTH.min);
  assert.equal(clampExplorerWidth(Number.NaN, 1600), EXPLORER_WIDTH.initial);
});

test("a remembered width is restored only when it reads as one", () => {
  assert.equal(restoreExplorerWidth("340", 1600), 340);
  assert.equal(restoreExplorerWidth(null, 1600), EXPLORER_WIDTH.initial);
  for (const stored of ["", "wide", "-200", "1e3", "99999"]) {
    assert.equal(restoreExplorerWidth(stored, 1600), EXPLORER_WIDTH.initial, stored);
  }
  // Remembered on a wide screen, opened on a narrow one.
  assert.equal(restoreExplorerWidth("540", 700), 380);
});
