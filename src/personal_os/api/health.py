from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from personal_os.api.deps import get_db
from personal_os.core.logging import get_logger
from personal_os.memory.short_term_store import ShortTermStore
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = get_logger(__name__)
router = APIRouter()


@router.get(
    "/health",
    status_code=status.HTTP_200_OK,
    summary="Application Health Status",
    description="Validates database and cache connectivity, returning structural status reports.",
)
async def health_check(
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    db_ok = True
    redis_ok = True
    db_message = "connected"
    redis_message = "connected"

    # 1. Verify Database Connectivity
    try:
        await db.execute(text("SELECT 1"))
    except Exception as e:
        logger.error("Health check: Database connection failed.", error=str(e))
        db_ok = False
        db_message = f"connection_failed: {str(e)}"

    # 2. Verify Redis Connectivity
    redis_store = ShortTermStore()
    try:
        client = await redis_store._get_client()
        await client.ping()
    except Exception as e:
        logger.error("Health check: Redis connection failed.", error=str(e))
        redis_ok = False
        redis_message = f"connection_failed: {str(e)}"
    finally:
        await redis_store.close()

    overall_healthy = db_ok and redis_ok
    status_code = (
        status.HTTP_200_OK if overall_healthy else status.HTTP_503_SERVICE_UNAVAILABLE
    )

    response = {
        "status": "healthy" if overall_healthy else "unhealthy",
        "version": "0.1.0",
        "services": {
            "database": db_message,
            "redis": redis_message,
        },
    }

    if not overall_healthy:
        raise HTTPException(
            status_code=status_code,
            detail=response,
        )

    return response


# Standard import type helper
