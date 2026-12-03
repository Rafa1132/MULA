// Pure Board logic: grouping cards into columns, labels, who a card is for, and where it can move.
// Kept free of React and fetch so it is unit tested (tests/columns.test.mjs).
import type { Assignee, AssigneeOption, Card, Column } from "../types.ts";

export const COLUMN_ORDER: Column[] = ["todo", "in_progress", "review", "done"];

export const COLUMN_LABELS: Record<Column, string> = {
  todo: "To do",
  in_progress: "In progress",
  review: "Review",
  done: "Done",
};

export const COLUMN_EMPTY: Record<Column, string> = {
  todo: "Add a card and say who should work on it.",
  in_progress: "Nothing is being worked on.",
  review: "Nothing is waiting for review.",
  done: "Finished cards appear here.",
};

export type ColumnGroup = { column: Column; label: string; cards: Card[] };

/** Every column in board order, each with its cards in the order the server sent them (newest first). */
export function groupByColumn(cards: Card[]): ColumnGroup[] {
  return COLUMN_ORDER.map((column) => ({
    column,
    label: COLUMN_LABELS[column],
    cards: cards.filter((card) => card.column === column),
  }));
}

/** The select value for an assignee: "member:<id>", "agent:<id>", or "" for nobody. */
export function assigneeKey(assignee: Assignee | AssigneeOption | null): string {
  if (assignee === null) return "";
  return `${assignee.kind}:${assignee.id}`;
}

/** The API's assignee for a select value, or null for nobody. Anything malformed is nobody. */
export function assigneeFromKey(key: string): { kind: "member" | "agent"; id: string } | null {
  const split = key.indexOf(":");
  if (split < 1) return null;
  const kind = key.slice(0, split);
  const id = key.slice(split + 1);
  if ((kind !== "member" && kind !== "agent") || id === "") return null;
  return { kind, id };
}

/** "Ana", "Forecasting (agent)", "Ana (left the project)" or "Nobody yet". */
export function assigneeLabel(assignee: Assignee | null): string {
  if (assignee === null) return "Nobody yet";
  if (assignee.kind === "agent") return `${assignee.name} (agent)`;
  if (!assignee.current) return `${assignee.name} (left the project)`;
  return assignee.name;
}

/** Whether the card is for the signed-in person. */
export function isAssignedTo(card: Card, accountId: string): boolean {
  return card.assignee !== null && card.assignee.kind === "member" && card.assignee.id === accountId;
}

/** The columns a card can move to from where it is: every other one, in board order. */
export function moveTargets(card: Card): Column[] {
  return COLUMN_ORDER.filter((column) => column !== card.column);
}

/** A runtime timestamp (seconds) as a short local date and time, or "". */
export function formatTime(seconds: number | null): string {
  if (seconds === null || !Number.isFinite(seconds)) return "";
  return new Date(seconds * 1000).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}
