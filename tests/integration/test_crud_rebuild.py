import os
import uuid
from unittest.mock import patch

import bcrypt
import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from personal_os.api.deps import SESSION_COOKIE_NAME, create_session_cookie
from personal_os.config import Settings, get_settings
from personal_os.main import app
from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import create_async_engine

TEST_PASSWORD = "test-password-123"
TEST_PASSWORD_HASH = bcrypt.hashpw(TEST_PASSWORD.encode(), bcrypt.gensalt()).decode()
TEST_SECRET = "test-secret-key-32chars-long-000"
TEST_USER_ID = "test-user"


@pytest.fixture(scope="function")
def db_setup():
    """Sets up a temporary database, runs migrations, and tears it down after tests."""
    settings = get_settings()
    db_url = settings.DATABASE_URL

    sync_db_url = db_url
    if "+asyncpg" in sync_db_url:
        sync_db_url = sync_db_url.replace("+asyncpg", "")
    if "localhost" in sync_db_url:
        sync_db_url = sync_db_url.replace("localhost", "127.0.0.1")

    from sqlalchemy.engine import make_url
    base_url = make_url(sync_db_url)
    postgres_admin_url = base_url.set(database="postgres").render_as_string(hide_password=False)

    admin_engine = create_engine(postgres_admin_url, isolation_level="AUTOCOMMIT")
    test_db_name = f"test_crud_rebuild_{uuid.uuid4().hex[:8]}"

    with admin_engine.connect() as conn:
        conn.execute(text(f"CREATE DATABASE {test_db_name}"))

    test_db_sync_url = base_url.set(database=test_db_name).render_as_string(hide_password=False)
    test_db_async_url = test_db_sync_url
    if "postgresql://" in test_db_async_url:
        test_db_async_url = test_db_async_url.replace("postgresql://", "postgresql+asyncpg://")

    mock_settings = Settings(
        DATABASE_URL=test_db_async_url,
        ENV="test",
        LOG_LEVEL="DEBUG",
        APP_PASSWORD_HASH=TEST_PASSWORD_HASH,
        SECRET_KEY=TEST_SECRET,
        USER_ID=TEST_USER_ID,
    )

    import personal_os.db.base
    import personal_os.main
    personal_os.main.settings.DATABASE_URL = test_db_async_url
    personal_os.db.base.init_db(test_db_async_url)

    with patch("personal_os.config.get_settings", return_value=mock_settings):
        config = Config("alembic.ini")
        command.upgrade(config, "head")

        yield mock_settings

    # Force cleanup of database engine
    import asyncio
    try:
        engine = personal_os.db.base.get_engine()
        import asyncio
        loop = asyncio.get_event_loop()
        if loop.is_running():
            loop.create_task(personal_os.db.base.close_db())
        else:
            loop.run_until_complete(personal_os.db.base.close_db())
    except Exception:
        pass
    personal_os.db.base._engine = None
    personal_os.db.base._sessionmaker = None

    with admin_engine.connect() as conn:
        conn.execute(
            text(f"""
            SELECT pg_terminate_backend(pg_stat_activity.pid)
            FROM pg_stat_activity
            WHERE pg_stat_activity.datname = '{test_db_name}'
              AND pid <> pg_backend_pid()
        """)
        )
        conn.execute(text(f"DROP DATABASE IF EXISTS {test_db_name}"))


