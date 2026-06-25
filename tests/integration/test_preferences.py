import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from personal_os.api.deps import SESSION_COOKIE_NAME, get_db
from personal_os.db.models.preference import UserPreference


@pytest.mark.asyncio
async def test_preferences_crud(app_with_overrides: FastAPI, valid_session_cookie: str) -> None:
    """Verifies complete CRUD lifecycle on user preferences."""
    # 1. Mock DB dependency for creating preference
    import datetime
    from collections.abc import AsyncGenerator
    from unittest.mock import AsyncMock, MagicMock
    now_dt = datetime.datetime.now(datetime.timezone.utc)
    pref_row = UserPreference(key="theme", value="dark", category="ui", created_at=now_dt, updated_at=now_dt)


    key_queries = 0

    async def mock_db_crud() -> AsyncGenerator[MagicMock, None]:
        session = MagicMock()
        session.add = MagicMock()
        session.commit = AsyncMock()
        session.refresh = AsyncMock(side_effect=lambda obj: setattr(obj, "created_at", now_dt) or setattr(obj, "updated_at", now_dt))
        session.delete = AsyncMock()

        # Mock query results dynamically
        async def mock_execute(query, *args, **kwargs):
            nonlocal key_queries
            q_str = str(query).lower()
            res = MagicMock()
            if "order by" in q_str:
                # List query
                res.scalars.return_value.all.return_value = [pref_row]
            else:
                # Single get / check existing query
                # For first check (existing), we return None, but for subsequent gets we return pref_row
                if key_queries == 0:
                    res.scalar_one_or_none.return_value = None
                else:
                    res.scalar_one_or_none.return_value = pref_row
                key_queries += 1
            return res


        session.execute = mock_execute
        session.close = AsyncMock()
        yield session



    app_with_overrides.dependency_overrides[get_db] = mock_db_crud

    transport = ASGITransport(app=app_with_overrides)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        client.cookies.set(SESSION_COOKIE_NAME, valid_session_cookie)

        # Create Preference
        res_create = await client.post("/api/preferences", json={
            "key": "theme",
            "value": "dark",
            "category": "ui"
        })
        assert res_create.status_code == 201
        assert res_create.json()["key"] == "theme"

        # List Preferences
        res_list = await client.get("/api/preferences")
        assert res_list.status_code == 200
        assert len(res_list.json()) == 1
        assert res_list.json()[0]["key"] == "theme"

        # Update Preference
        res_update = await client.put("/api/preferences/theme", json={
            "value": "light",
            "category": "ui"
        })
        assert res_update.status_code == 200
        assert res_update.json()["value"] == "light"

        # Delete Preference
        res_delete = await client.delete("/api/preferences/theme")
        assert res_delete.status_code == 204
