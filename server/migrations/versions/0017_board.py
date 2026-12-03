"""The Board as Mula's own kanban, in PostgreSQL instead of the runtime's `hermes kanban`.

Revision ID: 0017_board
Revises: 0016_linked_agents
Create Date: 2026-12-03

- `board_cards`: one row per card. `status` is the column it sits in. A card tracks who is supposed
  to work on it: a teammate (`assignee_account_id`) or one of the project's agents
  (`assignee_agent`), never both. Tracking only: nothing runs when a card moves.
- `board_activity`: each card's history, oldest first: comments, and who created, moved, assigned
  or edited it. Kept with the card (deleted with it); archiving a card only hides it.

Nothing is copied from the runtime's kanban: Mula never wrote cards anywhere else, and the old
boards were created empty on first visit.
"""
from alembic import op

revision = "0017_board"
down_revision = "0016_linked_agents"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE board_cards (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'todo' CHECK (status IN ('todo', 'in_progress', 'review', 'done')),
            assignee_account_id TEXT REFERENCES accounts(id) ON DELETE SET NULL,
            assignee_agent TEXT,
            created_by TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            started_at TIMESTAMPTZ,
            completed_at TIMESTAMPTZ,
            archived_at TIMESTAMPTZ,
            CHECK (assignee_account_id IS NULL OR assignee_agent IS NULL)
        )
    """)
    op.execute("CREATE INDEX board_cards_project ON board_cards(project_id, created_at) WHERE archived_at IS NULL")
    op.execute("""
        CREATE TABLE board_activity (
            id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            card_id TEXT NOT NULL REFERENCES board_cards(id) ON DELETE CASCADE,
            kind TEXT NOT NULL CHECK (kind IN ('comment', 'created', 'moved', 'assigned', 'edited')),
            author TEXT NOT NULL,
            body TEXT NOT NULL DEFAULT '',
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX board_activity_card ON board_activity(card_id, id)")


def downgrade() -> None:
    op.execute("DROP TABLE board_activity")
    op.execute("DROP TABLE board_cards")
