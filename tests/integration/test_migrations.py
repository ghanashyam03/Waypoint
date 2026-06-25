import uuid
from unittest.mock import patch

import pytest
from alembic import command
from alembic.config import Config
from personal_os.config import Settings, get_settings
from sqlalchemy import create_engine, text


def test_alembic_migrations_lifecycle() -> None:
    """Creates a temporary database, runs upgrade head, validates table creation, and runs downgrade base."""
    settings = get_settings()
    db_url = settings.DATABASE_URL

    # Alembic command API is synchronous, so we construct a synchronous URL using psycopg2
    sync_db_url = db_url
    if "+asyncpg" in sync_db_url:
        sync_db_url = sync_db_url.replace("+asyncpg", "")
    if "localhost" in sync_db_url:
        sync_db_url = sync_db_url.replace("localhost", "127.0.0.1")


    # Connect to the default 'postgres' database to manage our test databases
    try:
        from sqlalchemy.engine import make_url

        base_url = make_url(sync_db_url)
        postgres_admin_url = base_url.set(database="postgres").render_as_string(hide_password=False)

        admin_engine = create_engine(postgres_admin_url, isolation_level="AUTOCOMMIT")
        with admin_engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as e:
        pytest.skip(
            f"Database server not running or accessible. Skipping migration test. Error: {str(e)}"
        )

    # Setup temporary database credentials
    test_db_name = f"test_personal_os_{uuid.uuid4().hex[:8]}"

    with admin_engine.connect() as conn:
        conn.execute(text(f"CREATE DATABASE {test_db_name}"))

    try:
        test_db_sync_url = base_url.set(database=test_db_name).render_as_string(hide_password=False)

        test_db_async_url = test_db_sync_url
        if "postgresql://" in test_db_async_url:
            test_db_async_url = test_db_async_url.replace(
                "postgresql://", "postgresql+asyncpg://"
            )

        # Mock settings to route all environment loaders (like env.py) to our test database
        mock_settings = Settings(
            DATABASE_URL=test_db_async_url,
            ENV="development",
            LOG_LEVEL="DEBUG",
        )

        with patch("personal_os.config.get_settings", return_value=mock_settings):

            # Initialize Alembic config object pointing to local alembic.ini
            config = Config("alembic.ini")

            # 1. Run migrations upgrade to head
            command.upgrade(config, "head")

            # 2. Assert that all database tables are created successfully
            sync_test_engine = create_engine(test_db_sync_url)
            with sync_test_engine.connect() as conn:
                res = conn.execute(
                    text(
                        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"
                    )
                )
                tables = [row[0] for row in res]

                assert "tasks" in tables
                assert "goals" in tables
                assert "commitments" in tables
                assert "calendar_event_cache" in tables
                assert "user_preferences" in tables
                assert "historical_outcomes" in tables
                assert "memory_records" in tables

            # 3. Run migrations downgrade back to base
            command.downgrade(config, "base")

    finally:
        # Clean up database, force close active connections first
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
