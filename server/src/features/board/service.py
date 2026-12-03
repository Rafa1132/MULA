"""The project's Board: a plain kanban stored in Mula's own database, one board per project.

Cards sit in one of four columns (`status`): todo, in_progress, review, done. Each card tracks who is
supposed to work on it: a teammate or one of the project's agents, or nobody yet. That is tracking
only: moving or assigning a card never starts any work. Every change is recorded in the card's
history (`board_activity`), next to its comments.

Every function takes the `project` from `workspaces.access.current_project` (or
`project_for_tools`), so the caller is already a member, and every query names that project, so a
card id from another project is simply "not found".
"""

from datetime import datetime
import re
import secrets

from fastapi import HTTPException

from ...common.agent_catalog import CATALOG
from ...common.database import database

COLUMNS = ("todo", "in_progress", "review", "done")
COLUMN_LABELS = {"todo": "To do", "in_progress": "In progress", "review": "Review", "done": "Done"}
# Card ids look like t_3f9c0a1b2d4e5f60. Checked before any query.
CARD_ID = re.compile(r"t_[0-9a-f]{8,32}")
# Bounds so one project can't grow without limit; far above what a person tracks by hand.
MAX_OPEN_CARDS = 1000
MAX_ACTIVITY = 500

# Agents a card can be assigned to. Template agents (today only Customer Service, which talks to
# customers on a channel) aren't Board workers.
BOARD_AGENTS = [agent_id for agent_id, agent in CATALOG.items() if not agent["template"]]

CARD_FIELDS = """c.id, c.title, c.notes, c.status, c.assignee_account_id, c.assignee_agent, c.created_by,
                 c.created_at, c.updated_at, c.started_at, c.completed_at,
                 a.username AS assignee_username, pm.account_id IS NOT NULL AS assignee_is_member"""
CARD_JOINS = """LEFT JOIN accounts a ON a.id = c.assignee_account_id
                LEFT JOIN project_members pm ON pm.project_id = c.project_id AND pm.account_id = c.assignee_account_id"""


def require_card_id(card_id: str) -> str:
    if not isinstance(card_id, str) or not CARD_ID.fullmatch(card_id):
        raise HTTPException(404, "That card isn't on this board.")
    return card_id


def require_column(status: str) -> str:
    if status not in COLUMNS:
        raise HTTPException(422, "Choose To do, In progress, Review or Done.")
    return status


def seconds(moment: datetime | None) -> float | None:
    """Times go to the page as Unix seconds, like the rest of the Board's API always did."""
    if moment is None:
        return None
    return moment.timestamp()


def public_assignee(row: dict) -> dict | None:
    """Who the card is for. `current` is false for a teammate who has since left the project: the
    card still says who it was given to, and the page shows that they left."""
    if row["assignee_agent"] is not None:
        agent_id = row["assignee_agent"]
        name = agent_id
        if agent_id in CATALOG:
            name = CATALOG[agent_id]["name"]
        return {"kind": "agent", "id": agent_id, "name": name, "current": agent_id in BOARD_AGENTS}
    if row["assignee_account_id"] is not None:
        return {"kind": "member", "id": row["assignee_account_id"], "name": row["assignee_username"] or "a former teammate",
                "current": bool(row["assignee_is_member"])}
    return None


def public_card(row: dict) -> dict:
    return {
        "id": row["id"],
        "title": row["title"],
        "notes": row["notes"],
        "column": row["status"],
        "assignee": public_assignee(row),
        "created_by": row["created_by"],
        "created_at": seconds(row["created_at"]),
        "updated_at": seconds(row["updated_at"]),
        "started_at": seconds(row["started_at"]),
        "completed_at": seconds(row["completed_at"]),
    }


def assignee_options(db, project_id: str) -> list[dict]:
    """Everyone a card can be given to: the project's people (owner first), then its agents."""
    rows = db.execute("""SELECT pm.account_id, a.username FROM project_members pm JOIN accounts a ON a.id = pm.account_id
                         WHERE pm.project_id = %s
                         ORDER BY CASE pm.role WHEN 'owner' THEN 0 WHEN 'editor' THEN 1 ELSE 2 END, a.username""",
                      (project_id,)).fetchall()
    people = [{"kind": "member", "id": row["account_id"], "name": row["username"]} for row in rows]
    agents = [{"kind": "agent", "id": agent_id, "name": CATALOG[agent_id]["name"]}
              for agent_id in sorted(BOARD_AGENTS, key=lambda agent_id: CATALOG[agent_id]["order"])]
    return people + agents


