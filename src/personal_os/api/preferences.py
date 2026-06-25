"""CRUD endpoints for User Preferences."""

from typing import Sequence

from fastapi import APIRouter, Depends, HTTPException, Query, status
from personal_os.api.deps import get_current_user, get_db
from personal_os.api.schemas import PreferenceCreate, PreferenceRead, PreferenceUpdate
from personal_os.core.logging import get_logger
from personal_os.db.models.preference import UserPreference
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

logger = get_logger(__name__)
router = APIRouter(prefix="/api/preferences", tags=["Preferences"])


@router.get(
    "",
    response_model=list[PreferenceRead],
    summary="List Preferences",
    description="List all user preferences, optionally filtered by category.",
)
async def list_preferences(
    category: str | None = Query(default=None, description="Filter preferences by category"),
    _user_id: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Sequence[UserPreference]:
    query = select(UserPreference)
    if category is not None:
        query = query.where(UserPreference.category == category)
    query = query.order_by(UserPreference.key.asc())
    result = await db.execute(query)
    return result.scalars().all()


@router.get(
    "/{key}",
    response_model=PreferenceRead,
    summary="Get Preference",
    description="Retrieve a specific preference by its key.",
)
async def get_preference(
    key: str,
    _user_id: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserPreference:
    query = select(UserPreference).where(UserPreference.key == key)
    result = await db.execute(query)
    pref = result.scalar_one_or_none()
    if not pref:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Preference with key '{key}' not found.",
        )
    return pref


@router.post(
    "",
    response_model=PreferenceRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create Preference",
    description="Create a new user preference. Fails if the key already exists.",
)
async def create_preference(
    body: PreferenceCreate,
    _user_id: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserPreference:
    # Check if key already exists
    query = select(UserPreference).where(UserPreference.key == body.key)
    result = await db.execute(query)
    existing = result.scalar_one_or_none()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Preference with key '{body.key}' already exists.",
        )

    try:
        pref = UserPreference(**body.model_dump())
        db.add(pref)
        await db.commit()
        await db.refresh(pref)
        logger.info("Preference created.", key=pref.key)
        return pref
    except Exception:
        await db.rollback()
        raise


@router.patch(
    "/{key}",
    response_model=PreferenceRead,
    summary="Update Preference",
    description="Partially update a user preference's value and/or category.",
)
@router.put(
    "/{key}",
    response_model=PreferenceRead,
    summary="Put Preference",
    description="Update a user preference's value and/or category.",
)
async def update_preference(
    key: str,
    body: PreferenceUpdate,
    _user_id: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserPreference:
    query = select(UserPreference).where(UserPreference.key == key)
    result = await db.execute(query)
    pref = result.scalar_one_or_none()
    if not pref:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Preference with key '{key}' not found.",
        )

    try:
        update_data = body.model_dump(exclude_unset=True)
        if "value" in update_data:
            pref.value = update_data["value"]
        if "category" in update_data:
            pref.category = update_data["category"]
        db.add(pref)
        await db.commit()
        await db.refresh(pref)
        logger.info("Preference updated.", key=pref.key)
        return pref
    except Exception:
        await db.rollback()
        raise


@router.delete(
    "/{key}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete Preference",
    description="Delete a user preference by key.",
)
async def delete_preference(
    key: str,
    _user_id: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    query = select(UserPreference).where(UserPreference.key == key)
    result = await db.execute(query)
    pref = result.scalar_one_or_none()
    if not pref:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Preference with key '{key}' not found.",
        )

    try:
        await db.delete(pref)
        await db.commit()
        logger.info("Preference deleted.", key=key)
    except Exception:
        await db.rollback()
        raise
