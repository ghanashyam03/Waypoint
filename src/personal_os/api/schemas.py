"""Pydantic request/response schemas for the Personal OS API layer."""

import datetime
import uuid
from typing import Any

from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Task schemas
# ---------------------------------------------------------------------------


class TaskCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    status: str = Field(default="todo", pattern="^(todo|in_progress|done|archived)$")
    priority: str = Field(default="medium", pattern="^(low|medium|high|critical)$")
    due_date: datetime.datetime | None = None


class TaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None
    status: str | None = Field(
        default=None, pattern="^(todo|in_progress|done|archived)$"
    )
    priority: str | None = Field(
        default=None, pattern="^(low|medium|high|critical)$"
    )
    due_date: datetime.datetime | None = None


class TaskRead(BaseModel):
    id: uuid.UUID
    title: str
    description: str | None
    status: str
    priority: str
    due_date: datetime.datetime | None
    created_at: datetime.datetime
    updated_at: datetime.datetime

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Goal schemas
# ---------------------------------------------------------------------------


class GoalCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    status: str = Field(default="active", pattern="^(active|completed|archived)$")
    priority: str = Field(default="medium", pattern="^(low|medium|high|critical)$")
    target_date: datetime.datetime | None = None


class GoalUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None
    status: str | None = Field(
        default=None, pattern="^(active|completed|archived)$"
    )
    priority: str | None = Field(
        default=None, pattern="^(low|medium|high|critical)$"
    )
    target_date: datetime.datetime | None = None


class GoalRead(BaseModel):
    id: uuid.UUID
    title: str
    description: str | None
    status: str
    priority: str
    target_date: datetime.datetime | None
    created_at: datetime.datetime
    updated_at: datetime.datetime

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Commitment schemas
# ---------------------------------------------------------------------------


class CommitmentCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    committed_to: str | None = Field(
        default=None,
        max_length=255,
        description="Person or entity this is committed to",
    )
    deadline: datetime.datetime | None = None
    status: str = Field(
        default="pending", pattern="^(pending|fulfilled|cancelled)$"
    )


class CommitmentUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None
    committed_to: str | None = None
    deadline: datetime.datetime | None = None
    status: str | None = Field(
        default=None, pattern="^(pending|fulfilled|cancelled)$"
    )


class CommitmentRead(BaseModel):
    id: uuid.UUID
    title: str
    description: str | None
    committed_to: str | None
    deadline: datetime.datetime | None
    status: str
    created_at: datetime.datetime
    updated_at: datetime.datetime

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Preference schemas
# ---------------------------------------------------------------------------


class PreferenceCreate(BaseModel):
    key: str = Field(..., min_length=1, max_length=255)
    value: Any
    category: str | None = Field(default=None, max_length=100)


class PreferenceUpdate(BaseModel):
    value: Any = None
    category: str | None = Field(default=None, max_length=100)


class PreferenceRead(BaseModel):
    key: str
    value: Any
    category: str | None
    created_at: datetime.datetime
    updated_at: datetime.datetime

    model_config = {"from_attributes": True}

