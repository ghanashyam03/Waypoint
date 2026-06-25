"""FastAPI dependency providers for the Personal OS API layer."""

import json
import os
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any

import bcrypt
from fastapi import Depends, HTTPException, Request, status
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy.ext.asyncio import AsyncSession
from personal_os.config import Settings, get_settings
from personal_os.core.logging import get_logger
from personal_os.memory.long_term_store import LongTermStore
from personal_os.memory.short_term_store import ShortTermStore

logger = get_logger(__name__)

USER_FILE_PATH = Path("secrets/user.json")


def get_user_credentials(settings: Settings | None = None) -> dict[str, str] | None:
    """Retrieve user credentials from secrets/user.json or fallback to settings."""
    if USER_FILE_PATH.exists():
        try:
            with open(USER_FILE_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            if "username" in data and "password_hash" in data:
                return data
        except Exception as e:
            logger.error("Error loading secrets/user.json", error=str(e))

    # Fallback to settings APP_PASSWORD_HASH if valid
    if settings is None:
        settings = get_settings()
    pwd_hash = settings.APP_PASSWORD_HASH
    template_password_hash = "$2b$12$pNzsxJxKXc2ZaCXHo9EnPOVkYzNOtsqUo/FzT1kVilr78PRuiCWP6"
    placeholders = {
        template_password_hash,
        "<run setup script to generate — do not fill in manually>",
        "<run setup script to generate - do not fill in manually>",
        "change-me",
        "admin",
        "",
        None,
    }
    if pwd_hash and pwd_hash.strip() not in placeholders and pwd_hash.strip().startswith("$2b$"):
        return {
            "username": settings.USER_ID or "default",
            "password_hash": pwd_hash.strip(),
        }

    return None


def save_user_credentials(username: str, password_hash: str) -> None:
    """Save user credentials to secrets/user.json and update .env."""
    os.makedirs(USER_FILE_PATH.parent, exist_ok=True)
    with open(USER_FILE_PATH, "w", encoding="utf-8") as f:
        json.dump({"username": username, "password_hash": password_hash}, f)

    settings = get_settings()
    settings.APP_PASSWORD_HASH = password_hash
    settings.USER_ID = username

    env_path = ".env"
    if os.path.exists(env_path):
        try:
            with open(env_path, "r", encoding="utf-8") as f:
                lines = f.readlines()
            for key, val in [("APP_PASSWORD_HASH", password_hash), ("USER_ID", username)]:
                found = False
                for i, line in enumerate(lines):
                    if line.strip().startswith(f"{key}="):
                        lines[i] = f"{key}={val}\n"
                        found = True
                        break
                if not found:
                    if lines and not lines[-1].endswith("\n"):
                        lines.append("\n")
                    lines.append(f"{key}={val}\n")
            with open(env_path, "w", encoding="utf-8") as f:
                f.writelines(lines)
        except Exception as e:
            logger.error("Failed to write user credentials to .env", error=str(e))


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
    return s.dumps({"uid": user_id})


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
    creds = get_user_credentials(settings)
    if not creds or user_id != creds["username"]:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or session mismatch.",
        )
    return user_id


def verify_password(plain: str, hashed: str) -> bool:
    """Verify a bcrypt hashed password."""
    return bcrypt.checkpw(plain.encode(), hashed.encode())




# ---------------------------------------------------------------------------
# DB / Store dependency providers
# ---------------------------------------------------------------------------


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Dependency injection provider that yields a transaction-scoped database session."""
    from personal_os.db.base import get_sessionmaker
    sessionmaker = get_sessionmaker()
    async with sessionmaker() as session:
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
        from personal_os.llm.factory import get_provider

        return get_provider(settings)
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
