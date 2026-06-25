import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
import personal_os.api.deps
from personal_os.api.deps import SESSION_COOKIE_NAME, get_user_credentials

@pytest.mark.asyncio
async def test_setup_and_login_lifecycle(app_with_overrides: FastAPI) -> None:
    """Verifies setup, login, status, and logout flow."""
    from personal_os.config import Settings, get_settings
    no_hash_settings = Settings(
        APP_PASSWORD_HASH=None,
        SECRET_KEY="test-secret-key-32chars-long-000",
        USER_ID="test-user",
        ENV="test",
    )
    app_with_overrides.dependency_overrides[get_settings] = lambda: no_hash_settings

    # Ensure any existing user.json is removed for clean test starting state
    if personal_os.api.deps.USER_FILE_PATH.exists():
        os.remove(personal_os.api.deps.USER_FILE_PATH)

    transport = ASGITransport(app=app_with_overrides)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Setup Status initially false
        res = await client.get("/api/auth/setup-status")
        assert res.status_code == 200
        assert res.json() == {"setup_completed": False}

        # 2. Login before setup is rejected
        res = await client.post("/api/auth/login", data={"username": "testuser", "password": "password123"})
        assert res.status_code == 400
        assert "No user account exists yet" in res.json()["detail"]

        # 3. Setup with password too short is rejected
        res = await client.post("/api/auth/setup", data={"username": "testuser", "password": "123"})
        assert res.status_code == 400
        assert "Password must be at least" in res.json()["detail"]

        # 4. Successful setup
        res = await client.post("/api/auth/setup", data={"username": "testuser", "password": "password123"})
        assert res.status_code == 200
        assert res.json()["status"] == "ok"
        assert SESSION_COOKIE_NAME in res.cookies

        # 5. Setup Status is now completed
        res = await client.get("/api/auth/setup-status")
        assert res.status_code == 200
        assert res.json() == {"setup_completed": True}

        # 6. Subsequent setup attempts are blocked
        res = await client.post("/api/auth/setup", data={"username": "another", "password": "password123"})
        assert res.status_code == 400
        assert "already been completed" in res.json()["detail"]

        # Clear cookies to test login
        client.cookies.clear()

        # 7. Login with invalid credentials fails
        res = await client.post("/api/auth/login", data={"username": "testuser", "password": "wrongpassword"})
        assert res.status_code == 401
        assert "Incorrect username or password" in res.json()["detail"]

        # 8. Login with valid credentials succeeds
        res = await client.post("/api/auth/login", data={"username": "testuser", "password": "password123"})
        assert res.status_code == 200
        assert SESSION_COOKIE_NAME in res.cookies

        # 9. Auth status is true
        res = await client.get("/api/auth/status")
        assert res.status_code == 200
        assert res.json() == {"authenticated": True}

        # 10. Logout invalidates cookie
        res = await client.post("/api/auth/logout")
        assert res.status_code == 200
        # Cookie deleted
        res_status = await client.get("/api/auth/status")
        assert res_status.json() == {"authenticated": False}

    # Cleanup
    import os
    if personal_os.api.deps.USER_FILE_PATH.exists():
        os.remove(personal_os.api.deps.USER_FILE_PATH)
