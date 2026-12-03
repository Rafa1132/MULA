import assert from "node:assert/strict";
import test from "node:test";
import { assigneeFromKey, assigneeKey, assigneeLabel, COLUMN_ORDER, formatTime, groupByColumn, isAssignedTo, moveTargets } from "../services/columns.ts";

const ANA = "6d5c2141-efd5-40d9-8327-8f4dd8a1736f";

function card(overrides = {}) {
  return { id: "t_a0000001", title: "Restock rice", notes: "", column: "todo", assignee: null, created_by: "owner",
    created_at: 1_800_000_000, updated_at: 1_800_000_000, started_at: null, completed_at: null, ...overrides };
}

test("every column is shown in board order, even when empty, keeping the server's card order", () => {
  const cards = [card({ id: "t_a0000003", column: "done" }), card({ id: "t_a0000002" }), card({ id: "t_a0000001" })];
  const groups = groupByColumn(cards);
  assert.deepEqual(groups.map((group) => group.column), COLUMN_ORDER);
  assert.deepEqual(groups.map((group) => group.label), ["To do", "In progress", "Review", "Done"]);
  assert.deepEqual(groups[0].cards.map((item) => item.id), ["t_a0000002", "t_a0000001"]);
  assert.equal(groups[1].cards.length, 0);
});

test("a card can move to every column except the one it is in", () => {
  assert.deepEqual(moveTargets(card()), ["in_progress", "review", "done"]);
  assert.deepEqual(moveTargets(card({ column: "review" })), ["todo", "in_progress", "done"]);
});

test("assignee keys round-trip, and anything malformed means nobody", () => {
  assert.equal(assigneeKey(null), "");
  assert.equal(assigneeKey({ kind: "member", id: ANA, name: "ana" }), `member:${ANA}`);
  assert.deepEqual(assigneeFromKey(`member:${ANA}`), { kind: "member", id: ANA });
  assert.deepEqual(assigneeFromKey("agent:forecasting"), { kind: "agent", id: "forecasting" });
  for (const bad of ["", "agent:", ":x", "robot:x", "forecasting"]) assert.equal(assigneeFromKey(bad), null, bad);
});

test("labels say who a card is for, including agents and teammates who left", () => {
  assert.equal(assigneeLabel(null), "Nobody yet");
  assert.equal(assigneeLabel({ kind: "member", id: ANA, name: "ana", current: true }), "ana");
  assert.equal(assigneeLabel({ kind: "member", id: ANA, name: "ana", current: false }), "ana (left the project)");
  assert.equal(assigneeLabel({ kind: "agent", id: "forecasting", name: "Forecasting", current: true }), "Forecasting (agent)");
});

test("Assigned to me matches only cards for the signed-in person", () => {
  assert.equal(isAssignedTo(card({ assignee: { kind: "member", id: ANA, name: "ana", current: true } }), ANA), true);
  assert.equal(isAssignedTo(card({ assignee: { kind: "agent", id: ANA, name: "x", current: true } }), ANA), false);
  assert.equal(isAssignedTo(card(), ANA), false);
});

test("missing times format as nothing", () => {
  assert.equal(formatTime(null), "");
  assert.notEqual(formatTime(1_800_000_000), "");
});
