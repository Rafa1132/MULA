"""One change at a time per project: the lease a Connect job holds while it may change files.

Mula takes the lease when it hands a turn that may change files to someone's helper, so a second
turn in the same project is refused at once ("Sari is changing the files…") rather than racing
it. The helper's activity renews it; a helper that vanishes lets it expire after LEASE_SECONDS.
Plan only turns change nothing and need no lease.

The lease belongs to one job, not to a person or a chat. So when an older job of the same person
in the same chat ends (or times out in the queue), it can't take away the lease of the job that
is running now. Renewing takes the lease back if it lapsed and nobody else took it meanwhile.
"""
from fastapi import HTTPException

from ...common.database import database

LEASE_SECONDS = 120


def take(project_id: str, account_id: str, job_id: str) -> bool:
    """Takes or extends the project's lease for this job; False while another job holds it."""
    with database() as db:
        row = db.execute(f"""INSERT INTO project_leases (project_id, account_id, job_id, expires_at)
                             VALUES (%s, %s, %s, now() + interval '{LEASE_SECONDS} seconds')
                             ON CONFLICT (project_id) DO UPDATE
                               SET account_id = excluded.account_id, job_id = excluded.job_id, expires_at = excluded.expires_at
                               WHERE project_leases.expires_at < now() OR project_leases.job_id = excluded.job_id
                             RETURNING project_id""", (project_id, account_id, job_id)).fetchone()
    return row is not None


def busy_error(project_id: str) -> HTTPException:
    with database() as db:
        holder = db.execute("""SELECT a.username FROM project_leases l JOIN accounts a ON a.id = l.account_id
                               WHERE l.project_id = %s""", (project_id,)).fetchone()
    name = "Someone"
    if holder is not None:
        name = holder["username"]
    return HTTPException(409, f"{name} is changing this project's files right now. Try again when their reply ends.")


def require_free(project_id: str) -> None:
    """Refuses (409) while any job holds the project. A send checks this before saving anything;
    acquire() still decides, since another send may take the project in between."""
    with database() as db:
        row = db.execute("SELECT 1 FROM project_leases WHERE project_id = %s AND expires_at >= now()", (project_id,)).fetchone()
    if row is not None:
        raise busy_error(project_id)


def acquire(project_id: str, account_id: str, job_id: str) -> None:
    """Takes the project's lease for a new job, or refuses with 409 naming who holds it."""
    if not take(project_id, account_id, job_id):
        raise busy_error(project_id)


def renew(project_id: str, account_id: str, job_id: str) -> bool:
    """Extends this job's lease, or takes it back if it lapsed and is still free."""
    return take(project_id, account_id, job_id)


def holds(project_id: str, job_id: str) -> bool:
    with database() as db:
        row = db.execute("SELECT 1 FROM project_leases WHERE project_id = %s AND job_id = %s AND expires_at >= now()",
                         (project_id, job_id)).fetchone()
    return row is not None


def release(project_id: str, job_id: str) -> None:
    """Frees the project if this job still holds it; another job's lease is never touched."""
    with database() as db:
        db.execute("DELETE FROM project_leases WHERE project_id = %s AND job_id = %s", (project_id, job_id))
