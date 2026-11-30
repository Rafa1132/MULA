import assert from "node:assert/strict";
import test from "node:test";
import { DRAG_DISTANCE, isToggleShortcut, shouldToggleAfterDrag } from "../services/sidebar.ts";

function key(overrides) {
  return { key: "b", metaKey: false, ctrlKey: false, altKey: false, shiftKey: false, target: null, ...overrides };
}

test("⌘B and Ctrl+B toggle the sidebar; other keys and rich-text fields don't", () => {
  assert.ok(isToggleShortcut(key({ metaKey: true })));
  assert.ok(isToggleShortcut(key({ ctrlKey: true })));
  assert.ok(isToggleShortcut(key({ key: "B", metaKey: true })), "Caps Lock still works");
  assert.ok(!isToggleShortcut(key({})), "a plain b is typing");
  assert.ok(!isToggleShortcut(key({ metaKey: true, shiftKey: true })));
  assert.ok(!isToggleShortcut(key({ ctrlKey: true, altKey: true })));
  assert.ok(!isToggleShortcut(key({ key: "n", metaKey: true })));
  assert.ok(!isToggleShortcut(key({ metaKey: true, target: { isContentEditable: true } })), "B means bold there");
});

test("a drag far enough to the left hides it and to the right brings it back; a slip does nothing", () => {
  assert.ok(shouldToggleAfterDrag(false, -DRAG_DISTANCE));
  assert.ok(!shouldToggleAfterDrag(false, -DRAG_DISTANCE + 1));
  assert.ok(!shouldToggleAfterDrag(false, 200), "dragging a shown sidebar right does nothing");
  assert.ok(shouldToggleAfterDrag(true, DRAG_DISTANCE));
  assert.ok(!shouldToggleAfterDrag(true, -200));
});
