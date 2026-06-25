"""CRUD endpoints for Task management."""

import uuid
from typing import Sequence

from fastapi import APIRouter, Depends, HTTPException, Query, status
from personal_os.api.deps import get_current_user, get_db
from personal_os.api.schemas import TaskCreate, TaskRead, TaskUpdate
from personal_os.core.logging import get_logger
from personal_os.db.models.task import Task
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

logger = get_logger(__name__)
router = APIRouter(prefix="/api/tasks", tags=["Tasks"])


@router.get(
    "",
    response_model=list[TaskRead],
    summary="List Tasks",
    description="List all tasks, optionally filtered by status and/or priority.",
)
async def list_tasks(
    status_filter: str | None = Query(default=None, alias="status"),
    priority_filter: str | None = Query(default=None, alias="priority"),
    _user_id: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Sequence[Task]:
    query = select(Task)
    if status_filter:
        query = query.where(Task.status == status_filter)
    if priority_filter:
        query = query.where(Task.priority == priority_filter)
    query = query.order_by(Task.created_at.desc())
    result = await db.execute(query)
    return result.scalars().all()


@router.post(
    "",
    response_model=TaskRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create Task",
    description="Create a new task.",
)
async def create_task(
    body: TaskCreate,
    _user_id: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Task:
    try:
        task = Task(**body.model_dump())
        db.add(task)
        await db.commit()
        await db.refresh(task)
        logger.info("Task created.", task_id=str(task.id), title=task.title)
        return task
    except Exception:
        await db.rollback()
        raise


@router.get(
    "/{task_id}",
    response_model=TaskRead,
    summary="Get Task",
    description="Retrieve a single task by its UUID.",
)
async def get_task(
    task_id: uuid.UUID,
    _user_id: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Task:
    result = await db.execute(select(Task).where(Task.id == task_id))
    task = result.scalar_one_or_none()
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found.")
    return task


@router.patch(
    "/{task_id}",
    response_model=TaskRead,
    summary="Update Task",
    description="Partially update a task's fields.",
)
async def update_task(
    task_id: uuid.UUID,
    body: TaskUpdate,
    _user_id: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Task:
    result = await db.execute(select(Task).where(Task.id == task_id))
    task = result.scalar_one_or_none()
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found.")

    try:
        update_data = body.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(task, field, value)

        await db.commit()
        await db.refresh(task)
        logger.info("Task updated.", task_id=str(task.id))
        return task
    except Exception:
        await db.rollback()
        raise


@router.delete(
    "/{task_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Archive Task",
    description="Soft-delete a task by setting its status to 'archived'.",
)
async def delete_task(
    task_id: uuid.UUID,
    _user_id: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    result = await db.execute(select(Task).where(Task.id == task_id))
    task = result.scalar_one_or_none()
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found.")

    try:
        task.status = "archived"
        await db.commit()
        logger.info("Task archived.", task_id=str(task.id))
    except Exception:
        await db.rollback()
        raise
