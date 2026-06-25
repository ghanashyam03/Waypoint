"""CRUD endpoints for Goal management."""

import uuid
from typing import Sequence

from fastapi import APIRouter, Depends, HTTPException, Query, status
from personal_os.api.deps import get_current_user, get_db
from personal_os.api.schemas import GoalCreate, GoalRead, GoalUpdate
from personal_os.core.logging import get_logger
from personal_os.db.models.goal import Goal
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

logger = get_logger(__name__)
router = APIRouter(prefix="/api/goals", tags=["Goals"])


@router.get(
    "",
    response_model=list[GoalRead],
    summary="List Goals",
    description="List all goals, optionally filtered by status and/or priority.",
)
async def list_goals(
    status_filter: str | None = Query(default=None, alias="status"),
    priority_filter: str | None = Query(default=None, alias="priority"),
    _user_id: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Sequence[Goal]:
    query = select(Goal)
    if status_filter:
        query = query.where(Goal.status == status_filter)
    if priority_filter:
        query = query.where(Goal.priority == priority_filter)
    query = query.order_by(Goal.created_at.desc())
    result = await db.execute(query)
    return result.scalars().all()


@router.post(
    "",
    response_model=GoalRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create Goal",
    description="Create a new goal.",
)
async def create_goal(
    body: GoalCreate,
    _user_id: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Goal:
    try:
        goal = Goal(**body.model_dump())
        db.add(goal)
        await db.commit()
        await db.refresh(goal)
        logger.info("Goal created.", goal_id=str(goal.id), title=goal.title)
        return goal
    except Exception:
        await db.rollback()
        raise


@router.get(
    "/{goal_id}",
    response_model=GoalRead,
    summary="Get Goal",
    description="Retrieve a single goal by its UUID.",
)
async def get_goal(
    goal_id: uuid.UUID,
    _user_id: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Goal:
    result = await db.execute(select(Goal).where(Goal.id == goal_id))
    goal = result.scalar_one_or_none()
    if not goal:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Goal not found.")
    return goal


@router.patch(
    "/{goal_id}",
    response_model=GoalRead,
    summary="Update Goal",
    description="Partially update a goal's fields.",
)
async def update_goal(
    goal_id: uuid.UUID,
    body: GoalUpdate,
    _user_id: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Goal:
    result = await db.execute(select(Goal).where(Goal.id == goal_id))
    goal = result.scalar_one_or_none()
    if not goal:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Goal not found.")

    try:
        update_data = body.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(goal, field, value)

        await db.commit()
        await db.refresh(goal)
        logger.info("Goal updated.", goal_id=str(goal.id))
        return goal
    except Exception:
        await db.rollback()
        raise


@router.delete(
    "/{goal_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Archive Goal",
    description="Soft-delete a goal by setting its status to 'archived'.",
)
async def delete_goal(
    goal_id: uuid.UUID,
    _user_id: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    result = await db.execute(select(Goal).where(Goal.id == goal_id))
    goal = result.scalar_one_or_none()
    if not goal:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Goal not found.")

    try:
        goal.status = "archived"
        await db.commit()
        logger.info("Goal archived.", goal_id=str(goal.id))
    except Exception:
        await db.rollback()
        raise
