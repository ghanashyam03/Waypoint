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


@pytest.fixture(scope="module")
def db_setup():
    """Sets up a temporary database, runs migrations, and tears it down after tests."""
    settings = get_settings()
    db_url = settings.DATABASE_URL

    sync_db_url = db_url
    if "+asyncpg" in sync_db_url:
        sync_db_url = sync_db_url.replace("+asyncpg", "")
    if "localhost" in sync_db_url:
        sync_db_url = sync_db_url.replace("localhost", "127.0.0.1")


    # Connect to admin database to manage test database creation
    from sqlalchemy.engine import make_url
    base_url = make_url(sync_db_url)
    postgres_admin_url = base_url.set(database="postgres").render_as_string(hide_password=False)


    try:
        admin_engine = create_engine(postgres_admin_url, isolation_level="AUTOCOMMIT")
        with admin_engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as e:
        pytest.skip(f"Database server not running or accessible. Error: {str(e)}")

    test_db_name = f"test_ui_flow_{uuid.uuid4().hex[:8]}"

    with admin_engine.connect() as conn:
        conn.execute(text(f"CREATE DATABASE {test_db_name}"))

    test_db_sync_url = base_url.set(database=test_db_name).render_as_string(hide_password=False)

    test_db_async_url = test_db_sync_url
    if "postgresql://" in test_db_async_url:
        test_db_async_url = test_db_async_url.replace("postgresql://", "postgresql+asyncpg://")

    # Run migrations on the test database
    mock_settings = Settings(
        DATABASE_URL=test_db_async_url,
        ENV="test",
        LOG_LEVEL="DEBUG",
        APP_PASSWORD_HASH=TEST_PASSWORD_HASH,
        SECRET_KEY=TEST_SECRET,
        USER_ID=TEST_USER_ID,
    )

    # Force database engine to re-initialize with test settings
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
        # Run close_db synchronously using current loop or just dispose
        engine = personal_os.db.base.get_engine()
        # Since fixture is synchronous, we can run async close in a run_until_complete or just dispose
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

    # Tear down test database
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
async def test_ui_task_creation_flow(db_setup) -> None:
    """Simulates a user adding a task through the dashboard UI, verifying DOM, API, and DB persistence."""
    mock_settings = db_setup

    # 1. Parse manage.html and verify form structure matches the UI expectations
    templates_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "src", "personal_os", "templates")
    html_path = os.path.join(templates_dir, "manage.html")
    assert os.path.exists(html_path), "manage.html must exist in templates directory"

    with open(html_path, "r", encoding="utf-8") as f:
        html_content = f.read()

    # Simple sanity checks to ensure capture-form elements exist as referenced in app.js
    assert 'id="capture-form"' in html_content
    assert 'id="capture-title"' in html_content
    assert 'id="capture-priority"' in html_content
    assert 'id="capture-date"' in html_content
    assert 'id="capture-submit"' in html_content

    # 2. Setup app with real database using mock_settings
    # Clear overrides to make sure we don't mock get_db
    app.dependency_overrides.clear()
    app.dependency_overrides[get_settings] = lambda: mock_settings

    # Authenticate client
    valid_session_cookie = create_session_cookie(mock_settings.SECRET_KEY, mock_settings.USER_ID)
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://localhost:8000") as client:
        client.cookies.set(SESSION_COOKIE_NAME, valid_session_cookie)

        # 3. Simulate UI task submission payload
        task_payload = {
            "title": "E2E UI Task Verification",
            "priority": "critical",
            "due_date": "2026-06-24T18:00:00Z"
        }

        # Submit task
        res_create = await client.post("/api/tasks", json=task_payload)
        assert res_create.status_code == 201, f"Task creation failed: {res_create.text}"
        created_task = res_create.json()
        assert created_task["title"] == "E2E UI Task Verification"


        assert created_task["priority"] == "critical"

        # 4. Verify task appears in the task list
        res_list = await client.get("/api/tasks")
        assert res_list.status_code == 200
        tasks = res_list.json()
        assert any(t["id"] == created_task["id"] for t in tasks)

    # 5. Query DB directly to confirm it persisted in Postgres
    # Create an engine to the test DB directly to inspect tables
    engine = create_async_engine(mock_settings.DATABASE_URL)
    async with engine.connect() as conn:
        result = await conn.execute(text("SELECT id, title, priority FROM tasks WHERE title = :title"), {"title": "E2E UI Task Verification"})
        row = result.fetchone()
        assert row is not None
        assert row[1] == "E2E UI Task Verification"
        assert row[2] == "critical"

    await engine.dispose()
