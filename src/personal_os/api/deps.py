"""FastAPI dependency providers for the Personal OS API layer."""

from collections.abc import AsyncGenerator
from typing import Any

import bcrypt
from fastapi import Cookie, Depends, HTTPException, Request, status
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy.ext.asyncio import AsyncSession

from personal_os.config import Settings, get_settings
from personal_os.core.logging import get_logger
from personal_os.db.base import AsyncSessionLocal
from personal_os.memory.long_term_store import LongTermStore
from personal_os.memory.short_term_store import ShortTermStore

logger = get_logger(__name__)

# ---------------------------------------------------------------------------
# Session cookie helpers
# ---------------------------------------------------------------------------

SESSION_COOKIE_NAME = "pos_session"
SESSION_MAX_AGE_SECONDS = 60 * 60 * 24 * 7  # 7 days


def make_serializer(secret_key: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(secret_key, salt="pos-auth-session")


def create_session_cookie(secret_key: str, user_id: str) -> str:
    """Create a signed, time-limited session token for the given user_id."""
    s = make_serializer(secret_key)
    return s.dumps({"uid": user_id})  # type: ignore[no-any-return]


def verify_session_cookie(secret_key: str, token: str) -> str | None:
    """Verify a session token and return the user_id if valid, else None."""
    s = make_serializer(secret_key)
    try:
        data = s.loads(token, max_age=SESSION_MAX_AGE_SECONDS)
        return str(data.get("uid"))
    except (BadSignature, SignatureExpired):
        return None


# ---------------------------------------------------------------------------
# Auth dependency
# ---------------------------------------------------------------------------


async def get_current_user(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> str:
    """FastAPI dependency: verify session cookie and return user_id.

    Raises HTTP 401 if cookie is missing, expired, or invalid.
    """
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated. Please log in.",
        )
    user_id = verify_session_cookie(settings.SECRET_KEY, token)
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired or invalid. Please log in again.",
        )
    return user_id


def verify_password(plain: str, hashed: str) -> bool:
    """Verify a bcrypt hashed password."""
    return bcrypt.checkpw(plain.encode(), hashed.encode())


# ---------------------------------------------------------------------------
# DB / Store dependency providers
# ---------------------------------------------------------------------------


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Yields an async SQLAlchemy session."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()


async def get_short_term_store() -> AsyncGenerator[ShortTermStore, None]:
    """Yields a ShortTermStore (Redis) instance."""
    store = ShortTermStore()
    try:
        yield store
    finally:
        await store.close()


def get_long_term_store() -> LongTermStore:
    """Returns a LongTermStore instance."""
    return LongTermStore()


# ---------------------------------------------------------------------------
# LLM provider dependency
# ---------------------------------------------------------------------------


def get_llm_provider(
    settings: Settings = Depends(get_settings),
) -> Any:
    """Resolve and return the configured LLM provider. Returns None if not configured."""
    try:
        from personal_os.llm.factory import get_llm_provider as _factory

        return _factory(settings)
    except Exception as exc:
        logger.warning(
            "LLM provider could not be initialized; recommendations will use deterministic mode only.",
            error=str(exc),
        )
        return None


# ---------------------------------------------------------------------------
# Google Calendar dependency
# ---------------------------------------------------------------------------


def get_gcal_client(
    settings: Settings = Depends(get_settings),
) -> Any | None:
    """Return a GoogleCalendarClient if a valid token exists, else None."""
    import os

    if not os.path.exists(settings.GOOGLE_CALENDAR_TOKEN_PATH):
        return None
    try:
        from personal_os.integrations.google_calendar.client import (
            GoogleCalendarClient,
        )

        return GoogleCalendarClient()
    except Exception as exc:
        logger.warning("Google Calendar client unavailable.", error=str(exc))
        return None