def resolve_assignee(db, project_id: str, assignee: dict | None) -> tuple[str | None, str | None, str]:
    """(account id, agent id, display name) for a chosen assignee, or a 422 when it isn't one of
    this project's people or agents. `None` means nobody."""
    if assignee is None:
        return None, None, "nobody"
    if assignee["kind"] == "agent":
        if assignee["id"] not in BOARD_AGENTS:
            raise HTTPException(422, "Choose one of the project's teammates or agents, or nobody.")
        return None, assignee["id"], CATALOG[assignee["id"]]["name"]
    row = db.execute("""SELECT a.username FROM project_members pm JOIN accounts a ON a.id = pm.account_id
                        WHERE pm.project_id = %s AND pm.account_id = %s""", (project_id, assignee["id"])).fetchone()
    if row is None:
        raise HTTPException(422, "Choose one of the project's teammates or agents, or nobody.")
    return assignee["id"], None, row["username"]


def record(db, card_id: str, kind: str, author: str, body: str = "") -> None:
    db.execute("INSERT INTO board_activity (card_id, kind, author, body) VALUES (%s, %s, %s, %s)", (card_id, kind, author, body))


def locked_card(db, project: dict, card_id: str) -> dict:
    """The card's row, locked for this transaction so two changes at once apply one after the other."""
    require_card_id(card_id)
    row = db.execute("""SELECT id, status, assignee_account_id, assignee_agent FROM board_cards
                        WHERE id = %s AND project_id = %s AND archived_at IS NULL FOR UPDATE""",
                     (card_id, project["id"])).fetchone()
    if row is None:
        raise HTTPException(404, "That card isn't on this board.")
    return row


def board(project: dict) -> dict:
    """Every open card, newest first (the page groups them into columns), and who cards can go to."""
    with database() as db:
        rows = db.execute(f"""SELECT {CARD_FIELDS} FROM board_cards c {CARD_JOINS}
                              WHERE c.project_id = %s AND c.archived_at IS NULL
                              ORDER BY c.created_at DESC, c.id""", (project["id"],)).fetchall()
        options = assignee_options(db, project["id"])
    return {"columns": list(COLUMNS), "cards": [public_card(row) for row in rows], "assignees": options,
            "you": project["account_id"]}


def details(project: dict, card_id: str) -> dict:
    """One card with its comments and its history (who created, moved, assigned or edited it)."""
    require_card_id(card_id)
    with database() as db:
        row = db.execute(f"""SELECT {CARD_FIELDS} FROM board_cards c {CARD_JOINS}
                             WHERE c.id = %s AND c.project_id = %s AND c.archived_at IS NULL""",
                         (card_id, project["id"])).fetchone()
        if row is None:
            raise HTTPException(404, "That card isn't on this board.")
        activity = db.execute("SELECT kind, author, body, created_at FROM board_activity WHERE card_id = %s ORDER BY id",
                              (card_id,)).fetchall()
    card = public_card(row)
    card["comments"] = [{"author": entry["author"], "body": entry["body"], "created_at": seconds(entry["created_at"])}
                        for entry in activity if entry["kind"] == "comment"]
    card["history"] = [{"kind": entry["kind"], "author": entry["author"], "body": entry["body"], "created_at": seconds(entry["created_at"])}
                       for entry in activity if entry["kind"] != "comment"]
    return card


def create(project: dict, title: str, notes: str, assignee: dict | None, created_by: str, status: str = "todo") -> dict:
    """A new card in the chosen column (To do by default), for the chosen person or agent."""
    require_column(status)
    card_id = "t_" + secrets.token_hex(8)
    with database() as db:
        open_cards = db.execute("SELECT count(*) AS n FROM board_cards WHERE project_id = %s AND archived_at IS NULL",
                                (project["id"],)).fetchone()["n"]
        if open_cards >= MAX_OPEN_CARDS:
            raise HTTPException(409, f"The Board holds at most {MAX_OPEN_CARDS} cards. Archive finished ones first.")
        account_id, agent_id, assignee_name = resolve_assignee(db, project["id"], assignee)
        db.execute("""INSERT INTO board_cards (id, project_id, title, notes, status, assignee_account_id, assignee_agent, created_by,
                                               started_at, completed_at)
                      VALUES (%s, %s, %s, %s, %s, %s, %s, %s,
                              CASE WHEN %s IN ('in_progress', 'review', 'done') THEN now() END,
                              CASE WHEN %s = 'done' THEN now() END)""",
                   (card_id, project["id"], title, notes, status, account_id, agent_id, created_by, status, status))
        body = f"Created in {COLUMN_LABELS[status]}"
        if assignee is not None:
            body += f" for {assignee_name}"
        record(db, card_id, "created", created_by, body + ".")
    return details(project, card_id)


