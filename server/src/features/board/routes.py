from typing import Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..workspaces.access import current_project
from . import service

router = APIRouter(prefix="/api/board")

Column = Literal["todo", "in_progress", "review", "done"]


def readable(value: str, label: str) -> str:
    value = value.strip()
    if not value or "\x00" in value:
        raise ValueError(f"{label} needs readable text.")
    return value


def readable_notes(value: str) -> str:
    if "\x00" in value:
        raise ValueError("Notes need readable text.")
    return value.strip()


class Assignee(BaseModel):
    """Who a card is for: a teammate (their account id) or one of the project's agents (its id)."""
    model_config = ConfigDict(extra="forbid", strict=True)
    kind: Literal["member", "agent"]
    id: str = Field(min_length=1, max_length=64)


class NewCard(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    title: str = Field(min_length=1, max_length=200)
    notes: str = Field(default="", max_length=4000)
    assignee: Assignee | None = None
    column: Column = "todo"

    @field_validator("title")
    @classmethod
    def title_text(cls, value: str) -> str:
        return readable(value, "A card title")

    @field_validator("notes")
    @classmethod
    def notes_text(cls, value: str) -> str:
        return readable_notes(value)


class CardChange(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    notes: str | None = Field(default=None, max_length=4000)
    column: Column | None = None
    # Present (even as null) only when the assignee should change; null means nobody.
    assignee: Assignee | None = None

    @field_validator("title")
    @classmethod
    def title_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return readable(value, "A card title")

    @field_validator("notes")
    @classmethod
    def notes_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return readable_notes(value)


class NewComment(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    text: str = Field(min_length=1, max_length=2000)

    @field_validator("text")
    @classmethod
    def comment_text(cls, value: str) -> str:
        return readable(value, "A comment")


def assignee_dict(assignee: Assignee | None) -> dict | None:
    if assignee is None:
        return None
    return assignee.model_dump()


@router.get("")
def board(project: dict = Depends(current_project)):
    return service.board(project)


@router.post("/cards", status_code=201)
def create_card(request: NewCard, project: dict = Depends(current_project)):
    return service.create(project, request.title, request.notes, assignee_dict(request.assignee), project["username"], request.column)


@router.get("/cards/{card_id}")
def card(card_id: str, project: dict = Depends(current_project)):
    return service.details(project, card_id)


@router.patch("/cards/{card_id}")
def change_card(card_id: str, request: CardChange, project: dict = Depends(current_project)):
    change_assignee = "assignee" in request.model_fields_set
    return service.update(project, card_id, project["username"], title=request.title, notes=request.notes,
                          status=request.column, assignee=assignee_dict(request.assignee), change_assignee=change_assignee)


@router.post("/cards/{card_id}/comments")
def add_comment(card_id: str, request: NewComment, project: dict = Depends(current_project)):
    return service.comment(project, card_id, project["username"], request.text)


@router.post("/cards/{card_id}/archive", status_code=204)
def archive_card(card_id: str, project: dict = Depends(current_project)):
    service.archive(project, card_id)
    return Response(status_code=204)
