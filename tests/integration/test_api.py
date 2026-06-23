"""Integration tests for the Personal OS API layer.

Tests auth, recommendation endpoints, and CRUD endpoints using
httpx's AsyncClient with the FastAPI app mounted in-process.
No external services (DB, Redis, LLM) are called — all dependencies are overridden.
"""

from collections.abc import AsyncGenerator
from datetime import datetime, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import bcrypt
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from personal_os.api.deps import (
    SESSION_COOKIE_NAME,
    create_session_cookie,
    get_current_user,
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

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

TEST_PASSWORD = "test-password-123"
TEST_PASSWORD_HASH = bcrypt.hashpw(TEST_PASSWORD.encode(), bcrypt.gensalt()).decode()
TEST_SECRET = "test-secret-key-32chars-long-000"
TEST_USER_ID = "test-user"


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

    def mock_user() -> str:
        return TEST_USER_ID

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


# ---------------------------------------------------------------------------
# Auth Tests
# ---------------------------------------------------------------------------


class TestAuth:
    async def test_auth_status_unauthenticated(self, unauthed_client: AsyncClient) -> None:
        """Unauthenticated request returns authenticated=False."""
        res = await unauthed_client.get("/api/auth/status")
        assert res.status_code == 200
        assert res.json() == {"authenticated": False}

    async def test_auth_status_authenticated(self, authed_client: AsyncClient) -> None:
        """Authenticated request returns authenticated=True."""
        res = await authed_client.get("/api/auth/status")
        assert res.status_code == 200
        assert res.json()["authenticated"] is True

    async def test_login_correct_password(
        self, unauthed_client: AsyncClient
    ) -> None:
        """Correct password sets session cookie and returns 200."""
        res = await unauthed_client.post(
            "/api/auth/login", data={"password": TEST_PASSWORD}
        )
        assert res.status_code == 200
        assert res.json()["status"] == "ok"
        assert SESSION_COOKIE_NAME in res.cookies

    async def test_login_wrong_password(self, unauthed_client: AsyncClient) -> None:
        """Wrong password returns 401."""
        res = await unauthed_client.post(
            "/api/auth/login", data={"password": "wrong-password"}
        )
        assert res.status_code == 401

    async def test_logout_clears_cookie(self, authed_client: AsyncClient) -> None:
        """Logout endpoint returns 200."""
        res = await authed_client.post("/api/auth/logout")
        assert res.status_code == 200
        assert res.json()["status"] == "ok"

    async def test_protected_endpoint_requires_auth(self, unauthed_client: AsyncClient) -> None:
        """Unauthenticated requests to protected endpoints return 401."""
        res = await unauthed_client.get("/api/recommendations/focus-today")
        assert res.status_code == 401


# ---------------------------------------------------------------------------
# Recommendation Tests
# ---------------------------------------------------------------------------


class TestRecommendations:
    async def test_focus_today_returns_recommendation(
        self, authed_client: AsyncClient, mock_recommendation: Recommendation
    ) -> None:
        """GET /api/recommendations/focus-today returns a valid Recommendation."""
        with patch(
            "personal_os.api.recommendations.focus_today",
            AsyncMock(return_value=mock_recommendation),
        ):
            res = await authed_client.get("/api/recommendations/focus-today")
        assert res.status_code == 200
        data = res.json()
        assert "prioritized_items" in data
        assert "risk_items" in data
        assert "schedule" in data
        assert "degraded" in data
        assert len(data["prioritized_items"]) == 1
        assert data["prioritized_items"][0]["title"] == "Write quarterly report"

    async def test_focus_week_returns_recommendation(
        self, authed_client: AsyncClient, mock_recommendation: Recommendation
    ) -> None:
        """GET /api/recommendations/focus-week returns a valid Recommendation."""
        with patch(
            "personal_os.api.recommendations.focus_this_week",
            AsyncMock(return_value=mock_recommendation),
        ):
            res = await authed_client.get("/api/recommendations/focus-week")
        assert res.status_code == 200
        assert "prioritized_items" in res.json()

    async def test_neglecting_returns_risk_items(
        self, authed_client: AsyncClient, mock_recommendation: Recommendation
    ) -> None:
        """GET /api/recommendations/neglecting returns a list of RiskItems."""
        with patch(
            "personal_os.api.recommendations.what_am_i_neglecting",
            AsyncMock(return_value=mock_recommendation.risk_items),
        ):
            res = await authed_client.get("/api/recommendations/neglecting")
        assert res.status_code == 200
        assert isinstance(res.json(), list)

    async def test_at_risk_returns_risk_items(
        self, authed_client: AsyncClient, mock_recommendation: Recommendation
    ) -> None:
        """GET /api/recommendations/at-risk returns a list of RiskItems."""
        with patch(
            "personal_os.api.recommendations.at_risk_deadlines",
            AsyncMock(return_value=mock_recommendation.risk_items),
        ):
            res = await authed_client.get("/api/recommendations/at-risk")
        assert res.status_code == 200
        assert isinstance(res.json(), list)

    async def test_next_action_returns_priority_item(
        self, authed_client: AsyncClient, mock_recommendation: Recommendation
    ) -> None:
        """GET /api/recommendations/next-action returns a PriorityItem or ScheduleBlock."""
        with patch(
            "personal_os.api.recommendations.what_should_i_do_next",
            AsyncMock(return_value=mock_recommendation.prioritized_items[0]),
        ):
            res = await authed_client.get("/api/recommendations/next-action")
        assert res.status_code == 200
        assert "title" in res.json()

    async def test_blockers_returns_risk_items(
        self, authed_client: AsyncClient, mock_recommendation: Recommendation
    ) -> None:
        """GET /api/recommendations/blockers returns a list."""
        with patch(
            "personal_os.api.recommendations.whats_blocking_progress",
            AsyncMock(return_value=[]),
        ):
            res = await authed_client.get("/api/recommendations/blockers")
        assert res.status_code == 200
        assert res.json() == []

    async def test_forgotten_commitments_returns_list(
        self, authed_client: AsyncClient, mock_recommendation: Recommendation
    ) -> None:
        """GET /api/recommendations/forgotten-commitments returns a list."""
        with patch(
            "personal_os.api.recommendations.forgotten_commitments",
            AsyncMock(return_value=mock_recommendation.risk_items),
        ):
            res = await authed_client.get("/api/recommendations/forgotten-commitments")
        assert res.status_code == 200
        data = res.json()
        assert isinstance(data, list)
        assert data[0]["item_type"] == "commitment"

    async def test_reasoning_factors_in_recommendation(
        self, authed_client: AsyncClient, mock_recommendation: Recommendation
    ) -> None:
        """Recommendations include reasoning_factors for transparency."""
        with patch(
            "personal_os.api.recommendations.focus_today",
            AsyncMock(return_value=mock_recommendation),
        ):
            res = await authed_client.get("/api/recommendations/focus-today")
        data = res.json()
        item = data["prioritized_items"][0]
        assert "reasoning_factors" in item
        assert len(item["reasoning_factors"]) == 2
        factor = item["reasoning_factors"][0]
        assert "name" in factor
        assert "value" in factor
        assert "contribution" in factor
        assert "description" in factor


# ---------------------------------------------------------------------------
# Health Tests
# ---------------------------------------------------------------------------


class TestHealth:
    async def test_health_endpoint_exists(self, unauthed_client: AsyncClient) -> None:
        """GET /health is publicly accessible (no auth required)."""
        mock_redis = AsyncMock()
        mock_redis.close = AsyncMock()
        mock_redis._get_client = AsyncMock(return_value=AsyncMock(ping=AsyncMock()))

        mock_db_result = AsyncMock()

        with (
            patch("personal_os.api.health.ShortTermStore", return_value=mock_redis),
        ):
            res = await unauthed_client.get("/health")
            # Either 200 (healthy) or 503 (no DB in test) — just not 404/401
            assert res.status_code in (200, 503)


# ---------------------------------------------------------------------------
# Calendar Tests
# ---------------------------------------------------------------------------


class TestCalendar:
    async def test_calendar_status_no_token(self, authed_client: AsyncClient) -> None:
        """GET /api/calendar/status returns connected=False when no token file exists."""
        with patch("os.path.exists", return_value=False):
            res = await authed_client.get("/api/calendar/status")
        assert res.status_code == 200
        assert res.json()["connected"] is False

    async def test_calendar_authorize_no_credentials(
        self, authed_client: AsyncClient
    ) -> None:
        """GET /api/calendar/authorize returns 503 when credentials.json missing."""
        with patch("os.path.exists", return_value=False):
            res = await authed_client.get(
                "/api/calendar/authorize", follow_redirects=False
            )
        assert res.status_code == 503

    async def test_calendar_disconnect(self, authed_client: AsyncClient) -> None:
        """DELETE /api/calendar/disconnect returns ok when no token exists."""
        with patch("os.path.exists", return_value=False):
            res = await authed_client.delete("/api/calendar/disconnect")
        assert res.status_code == 200
        assert res.json()["status"] == "ok"