def update(project: dict, card_id: str, author: str, title: str | None = None, notes: str | None = None,
           status: str | None = None, assignee: dict | None = None, change_assignee: bool = False) -> dict:
    """Change any of a card's title, notes, column or assignee; each change goes into its history."""
    if status is not None:
        require_column(status)
    with database() as db:
        current = locked_card(db, project, card_id)
        edited = []
        if title is not None:
            db.execute("UPDATE board_cards SET title = %s WHERE id = %s", (title, card_id))
            edited.append("title")
        if notes is not None:
            db.execute("UPDATE board_cards SET notes = %s WHERE id = %s", (notes, card_id))
            edited.append("notes")
        if edited:
            record(db, card_id, "edited", author, "Edited the " + " and ".join(edited) + ".")
        if status is not None and status != current["status"]:
            # started_at is the first time work began; completed_at only holds while the card is Done.
            db.execute("""UPDATE board_cards SET status = %s,
                              started_at = COALESCE(started_at, CASE WHEN %s IN ('in_progress', 'review', 'done') THEN now() END),
                              completed_at = CASE WHEN %s = 'done' THEN now() END
                          WHERE id = %s""", (status, status, status, card_id))
            record(db, card_id, "moved", author, f"Moved from {COLUMN_LABELS[current['status']]} to {COLUMN_LABELS[status]}.")
        if change_assignee:
            account_id, agent_id, assignee_name = resolve_assignee(db, project["id"], assignee)
            if (account_id, agent_id) != (current["assignee_account_id"], current["assignee_agent"]):
                db.execute("UPDATE board_cards SET assignee_account_id = %s, assignee_agent = %s WHERE id = %s",
                           (account_id, agent_id, card_id))
                body = f"Assigned to {assignee_name}."
                if assignee is None:
                    body = "Unassigned."
                record(db, card_id, "assigned", author, body)
        db.execute("UPDATE board_cards SET updated_at = now() WHERE id = %s", (card_id,))
    return details(project, card_id)


def comment(project: dict, card_id: str, author: str, text: str) -> dict:
    with database() as db:
        locked_card(db, project, card_id)
        count = db.execute("SELECT count(*) AS n FROM board_activity WHERE card_id = %s", (card_id,)).fetchone()["n"]
        if count >= MAX_ACTIVITY:
            raise HTTPException(409, "This card's thread is full. Start a new card to continue.")
        record(db, card_id, "comment", author, text)
        db.execute("UPDATE board_cards SET updated_at = now() WHERE id = %s", (card_id,))
    return details(project, card_id)


def archive(project: dict, card_id: str) -> None:
    """Hide the card from the Board. It stays in the database with its history."""
    with database() as db:
        locked_card(db, project, card_id)
        db.execute("UPDATE board_cards SET archived_at = now(), updated_at = now() WHERE id = %s", (card_id,))


def project_for_tools(project_id: str) -> dict:
    """The project a tool ticket names, in the shape the routes' current_project gives. Tools act
    as the agent, not as a person, so there is no account."""
    with database() as db:
        row = db.execute("SELECT id, name FROM projects WHERE id = %s AND archived_at IS NULL", (project_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "This project was not found.")
    return {"id": str(row["id"]), "name": row["name"] or "", "display_name": row["name"] or "", "account_id": None}


def assignee_from_text(project: dict, text: str | None) -> dict | None:
    """What a chat tool names as the assignee: an agent id, a teammate's username, or nothing."""
    if text is None or not text.strip():
        return None
    name = text.strip().lower()
    if name in BOARD_AGENTS:
        return {"kind": "agent", "id": name}
    with database() as db:
        row = db.execute("""SELECT pm.account_id FROM project_members pm JOIN accounts a ON a.id = pm.account_id
                            WHERE pm.project_id = %s AND a.username = %s""", (project["id"], name)).fetchone()
    if row is None:
        raise HTTPException(422, "Assign the card to one of the project's agents (by id) or teammates (by username), or nobody.")
    return {"kind": "member", "id": row["account_id"]}
