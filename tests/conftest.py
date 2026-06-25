# pytest configuration and shared fixtures
import uuid
import bcrypt
import pytest
from datetime import datetime, timezone
from collections.abc import AsyncGenerator
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

import personal_os.api.deps
from personal_os.api.deps import (
    SESSION_COOKIE_NAME,
    create_session_cookie,
    get_db,
    get_gcal_client,
    get_llm_provider,
    get_long_term_store,
    get_short_term_store,
)
from personal_os.config import Settings, get_settings
from personal_os.reasoning.models import (
    PriorityItem,
    ReasoningFactor,
    Recommendation,
    RiskItem,
    ScheduleBlock,
)

TEST_PASSWORD = "test-password-123"
TEST_PASSWORD_HASH = bcrypt.hashpw(TEST_PASSWORD.encode(), bcrypt.gensalt()).decode()
TEST_SECRET = "test-secret-key-32chars-long-000"
TEST_USER_ID = "test-user"


@pytest.fixture(autouse=True)
def mock_user_file_path(tmp_path):
    """Isolate secrets/user.json to a temporary path for each test."""
    temp_user_json = tmp_path / "user.json"
    original_path = personal_os.api.deps.USER_FILE_PATH
    personal_os.api.deps.USER_FILE_PATH = temp_user_json
    yield
    personal_os.api.deps.USER_FILE_PATH = original_path



@pytest.fixture
def test_settings() -> Settings:
    """Returns test settings with auth configured."""
    return Settings(
        APP_PASSWORD_HASH=TEST_PASSWORD_HASH,
        SECRET_KEY=TEST_SECRET,
        USER_ID=TEST_USER_ID,
        ENV="test",
        DATABASE_URL="postgresql+asyncpg://test:test@localhost:5432/test_db",
    )


@pytest.fixture
def valid_session_cookie(test_settings: Settings) -> str:
    """Returns a valid signed session cookie for tests."""
    return create_session_cookie(test_settings.SECRET_KEY, test_settings.USER_ID)


@pytest.fixture
def mock_recommendation() -> Recommendation:
    """Returns a sample Recommendation object."""
    return Recommendation(
        as_of_timestamp=datetime.now(timezone.utc),
        prioritized_items=[
            PriorityItem(
                item_id="task-001",
                item_type="task",
                title="Write quarterly report",
                deterministic_score=0.85,
                qualitative_adjustment=0.05,
                final_score=0.90,
                reasoning_factors=[
                    ReasoningFactor(
                        name="Urgency",
                        value=0.9,
                        contribution=0.315,
                        description="Deadline is in 18 hours",
                    ),
                    ReasoningFactor(
                        name="Importance",
                        value=1.0,
                        contribution=0.30,
                        description="High priority task",
                    ),
                ],
                rationale="Critical deadline tomorrow. This is your top priority.",
            )
        ],
        risk_items=[
            RiskItem(
                item_id="commitment-001",
                item_type="commitment",
                title="Reply to client email",
                severity="high",
                reason="Untouched for 8 days (threshold: 7 days)",
            )
        ],
        schedule=[
            ScheduleBlock(
                item_id="task-001",
                item_type="task",
                title="Write quarterly report",
                start_time=datetime.now(timezone.utc),
                end_time=datetime.now(timezone.utc),
                duration_minutes=90,
            )
        ],
        unscheduled_items=[],
        degraded=False,
    )


@pytest.fixture
def app_with_overrides(test_settings: Settings, mock_recommendation: Recommendation) -> FastAPI:
    """Returns a FastAPI app with all external dependencies overridden."""
    from personal_os.main import app

    # Mock DB session
    async def mock_db() -> AsyncGenerator[MagicMock, None]:
        session = MagicMock()
        session.execute = AsyncMock(return_value=MagicMock(scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[])))))
        session.commit = AsyncMock()
        session.refresh = AsyncMock()
        session.close = AsyncMock()
        session.add = MagicMock()
        yield session

    async def mock_redis() -> AsyncGenerator[MagicMock, None]:
        yield MagicMock()

    def mock_long_term() -> MagicMock:
        return MagicMock()

    def mock_llm() -> None:
        return None

    def mock_gcal() -> None:
        return None

    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_db] = mock_db
    app.dependency_overrides[get_short_term_store] = mock_redis
    app.dependency_overrides[get_long_term_store] = mock_long_term
    app.dependency_overrides[get_llm_provider] = mock_llm
    app.dependency_overrides[get_gcal_client] = mock_gcal

    yield app

    app.dependency_overrides.clear()


@pytest.fixture
async def authed_client(
    app_with_overrides: FastAPI, valid_session_cookie: str
) -> AsyncGenerator[AsyncClient, None]:
    """Returns an authenticated async test client."""
    transport = ASGITransport(app=app_with_overrides)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        client.cookies.set(SESSION_COOKIE_NAME, valid_session_cookie)
        yield client


@pytest.fixture
async def unauthed_client(app_with_overrides: FastAPI) -> AsyncGenerator[AsyncClient, None]:
    """Returns an unauthenticated async test client."""
    transport = ASGITransport(app=app_with_overrides)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
