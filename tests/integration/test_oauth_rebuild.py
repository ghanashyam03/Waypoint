import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from personal_os.api.deps import get_short_term_store
from personal_os.memory.short_term_store import ShortTermStore
from personal_os.config import Settings



@pytest.mark.asyncio
async def test_oauth_authorize_creates_attempt(app_with_overrides: FastAPI, valid_session_cookie: str) -> None:
    """Authorize endpoint sets attempt in Redis and session cookie."""
    transport = ASGITransport(app=app_with_overrides)
    
    mock_redis = MagicMock()
    mock_redis._get_client = AsyncMock()
    mock_redis_client = MagicMock()
    mock_redis_client.set = AsyncMock()
    mock_redis._get_client.return_value = mock_redis_client
    
    # Override Redis store dependency
    async def get_mock_redis():
        yield mock_redis

    app_with_overrides.dependency_overrides[get_short_term_store] = get_mock_redis

    with patch("google_auth_oauthlib.flow.Flow.from_client_secrets_file") as mock_flow_cls:
        mock_flow = MagicMock()
        mock_flow.authorization_url.return_value = ("http://google.com/consent", "test_state")
        mock_flow.code_verifier = "test_verifier"
        mock_flow_cls.return_value = mock_flow

        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # Login first (mock current user)
            client.cookies.set("pos_session", valid_session_cookie)
            
            res = await client.get("/api/calendar/authorize", follow_redirects=False)
            assert res.status_code == 307
            assert res.headers["location"] == "http://google.com/consent"
            
            # Verify attempt saved in Redis
            mock_redis_client.set.assert_called_once()
            args, kwargs = mock_redis_client.set.call_args
            assert args[0].startswith("gcal:oauth:attempt:")
            data = json.loads(args[1])
            assert data["state"] == "test_state"
            assert data["code_verifier"] == "test_verifier"
            assert kwargs["ex"] == 600

    app_with_overrides.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_oauth_callback_mismatched_state(app_with_overrides: FastAPI) -> None:
    """Callback with wrong state or missing session should fail."""
    transport = ASGITransport(app=app_with_overrides)

    mock_redis = MagicMock()
    mock_redis._get_client = AsyncMock()
    mock_redis_client = MagicMock()
    mock_redis_client.get = AsyncMock(return_value=json.dumps({"state": "expected_state", "code_verifier": "verifier"}))
    mock_redis_client.delete = AsyncMock()
    mock_redis._get_client.return_value = mock_redis_client
    
    async def get_mock_redis():
        yield mock_redis

    app_with_overrides.dependency_overrides[get_short_term_store] = get_mock_redis

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Mock attempt_id in session cookie
        client.cookies.set("pos_server_session", "gcal_attempt_id_in_session")
        
        # Mismatched state query param
        res = await client.get("/api/calendar/callback?code=abc&state=wrong_state")
        # Wait, since the attempt ID is read from server session, let's verify we raise 400
        assert res.status_code == 400
        assert "Your OAuth session expired" in res.json()["detail"] or "State mismatch" in res.json()["detail"]

    app_with_overrides.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_oauth_callback_expired_redis_entry(app_with_overrides: FastAPI, valid_session_cookie: str) -> None:
    """Callback when Redis entry is expired/missing returns specific error."""
    transport = ASGITransport(app=app_with_overrides)

    mock_redis = MagicMock()
    mock_redis._get_client = AsyncMock()
    mock_redis_client = MagicMock()
    mock_redis_client.get = AsyncMock(return_value=None)  # Redis expired
    mock_redis_client.delete = AsyncMock()
    mock_redis._get_client.return_value = mock_redis_client
    
    async def get_mock_redis():
        yield mock_redis

    app_with_overrides.dependency_overrides[get_short_term_store] = get_mock_redis

    # Since Session is cryptographically signed, we mock it or fetch state via authorize
    with patch("google_auth_oauthlib.flow.Flow.from_client_secrets_file") as mock_flow_cls:
        mock_flow = MagicMock()
        mock_flow.authorization_url.return_value = ("http://google.com/consent", "test_state")
        mock_flow.code_verifier = "test_verifier"
        mock_flow_cls.return_value = mock_flow

        async with AsyncClient(transport=transport, base_url="http://test") as client:
            client.cookies.set("pos_session", valid_session_cookie)
            
            # Start authorization to populate the server session with gcal_attempt_id
            await client.get("/api/calendar/authorize", follow_redirects=False)
            
            # Call callback when redis is empty (expired)
            res = await client.get("/api/calendar/callback?code=abc&state=test_state")
            assert res.status_code == 400
            assert "Your OAuth session expired before you completed" in res.json()["detail"]

    app_with_overrides.dependency_overrides.clear()



@pytest.mark.asyncio
async def test_transparent_token_refresh(test_settings: Settings) -> None:
    """Verifies that expired access tokens are refreshed transparently."""
    import os
    from personal_os.integrations.google_calendar.auth import get_calendar_credentials
    
    # Save a dummy token file to represent an expired token with a refresh token
    token_path = test_settings.GOOGLE_CALENDAR_TOKEN_PATH
    os.makedirs(os.path.dirname(token_path), exist_ok=True)
    
    token_data = {
        "token": "expired_access_token",
        "refresh_token": "valid_refresh_token",
        "token_uri": "https://oauth2.googleapis.com/token",
        "client_id": "dummy_client_id",
        "client_secret": "dummy_client_secret",
        "scopes": ["https://www.googleapis.com/auth/calendar.events.readonly"],
        "expiry": "2020-01-01T00:00:00Z" # definitely expired
    }
    with open(token_path, "w") as f:
        json.dump(token_data, f)

    with patch("google.oauth2.credentials.Credentials.refresh") as mock_refresh:
        with patch("personal_os.integrations.google_calendar.auth.get_settings") as mock_get_settings:
            mock_get_settings.return_value = test_settings
            
            creds = get_calendar_credentials()
            mock_refresh.assert_called_once()
            assert creds is not None

    if os.path.exists(token_path):
        os.remove(token_path)
