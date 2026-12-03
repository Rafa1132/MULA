# Board (Mula's own kanban)

Each project has a Board: a plain kanban stored in Mula's PostgreSQL database (migration
`0017_board`). It doesn't use the Mula runtime (Hermes) at all. Until 2026-12-03 the Board was the
runtime's `hermes kanban`; that version had no cards worth keeping, so nothing was copied over.

## The rule: the Board only tracks work

Each card says **who is supposed to work on it**: one of the project's people (owner, editors,
members) or one of its agents (Operator, Forecasting), or nobody yet. That's tracking only. Moving,
assigning or commenting never starts an agent or any other work. An agent loop that works on cards
may come later; it would be a separate feature that reads this Board.

## Tables

| Table | What |
|---|---|
| `board_cards` | One row per card: `project_id`, title, notes, `status` (the column), the assignee (`assignee_account_id` *or* `assignee_agent`, never both), `created_by`, and `created_at`, `updated_at`, `started_at` (first time it left To do), `completed_at` (only while Done) and `archived_at`. |
| `board_activity` | Each card's comments and history (`created`, `moved`, `assigned`, `edited`), oldest first. At most 500 per card. |

A project holds at most 1,000 open (not archived) cards. Archiving hides a card and keeps its row. A
teammate who leaves the project stays named on their cards (`current: false`), and the page shows
that they left. They can't be given new cards.

## Columns

`todo` (To do) → `in_progress` (In progress) → `review` (Review) → `done` (Done). A card can move to
any column. It can also be created straight into one (`column` on create).

## API (`routes.py`, every route scoped to the `X-Mula-Project` project)

| Method | Path | Body | Does |
|---|---|---|---|
| GET | `/api/board` | | `{columns, cards, assignees, you}`. `assignees` are the people, then the agents, a card can be for. `you` is the caller's account id, for "Assigned to me". |
| POST | `/api/board/cards` | `{title, notes?, assignee?: {kind: "member"\|"agent", id} \| null, column?}` | A new card, in To do by default. |
| GET | `/api/board/cards/{id}` | | The card with `comments` and `history`. |
| PATCH | `/api/board/cards/{id}` | any of `{title, notes, column, assignee}` | `assignee: null` clears it. Leaving `assignee` out keeps it. |
| POST | `/api/board/cards/{id}/comments` | `{text}` | |
| POST | `/api/board/cards/{id}/archive` | | 204 |

Every project member may use the Board. Card ids are `t_` + 16 hex characters. A card from another
project answers 404, the same as one that doesn't exist.

## From chat

Mula's own MCP tools in `features/agents/tools.py`: `board_list` and `board_comment` for both agents,
and `board_add_card` for the Operator. `board_add_card` takes the assignee as an agent id or a
teammate's username. No tool moves, reassigns or archives a card.

## Tests

`tests/test_board.py`: the API against a throwaway PostgreSQL schema (`tests/support`), plus the chat
tools. No runtime or model is involved.
