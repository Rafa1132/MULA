"""A project's teammates: who can open it and what each may do.

Roles (`project_members.role`):
- `owner`: made the project. Adds and removes teammates, sets roles, and everything an editor can.
- `editor`: may let Claude Code change the project (answer Allow / Deny, file-changing modes, Auto).
- `member`: sees the project and its chats, and talks to Claude Code in Plan only mode.

The owner adds a teammate by their Mula username; there are no invite links or emails. Every
function takes the `project` from `access.current_project`, so the caller is already a member.
"""
from fastapi import HTTPException

from ...common.database import database, system_database

ROLES = ("owner", "editor", "member")
# Roles the owner can give. There is one owner per project, the account that made it.
TEAM_ROLES = ("editor", "member")
MAX_USERNAME = 40


def can_change(project: dict) -> bool:
    """Whether this account may let Claude Code change the project."""
    return project["role"] in ("owner", "editor")


def require_owner(project: dict) -> None:
    if project["role"] != "owner":
        raise HTTPException(403, "Only the project owner can manage teammates.")


def require_team_role(role: str) -> None:
    if role not in TEAM_ROLES:
        raise HTTPException(422, "Choose editor or member.")


def public_member(row: dict, viewer_id: str) -> dict:
    # The owner may always use their own OpenRouter credit (features/connect/agents.py).
    allowed = row["role"] == "owner" or bool(row["openrouter_allowed"])
    return {"account_id": row["account_id"], "username": row["username"], "role": row["role"], "you": row["account_id"] == viewer_id,
            "openrouter_allowed": allowed}


def list_members(project: dict) -> list[dict]:
    """The owner first, then editors, then members, each group by username."""
    with database() as db:
        rows = db.execute("""SELECT pm.account_id, a.username, pm.role, pm.openrouter_allowed FROM project_members pm
                             JOIN accounts a ON a.id = pm.account_id
                             WHERE pm.project_id = %s
                             ORDER BY CASE pm.role WHEN 'owner' THEN 0 WHEN 'editor' THEN 1 ELSE 2 END, a.username""",
                          (project["id"],)).fetchall()
    return [public_member(row, project["account_id"]) for row in rows]


def clean_username(username: str) -> str:
    """Usernames are stored lowercased (features/auth), so lookups are too."""
    if not isinstance(username, str):
        raise HTTPException(422, "Type a username.")
    username = username.strip().lower()
    if not username or len(username) > MAX_USERNAME:
        raise HTTPException(422, "Type a username.")
    return username


def add_member(project: dict, username: str, role: str) -> dict:
    require_owner(project)
    require_team_role(role)
    username = clean_username(username)
    # Someone who isn't a teammate yet isn't visible to the owner, so the lookup by username uses the
    # system login; adding them is the owner's own write.
    with system_database() as db:
        account = db.execute("SELECT id, username FROM accounts WHERE username = %s", (username,)).fetchone()
    if account is None:
        raise HTTPException(404, "No Mula account has that username. Ask your teammate to sign up first.")
    with database() as db:
        # ON CONFLICT keeps an existing role (including the owner's) untouched; a row back means it was new.
        added = db.execute("""INSERT INTO project_members (project_id, account_id, role) VALUES (%s, %s, %s)
                              ON CONFLICT (project_id, account_id) DO NOTHING RETURNING account_id""",
                           (project["id"], account["id"], role)).fetchone()
    if added is None:
        raise HTTPException(409, f"{account['username']} is already on this project.")
    return {"account_id": account["id"], "username": account["username"], "role": role, "you": False, "openrouter_allowed": False}


def teammate_row(db, project_id: str, account_id: str) -> dict:
    row = db.execute("""SELECT pm.account_id, a.username, pm.role, pm.openrouter_allowed FROM project_members pm
                        JOIN accounts a ON a.id = pm.account_id
                        WHERE pm.project_id = %s AND pm.account_id = %s""", (project_id, account_id)).fetchone()
    if row is None:
        raise HTTPException(404, "That teammate isn't on this project.")
    return row


def change_role(project: dict, account_id: str, role: str) -> dict:
    require_owner(project)
    require_team_role(role)
    with database() as db:
        row = teammate_row(db, project["id"], account_id)
        if row["role"] == "owner":
            # Covers the owner's own row too: a project always keeps its owner.
            raise HTTPException(409, "The owner's role can't be changed.")
        db.execute("UPDATE project_members SET role = %s WHERE project_id = %s AND account_id = %s", (role, project["id"], account_id))
    return {**public_member(row, project["account_id"]), "role": role}


def set_openrouter(project: dict, account_id: str, allowed: bool) -> dict:
    """The owner lets a teammate use (or stops them using) the owner's OpenRouter credit, which pays
    for the OpenRouter coding agent's answers. Takes effect on the teammate's next send."""
    require_owner(project)
    with database() as db:
        row = teammate_row(db, project["id"], account_id)
        if row["role"] == "owner":
            raise HTTPException(409, "The owner can always use their own OpenRouter credit.")
        db.execute("UPDATE project_members SET openrouter_allowed = %s WHERE project_id = %s AND account_id = %s",
                   (allowed, project["id"], account_id))
    return public_member({**row, "openrouter_allowed": allowed}, project["account_id"])


def remove_member(project: dict, account_id: str) -> None:
    """The owner removes a teammate, or a teammate leaves. Access ends with the next request, since
    every project request checks membership (`access.current_project`)."""
    leaving = account_id == project["account_id"]
    if not leaving:
        require_owner(project)
    with database() as db:
        row = teammate_row(db, project["id"], account_id)
        if row["role"] == "owner":
            raise HTTPException(409, "The owner can't leave or be removed from their own project.")
        db.execute("DELETE FROM project_members WHERE project_id = %s AND account_id = %s", (project["id"], account_id))
