"""CRUD endpoints for Commitment management."""

import uuid
from typing import Sequence

from fastapi import APIRouter, Depends, HTTPException, Query, status
from personal_os.api.deps import get_current_user, get_db
from personal_os.api.schemas import CommitmentCreate, CommitmentRead, CommitmentUpdate
from personal_os.core.logging import get_logger
from personal_os.db.models.commitment import Commitment
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

logger = get_logger(__name__)
router = APIRouter(prefix="/api/commitments", tags=["Commitments"])


@router.get(
    "",
    response_model=list[CommitmentRead],
    summary="List Commitments",
    description="List all commitments, optionally filtered by status.",
)
async def list_commitments(
    status_filter: str | None = Query(default=None, alias="status"),
    _user_id: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Sequence[Commitment]:
    query = select(Commitment)
    if status_filter:
        query = query.where(Commitment.status == status_filter)
    query = query.order_by(Commitment.created_at.desc())
    result = await db.execute(query)
    return result.scalars().all()


@router.post(
    "",
    response_model=CommitmentRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create Commitment",
    description="Record a new commitment.",
)
async def create_commitment(
    body: CommitmentCreate,
    _user_id: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Commitment:
    try:
        commitment = Commitment(**body.model_dump())
        db.add(commitment)
        await db.commit()
        await db.refresh(commitment)
        logger.info("Commitment created.", commitment_id=str(commitment.id), title=commitment.title)
        return commitment
    except Exception:
        await db.rollback()
        raise


@router.get(
    "/{commitment_id}",
    response_model=CommitmentRead,
    summary="Get Commitment",
    description="Retrieve a single commitment by its UUID.",
)
async def get_commitment(
    commitment_id: uuid.UUID,
    _user_id: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Commitment:
    result = await db.execute(select(Commitment).where(Commitment.id == commitment_id))
    commitment = result.scalar_one_or_none()
    if not commitment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Commitment not found."
        )
    return commitment


@router.patch(
    "/{commitment_id}",
    response_model=CommitmentRead,
    summary="Update Commitment",
    description="Partially update a commitment's fields.",
)
async def update_commitment(
    commitment_id: uuid.UUID,
    body: CommitmentUpdate,
    _user_id: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Commitment:
    result = await db.execute(select(Commitment).where(Commitment.id == commitment_id))
    commitment = result.scalar_one_or_none()
    if not commitment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Commitment not found."
        )

    try:
        update_data = body.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(commitment, field, value)

        await db.commit()
        await db.refresh(commitment)
        logger.info("Commitment updated.", commitment_id=str(commitment.id))
        return commitment
    except Exception:
        await db.rollback()
        raise


@router.delete(
    "/{commitment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Cancel Commitment",
    description="Soft-delete a commitment by setting its status to 'cancelled'.",
)
async def delete_commitment(
    commitment_id: uuid.UUID,
    _user_id: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    result = await db.execute(select(Commitment).where(Commitment.id == commitment_id))
    commitment = result.scalar_one_or_none()
    if not commitment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Commitment not found."
        )

    try:
        commitment.status = "cancelled"
        await db.commit()
        logger.info("Commitment cancelled.", commitment_id=str(commitment.id))
    except Exception:
        await db.rollback()
        raise
