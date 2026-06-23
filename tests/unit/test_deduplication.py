import datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
from personal_os.db.models.memory_record import MemoryRecord, MemoryType
from personal_os.memory.long_term_store import LongTermStore


@pytest.mark.asyncio
async def test_write_memory_idempotency() -> None:
    """Verifies that write_memory implements semantic deduplication (idempotency)."""
    now = datetime.datetime.now(datetime.timezone.utc)
    existing_record = MemoryRecord(
        id=None,
        content="I prefer tea over coffee.",
        memory_type=MemoryType.preference,
        source="interview",
        created_at=now - datetime.timedelta(days=1),
        last_accessed_at=now - datetime.timedelta(days=1),
    )

    # 1. Setup mock embedding provider
    mock_embed = AsyncMock(return_value=[[0.25] * 1536])
    store = LongTermStore(embedding_provider=mock_embed)

    # 2. Test Case A: Semantically near-duplicate memory (similarity = 0.95 >= 0.90 threshold)
    mock_session_near = AsyncMock()
    mock_result_near = MagicMock()
    # Mock database query returns existing record with distance = 0.05 (similarity = 0.95)
    mock_result_near.first.return_value = (existing_record, 0.05)
    mock_session_near.execute.return_value = mock_result_near

    record_near = await store.write_memory(
        session=mock_session_near,
        content="I like tea better than coffee.",
        memory_type=MemoryType.preference,
        source="chat",
        similarity_threshold=0.90,
    )

    # Assert that the existing record was updated and returned (no new record inserted)
    assert record_near == existing_record
    assert record_near.last_accessed_at > now - datetime.timedelta(minutes=1)
    mock_session_near.add.assert_not_called()
    mock_session_near.commit.assert_called_once()

    # 3. Test Case B: Semantically distinct memory (similarity = 0.40 < 0.90 threshold)
    mock_session_diff = AsyncMock()
    mock_result_diff = MagicMock()
    # Mock query returns existing record with distance = 0.60 (similarity = 0.40)
    mock_result_diff.first.return_value = (existing_record, 0.60)
    mock_session_diff.execute.return_value = mock_result_diff

    # We mock refresh to do nothing so we can check properties
    mock_session_diff.refresh = AsyncMock()

    record_diff = await store.write_memory(
        session=mock_session_diff,
        content="I want to learn Go programming.",
        memory_type=MemoryType.preference,
        source="chat",
        similarity_threshold=0.90,
    )

    # Assert that a new record was created and saved
    assert record_diff != existing_record
    assert record_diff.content == "I want to learn Go programming."
    mock_session_diff.add.assert_called_once_with(record_diff)
    mock_session_diff.commit.assert_called_once()
