import json

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..workspaces.access import current_project
from . import service
from .safety import RUN_ID

router = APIRouter(prefix="/api/cli")

STREAM_HEADERS = {"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"}


class NewRun(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    backend: str = Field(min_length=1, max_length=40)
    task: str = Field(min_length=1, max_length=8000)
    # The owner's approval for THIS run to write. Off by default; runs are read-only otherwise.
    allow_write: bool = False

    @field_validator("task")
    @classmethod
    def task_text(cls, value: str) -> str:
        if not value.strip() or "\x00" in value:
            raise ValueError("A task needs readable text.")
        return value


class KillSwitch(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    disabled: bool


def run_id_of(run_id: str) -> str:
    if not RUN_ID.fullmatch(run_id):
        raise HTTPException(404, "That run wasn't found.")
    return run_id


@router.get("/backends")
async def backends(project: dict = Depends(current_project)):
    return await service.backends(project)


@router.post("/runs", status_code=201)
async def start_run(request: NewRun, project: dict = Depends(current_project)):
    return await service.start_run(project, request.backend, request.task, request.allow_write)


@router.get("/runs/{run_id}")
async def run(run_id: str, project: dict = Depends(current_project)):
    return service.run_view(project, run_id_of(run_id))


@router.get("/runs/{run_id}/events")
async def run_events(run_id: str, project: dict = Depends(current_project)):
    run_id = run_id_of(run_id)
    # Check ownership before the response starts, so a wrong id is a clean 404 and not a cut stream.
    service.own_run(project, run_id)

    async def lines():
        async for event in service.events(project, run_id):
            yield json.dumps(event) + "\n"

    return StreamingResponse(lines(), media_type="application/x-ndjson", headers=STREAM_HEADERS)


@router.post("/runs/{run_id}/cancel", status_code=204)
async def cancel_run(run_id: str, project: dict = Depends(current_project)):
    await service.cancel(project, run_id_of(run_id))
    return Response(status_code=204)


@router.put("/killswitch")
async def kill_switch(request: KillSwitch, project: dict = Depends(current_project)):
    return await service.kill_switch(project, request.disabled)
