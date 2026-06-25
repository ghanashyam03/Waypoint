import os
import uuid
import re
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from personal_os.api.deps import get_db, SESSION_COOKIE_NAME, create_session_cookie
from personal_os.config import Settings, get_settings
from personal_os.main import app
from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession


TEST_SECRET = "test-secret-key-32chars-long-000"
TEST_USER_ID = "test-user"


def test_single_get_db_definition() -> None:
    """Regression guard: ensures get_db is defined in exactly one place in the codebase."""
    src_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "src", "personal_os")
    definitions = []
    
    # Walk the directory
    for root, _, files in os.walk(src_dir):
        for file in files:
            if file.endswith(".py"):
                path = os.path.join(root, file)
                with open(path, "r", encoding="utf-8") as f:
                    content = f.read()
                # Find occurrences of "def get_db"
                if "def get_db" in content:
                    relative_path = os.path.relpath(path, src_dir)
                    definitions.append(relative_path)
                    
    assert len(definitions) == 1, f"get_db must be defined in exactly one place. Found in: {definitions}"
    assert definitions[0] == os.path.join("api", "deps.py").replace("\\", "/") or definitions[0] == os.path.join("api", "deps.py")


@pytest.mark.asyncio
async def test_database_unavailability_returns_503() -> None:
    """Verifies that an unavailable database yields a clean HTTP 503 instead of 500."""
    # Configure mock settings pointing to an invalid port where no DB exists
    mock_settings = Settings(
        DATABASE_URL="postgresql+asyncpg://invalid_user:invalid_password@localhost:54321/invalid_db",
        ENV="test",
        LOG_LEVEL="DEBUG",
        SECRET_KEY=TEST_SECRET,
        USER_ID=TEST_USER_ID,
    )
    
    # Clear and override settings/dependencies
    app.dependency_overrides.clear()
    app.dependency_overrides[get_settings] = lambda: mock_settings
    
    # Set the DATABASE_URL on main settings so that dependency get_db initializes engine with it
    import personal_os.main
    import personal_os.db.base
    original_url = personal_os.main.settings.DATABASE_URL
    personal_os.main.settings.DATABASE_URL = mock_settings.DATABASE_URL
    
    try:
        # Reset base engine to None to force re-initialization
        personal_os.db.base._engine = None
        personal_os.db.base._sessionmaker = None
        
        # Call init_db with the bad URL
        personal_os.db.base.init_db(mock_settings.DATABASE_URL)
        
        valid_session_cookie = create_session_cookie(mock_settings.SECRET_KEY, mock_settings.USER_ID)
        transport = ASGITransport(app=app)
        
        async with AsyncClient(transport=transport, base_url="http://localhost:8000") as client:
            client.cookies.set(SESSION_COOKIE_NAME, valid_session_cookie)
            
            # This request will attempt to query the DB and raise OperationalError
            res = await client.get("/api/tasks")
            assert res.status_code == 503
            data = res.json()
            assert data["error"] == "DatabaseUnavailable"
            assert "temporarily unavailable" in data["message"]
            
    finally:
        # Clean up
        personal_os.db.base._engine = None
        personal_os.db.base._sessionmaker = None
        personal_os.main.settings.DATABASE_URL = original_url


@pytest.mark.asyncio
async def test_mid_session_disconnect_recovery() -> None:
    """Simulates a database connection drop mid-session and verifies that pool_pre_ping recovers."""
    settings = get_settings()
    db_url = settings.DATABASE_URL

    sync_db_url = db_url
    if "+asyncpg" in sync_db_url:
        sync_db_url = sync_db_url.replace("+asyncpg", "")
    if "localhost" in sync_db_url:
        sync_db_url = sync_db_url.replace("localhost", "127.0.0.1")

    # Connect to the admin database to run pg_terminate_backend
    from sqlalchemy.engine import make_url
    base_url = make_url(sync_db_url)
    postgres_admin_url = base_url.set(database="postgres").render_as_string(hide_password=False)
    
    try:
        admin_engine = create_engine(postgres_admin_url, isolation_level="AUTOCOMMIT")
        with admin_engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as e:
        pytest.skip(f"Database server not running. Skipping reconnection test. Error: {str(e)}")

    test_db_name = f"test_pool_recovery_{uuid.uuid4().hex[:8]}"
    with admin_engine.connect() as conn:
        conn.execute(text(f"CREATE DATABASE {test_db_name}"))

    test_db_sync_url = base_url.set(database=test_db_name).render_as_string(hide_password=False)
    test_db_async_url = test_db_sync_url
    if "postgresql://" in test_db_async_url:
        test_db_async_url = test_db_async_url.replace("postgresql://", "postgresql+asyncpg://")

    # Initialize the test engine with pool_pre_ping=True
    engine = create_async_engine(test_db_async_url, pool_pre_ping=True)
    
    try:
        # 1. Execute a query to get a working connection in the pool
        async with AsyncSession(engine) as session:
            res = await session.execute(text("SELECT pg_backend_pid()"))
            pid = res.scalar()
            assert pid is not None
            
        # 2. Terminate the backend server-side to simulate a drop
        with admin_engine.connect() as conn:
            conn.execute(text(f"SELECT pg_terminate_backend({pid})"))
            
        # 3. Execute another query. pool_pre_ping should detect the closed socket,
        # discard the invalid connection, create a new one, and execute successfully.
        async with AsyncSession(engine) as session:
            res2 = await session.execute(text("SELECT 1"))
            val = res2.scalar()
            assert val == 1
            
    finally:
        await engine.dispose()
        # Drop the test database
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
