import os
import uuid
from unittest.mock import patch

import bcrypt
import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from personal_os.api.deps import SESSION_COOKIE_NAME, create_session_cookie, USER_FILE_PATH
from personal_os.config import Settings, get_settings
from personal_os.main import app
from sqlalchemy import create_engine, text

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
    test_db_name = f"test_frontend_rebuild_{uuid.uuid4().hex[:8]}"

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
async def test_auth_states_routing(db_setup) -> None:
    """Verifies setup redirection when unconfigured, login when unauthenticated, and dashboard when logged in."""
    app.dependency_overrides.clear()
    app.dependency_overrides[get_settings] = lambda: db_setup
    transport = ASGITransport(app=app)

    # 1. No account exists (secrets/user.json removed)
    with patch("personal_os.api.views.get_user_credentials", return_value=None):
        async with AsyncClient(transport=transport, base_url="http://localhost:8000") as client:
            res = await client.get("/")
            assert res.status_code == 307
            assert res.headers["location"] == "/setup"

    # 2. Account exists, but no session cookie
    async with AsyncClient(transport=transport, base_url="http://localhost:8000") as client:
        res = await client.get("/")
        assert res.status_code == 307
        assert res.headers["location"] == "/login"

    # 3. Authenticated
    valid_session_cookie = create_session_cookie(db_setup.SECRET_KEY, db_setup.USER_ID)
    async with AsyncClient(transport=transport, base_url="http://localhost:8000") as client:
        client.cookies.set(SESSION_COOKIE_NAME, valid_session_cookie)
        res = await client.get("/")
        assert res.status_code == 200
        assert "Today's Focus" in res.text


@pytest.mark.asyncio
async def test_today_focus_lazy_rendering(db_setup) -> None:
    """Verifies that Today's Focus lazy loads the briefing fragment correctly."""
    app.dependency_overrides.clear()
    app.dependency_overrides[get_settings] = lambda: db_setup
    
    # Seed a task first so the reasoning engine has priorities to render
    from personal_os.db.models.task import Task
    from personal_os.db.base import get_sessionmaker
    sessionmaker = get_sessionmaker()
    async with sessionmaker() as session:
        task = Task(
            title="Seed Task for Briefing",
            description="Verify reasoning transparency",
            priority="high",
            status="todo"
        )
        session.add(task)
        await session.commit()

    valid_session_cookie = create_session_cookie(db_setup.SECRET_KEY, db_setup.USER_ID)
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://localhost:8000") as client:
        client.cookies.set(SESSION_COOKIE_NAME, valid_session_cookie)

        # Retrieve the lazy loaded focus fragment
        res = await client.get("/api/views/focus-fragment")
        assert res.status_code == 200
        assert "Top Focus Areas" in res.text
        assert "Attention Required" in res.text
        assert "Today's Suggested Timeline" in res.text
        # Expand why content exists in DOM structure
        assert "why-content" in res.text


@pytest.mark.asyncio
async def test_ui_task_creation_mutation(db_setup) -> None:
    """Verifies that adding a task through the HTML form view updates the database and triggers HTMX update."""
    app.dependency_overrides.clear()
    app.dependency_overrides[get_settings] = lambda: db_setup
    valid_session_cookie = create_session_cookie(db_setup.SECRET_KEY, db_setup.USER_ID)
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://localhost:8000") as client:
        client.cookies.set(SESSION_COOKIE_NAME, valid_session_cookie)

        # Perform task creation
        res = await client.post("/api/views/manage/create?type=task", data={
            "title": "HTMX Created Task",
            "description": "Created via view form post",
            "priority": "high",
            "status": "todo",
            "due_date": ""
        })
        assert res.status_code == 204
        assert "HX-Trigger" in res.headers
        assert res.headers["HX-Trigger"] == "refreshItems"


@pytest.mark.asyncio
async def test_deliberate_form_failure(db_setup) -> None:
    """Verifies that submitting bad/missing fields returns a specific 422 error detail instead of silent 500."""
    app.dependency_overrides.clear()
    app.dependency_overrides[get_settings] = lambda: db_setup
    valid_session_cookie = create_session_cookie(db_setup.SECRET_KEY, db_setup.USER_ID)
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://localhost:8000") as client:
        client.cookies.set(SESSION_COOKIE_NAME, valid_session_cookie)

        # Attempt to create a task with missing mandatory fields (e.g. missing title)
        res = await client.post("/api/views/manage/create?type=task", data={
            "description": "Missing title",
            "priority": "high"
        })
        assert res.status_code == 422
        data = res.json()
        assert data["error"] == "ValidationError"
        assert "details" in data