@pytest.mark.asyncio
async def test_task_crud_lifecycle(db_setup) -> None:
    """Full HTTP CRUD lifecycle for Tasks (Create -> List -> Get -> Update -> List -> Delete -> Get 404)."""
    app.dependency_overrides.clear()
    app.dependency_overrides[get_settings] = lambda: db_setup
    valid_session_cookie = create_session_cookie(db_setup.SECRET_KEY, db_setup.USER_ID)
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://localhost:8000") as client:
        client.cookies.set(SESSION_COOKIE_NAME, valid_session_cookie)

        # 1. Create Task
        res = await client.post("/api/tasks", json={
            "title": "CRUD Task",
            "priority": "high",
            "status": "todo"
        })
        assert res.status_code == 201
        task = res.json()
        assert task["title"] == "CRUD Task"
        task_id = task["id"]

        # 2. List Tasks
        res = await client.get("/api/tasks")
        assert res.status_code == 200
        tasks = res.json()
        assert any(t["id"] == task_id for t in tasks)

        # 3. Get Task
        res = await client.get(f"/api/tasks/{task_id}")
        assert res.status_code == 200
        assert res.json()["title"] == "CRUD Task"

        # 4. Update Task
        res = await client.patch(f"/api/tasks/{task_id}", json={
            "title": "Updated CRUD Task",
            "priority": "critical"
        })
        assert res.status_code == 200
        assert res.json()["title"] == "Updated CRUD Task"
        assert res.json()["priority"] == "critical"

        # 5. List and verify update
        res = await client.get("/api/tasks")
        assert res.status_code == 200
        tasks = res.json()
        matching = [t for t in tasks if t["id"] == task_id][0]
        assert matching["title"] == "Updated CRUD Task"

        # 6. Delete Task (soft delete)
        res = await client.delete(f"/api/tasks/{task_id}")
        assert res.status_code == 204

        # 7. Get Task after soft delete (it still exists but status should be archived)
        res = await client.get(f"/api/tasks/{task_id}")
        assert res.status_code == 200
        assert res.json()["status"] == "archived"


@pytest.mark.asyncio
async def test_goal_crud_lifecycle(db_setup) -> None:
    """Full HTTP CRUD lifecycle for Goals (Create -> List -> Get -> Update -> List -> Delete -> Get 404)."""
    app.dependency_overrides.clear()
    app.dependency_overrides[get_settings] = lambda: db_setup
    valid_session_cookie = create_session_cookie(db_setup.SECRET_KEY, db_setup.USER_ID)
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://localhost:8000") as client:
        client.cookies.set(SESSION_COOKIE_NAME, valid_session_cookie)

        # 1. Create Goal
        res = await client.post("/api/goals", json={
            "title": "CRUD Goal",
            "priority": "medium",
            "status": "active"
        })
        assert res.status_code == 201
        goal = res.json()
        assert goal["title"] == "CRUD Goal"
        goal_id = goal["id"]

        # 2. List Goals
        res = await client.get("/api/goals")
        assert res.status_code == 200
        goals = res.json()
        assert any(g["id"] == goal_id for g in goals)

        # 3. Get Goal
        res = await client.get(f"/api/goals/{goal_id}")
        assert res.status_code == 200
        assert res.json()["title"] == "CRUD Goal"

        # 4. Update Goal
        res = await client.patch(f"/api/goals/{goal_id}", json={
            "title": "Updated CRUD Goal",
            "priority": "high"
        })
        assert res.status_code == 200
        assert res.json()["title"] == "Updated CRUD Goal"
        assert res.json()["priority"] == "high"

        # 5. Delete Goal
        res = await client.delete(f"/api/goals/{goal_id}")
        assert res.status_code == 204

        # 6. Get Goal after archive (status should be archived)
        res = await client.get(f"/api/goals/{goal_id}")
        assert res.status_code == 200
        assert res.json()["status"] == "archived"


