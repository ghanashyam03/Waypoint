import fakeredis.aioredis as fakeredis
import pytest
from personal_os.db.models.working_memory import WorkingMemoryEntry
from personal_os.memory.short_term_store import ShortTermStore


@pytest.mark.asyncio
async def test_short_term_store_operations() -> None:
    """Verifies Redis CRUD and list operations using fakeredis."""
    # Instantiates fakeredis with decode_responses enabled to mimic dev/prod environment settings
    fake_client = fakeredis.FakeRedis(decode_responses=True)
    store = ShortTermStore(client=fake_client)

    entry_key = "wm:session:test"
    entry_val = {"session_id": "xyz", "step": 3}
    entry = WorkingMemoryEntry(key=entry_key, value=entry_val, ttl_seconds=120)

    # 1. Verify fetch returns None for missing keys
    missing_entry = await store.get_entry(entry_key)
    assert missing_entry is None

    # 2. Write entry
    await store.set_entry(entry)

    # 3. Fetch entry and validate parsed Pydantic attributes
    fetched = await store.get_entry(entry_key)
    assert fetched is not None
    assert fetched.key == entry_key
    assert fetched.value == entry_val
    assert fetched.ttl_seconds == 120

    # 4. List by prefix
    entries = await store.list_entries(prefix="wm:session:")
    assert len(entries) == 1
    assert entries[0].key == entry_key

    # 5. Delete entry
    deleted_ok = await store.delete_entry(entry_key)
    assert deleted_ok is True

    # 6. Verify deleted entry returns None
    fetched_deleted = await store.get_entry(entry_key)
    assert fetched_deleted is None

    # Clean up connections
    await store.close()


ZOOM_OUT_TODO = """
# TODO(prompt-3): Test Redis eviction states if memory limits are exceeded.
"""
