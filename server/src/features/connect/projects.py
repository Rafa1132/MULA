"""The owner's switch: whether a project's Claude Code turns run on each sender's own computer."""
from ...common.database import database


def connect_enabled(project_id: str) -> bool:
    with database() as db:
        row = db.execute("SELECT connect_enabled FROM projects WHERE id = %s", (project_id,)).fetchone()
    return row is not None and row["connect_enabled"]


def set_connect(project_id: str, enabled: bool) -> None:
    with database() as db:
        db.execute("UPDATE projects SET connect_enabled = %s WHERE id = %s", (enabled, project_id))
