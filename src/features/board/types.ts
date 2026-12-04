// The shapes /api/board sends (server/src/features/board/service.py).

export type Column = "todo" | "in_progress" | "review" | "done";

export type AssigneeKind = "member" | "agent";

/** Who a card is for. `current` is false for a teammate who has since left the project. */
export type Assignee = { kind: AssigneeKind; id: string; name: string; current: boolean };

/** Someone a card can be given to: one of the project's people or agents. */
export type AssigneeOption = { kind: AssigneeKind; id: string; name: string };

export type Card = {
  id: string;
  title: string;
  notes: string;
  column: Column;
  assignee: Assignee | null;
  created_by: string;
  created_at: number | null;
  updated_at: number | null;
  started_at: number | null;
  completed_at: number | null;
};

export type CardComment = { author: string; body: string; created_at: number | null };

export type CardEvent = { kind: "created" | "moved" | "assigned" | "edited"; author: string; body: string; created_at: number | null };

export type CardDetails = Card & { comments: CardComment[]; history: CardEvent[] };

// `you` is the signed-in account's id, for the "Assigned to me" filter.
export type Board = { columns: Column[]; cards: Card[]; assignees: AssigneeOption[]; you: string };

// `assignee` is an option's key ("member:<id>" or "agent:<id>"), or "" for nobody.
export type CardDraft = { title: string; notes: string; assignee: string; column?: Column };