@pytest.mark.asyncio
async def test_commitment_crud_lifecycle(db_setup) -> None:
    """Full HTTP CRUD lifecycle for Commitments (Create -> List -> Get -> Update -> List -> Delete -> Get 404)."""
    app.dependency_overrides.clear()
    app.dependency_overrides[get_settings] = lambda: db_setup
    valid_session_cookie = create_session_cookie(db_setup.SECRET_KEY, db_setup.USER_ID)
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://localhost:8000") as client:
        client.cookies.set(SESSION_COOKIE_NAME, valid_session_cookie)

        # 1. Create Commitment
        res = await client.post("/api/commitments", json={
            "title": "CRUD Commitment",
            "committed_to": "External Client",
            "status": "pending"
        })
        assert res.status_code == 201
        commitment = res.json()
        assert commitment["title"] == "CRUD Commitment"
        commitment_id = commitment["id"]

        # 2. List Commitments
        res = await client.get("/api/commitments")
        assert res.status_code == 200
        commitments = res.json()
        assert any(c["id"] == commitment_id for c in commitments)

        # 3. Get Commitment
        res = await client.get(f"/api/commitments/{commitment_id}")
        assert res.status_code == 200
        assert res.json()["title"] == "CRUD Commitment"

        # 4. Update Commitment
        res = await client.patch(f"/api/commitments/{commitment_id}", json={
            "title": "Updated CRUD Commitment",
            "committed_to": "Partner"
        })
        assert res.status_code == 200
        assert res.json()["title"] == "Updated CRUD Commitment"
        assert res.json()["committed_to"] == "Partner"

        # 5. Delete Commitment
        res = await client.delete(f"/api/commitments/{commitment_id}")
        assert res.status_code == 204

        # 6. Get Commitment after cancel (status should be cancelled)
        res = await client.get(f"/api/commitments/{commitment_id}")
        assert res.status_code == 200
        assert res.json()["status"] == "cancelled"


@pytest.mark.asyncio
async def test_preference_crud_lifecycle(db_setup) -> None:
    """Full HTTP CRUD lifecycle for UserPreference (Create -> List -> Get -> Update -> List -> Delete -> Get 404)."""
    app.dependency_overrides.clear()
    app.dependency_overrides[get_settings] = lambda: db_setup
    valid_session_cookie = create_session_cookie(db_setup.SECRET_KEY, db_setup.USER_ID)
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://localhost:8000") as client:
        client.cookies.set(SESSION_COOKIE_NAME, valid_session_cookie)

        pref_key = "theme_preference"

        # 1. Create Preference
        res = await client.post("/api/preferences", json={
            "key": pref_key,
            "value": {"theme": "dark", "contrast": "high"},
            "category": "ui"
        })
        assert res.status_code == 201
        pref = res.json()
        assert pref["key"] == pref_key
        assert pref["value"]["theme"] == "dark"

        # 2. List Preferences
        res = await client.get("/api/preferences")
        assert res.status_code == 200
        prefs = res.json()
        assert any(p["key"] == pref_key for p in prefs)

        # 3. Get Preference
        res = await client.get(f"/api/preferences/{pref_key}")
        assert res.status_code == 200
        assert res.json()["value"]["theme"] == "dark"

        # 4. Update Preference
        res = await client.patch(f"/api/preferences/{pref_key}", json={
            "value": {"theme": "light", "contrast": "high"},
            "category": "appearance"
        })
        assert res.status_code == 200
        assert res.json()["value"]["theme"] == "light"
        assert res.json()["category"] == "appearance"

        # 5. List with Category Filter
        res = await client.get("/api/preferences?category=appearance")
        assert res.status_code == 200
        prefs_filtered = res.json()
        assert len(prefs_filtered) >= 1
        assert all(p["category"] == "appearance" for p in prefs_filtered)

        # 6. Delete Preference
        res = await client.delete(f"/api/preferences/{pref_key}")
        assert res.status_code == 204

        # 7. Get Preference (should return 404)
        res = await client.get(f"/api/preferences/{pref_key}")
        assert res.status_code == 404


@pytest.mark.asyncio
async def test_validation_error_shape(db_setup) -> None:
    """Verifies that validation errors return a clean HTTP 422 with field-level details."""
    app.dependency_overrides.clear()
    app.dependency_overrides[get_settings] = lambda: db_setup
    valid_session_cookie = create_session_cookie(db_setup.SECRET_KEY, db_setup.USER_ID)
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://localhost:8000") as client:
        client.cookies.set(SESSION_COOKIE_NAME, valid_session_cookie)

        # Submit task with invalid priority (should trigger validation error)
        res = await client.post("/api/tasks", json={
            "title": "Invalid Task",
            "priority": "super-important"
        })
        assert res.status_code == 422
        data = res.json()
        assert data["error"] == "ValidationError"
        assert "details" in data
        assert isinstance(data["details"], list)
        assert len(data["details"]) > 0
        assert "priority" in str(data["details"])
