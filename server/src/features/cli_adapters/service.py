"""Project-scoped glue between the HTTP routes and the adapters: which folder a project's runs live
in, who may approve writes, and how an AdapterError becomes an answer."""

from pathlib import Path
from uuid import UUID

from fastapi import HTTPException

from ..memory.store import DATA_DIR
from . import registry
from .adapter import RUNS, RunOptions, read_record
from .safety import AdapterError, approve_write, is_disabled, run_folder

# Which HTTP status each refusal gets. Anything not listed is a 400.
STATUS = {
    "disabled": 423, "approval_required": 403, "not_installed": 409, "not_runnable": 409,
    "write_unsupported": 409, "unknown_backend": 404, "unknown_run": 404, "not_finished": 409,
    "bad_task": 422, "bad_workdir": 422, "bad_write_dir": 422, "bad_run_id": 404,
}


def refuse(error: AdapterError) -> HTTPException:
    return HTTPException(STATUS.get(error.code, 400), error.message)


def workspace_folder(project_id: str) -> Path:
    """workspaces/<project id>/, created owner-only. Its runs/ folder holds every run."""
    identity = str(UUID(project_id))
    root = DATA_DIR / "workspaces"
    folder = root / identity
    for directory in (root, folder):
        if directory.is_symlink():
            raise HTTPException(409, "Workspace directories must not be symbolic links.")
        directory.mkdir(mode=0o700, exist_ok=True)
    return folder.resolve()


def require_owner(project: dict) -> None:
    if project["role"] != "owner":
        raise HTTPException(403, "Only the project owner can do that.")


async def backends(project: dict) -> dict:
    workspace = workspace_folder(project["id"])
    statuses = [await adapter.status() for adapter in registry.ADAPTERS.values() if not adapter.backend.internal]
    return {"backends": statuses, "disabled": is_disabled(workspace)}


async def start_run(project: dict, backend: str, task: str, allow_write: bool) -> dict:
    workspace = workspace_folder(project["id"])
    options = RunOptions()
    if allow_write:
        # The toggle is the owner's approval for this one run; only an owner may flip it.
        require_owner(project)
        options = RunOptions(write=True, approval=approve_write(project["username"]))
    try:
        run_id = await registry.get_adapter(backend).start(task, workspace, options)
    except AdapterError as error:
        raise refuse(error) from error
    return {"runId": run_id}


def own_run(project: dict, run_id: str):
    """The live run, if it belongs to this project. Another project's run is simply not found."""
    run = RUNS.get(run_id)
    if run is None or run.workspace != workspace_folder(project["id"]):
        raise HTTPException(404, "That run wasn't found.")
    return run


async def events(project: dict, run_id: str):
    run = own_run(project, run_id)
    async for event in registry.ADAPTERS[run.backend].stream(run_id):
        yield event


async def cancel(project: dict, run_id: str) -> None:
    run = own_run(project, run_id)
    try:
        await registry.ADAPTERS[run.backend].cancel(run_id)
    except AdapterError as error:
        raise refuse(error) from error


def run_view(project: dict, run_id: str) -> dict:
    """Status, final message, artifacts and the run folder. Falls back to run.json on disk for a run
    this server process no longer remembers (it restarted)."""
    workspace = workspace_folder(project["id"])
    live = RUNS.get(run_id)
    if live is not None and live.workspace == workspace:
        view = {"runId": run_id, "backend": live.backend, "status": live.status, "exitCode": live.exit_code,
                "finalMessage": live.final_message, "artifacts": list(live.artifacts), "write": live.write,
                "folder": str(live.folder)}
        return view
    try:
        record = read_record(workspace, run_id)
        folder = run_folder(workspace, run_id)
    except AdapterError as error:
        raise refuse(error) from error
    if record is None:
        raise HTTPException(404, "That run wasn't found.")
    return {"runId": run_id, "backend": record.get("backend"), "status": record.get("status"),
            "exitCode": record.get("exit_code"), "finalMessage": record.get("final_message", ""),
            "artifacts": record.get("artifacts", []), "write": record.get("write", False), "folder": str(folder)}


async def kill_switch(project: dict, disabled: bool) -> dict:
    require_owner(project)
    workspace = workspace_folder(project["id"])
    cancelled = 0
    if disabled:
        cancelled = await registry.switch_off(workspace)
    else:
        registry.switch_on(workspace)
    return {"disabled": disabled, "cancelled": cancelled}
