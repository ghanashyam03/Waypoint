import datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
from personal_os.db.models.memory_record import MemoryRecord, MemoryType
from personal_os.memory.long_term_store import LongTermStore


@pytest.mark.asyncio
async def test_scoring_formula_scenarios() -> None:
    """Validates the retrieve_relevant scoring formula against hand-computed scenarios.

    Scenarios (Recency Weight = 0.3, Decay Rate = 0.005):
    1. High similarity / Old:
       - Similarity: 0.95 (Cosine Distance: 0.05)
       - Age: 168 hours (7 days)
       - Expected Recency: exp(-0.005 * 168) = 0.43171
       - Expected Blended: 0.7 * 0.95 + 0.3 * 0.43171 = 0.7945

    2. Low similarity / Recent:
       - Similarity: 0.40 (Cosine Distance: 0.60)
       - Age: 1 hour
       - Expected Recency: exp(-0.005 * 1) = 0.9950
       - Expected Blended: 0.7 * 0.40 + 0.3 * 0.9950 = 0.5785

    3. Equal similarity tie-break (Tie on Similarity = 0.80):
       - Memory 1 (Recent): Age 2 hours. Expected Recency: exp(-0.01) = 0.9900
         Expected Blended: 0.7 * 0.80 + 0.3 * 0.9900 = 0.8570
       - Memory 2 (Older): Age 48 hours. Expected Recency: exp(-0.24) = 0.7866
         Expected Blended: 0.7 * 0.80 + 0.3 * 0.7866 = 0.7960
       - Verification: Blended(Memory 1) > Blended(Memory 2)
    """
    now = datetime.datetime.now(datetime.timezone.utc)

    # 1. Setup mock records
    rec1 = MemoryRecord(
        content="Old goal memory",
        memory_type=MemoryType.goal,
        source="system",
        created_at=now - datetime.timedelta(hours=168),
    )
    rec2 = MemoryRecord(
        content="Recent preference memory",
        memory_type=MemoryType.preference,
        source="system",
        created_at=now - datetime.timedelta(hours=1),
    )
    rec3_recent = MemoryRecord(
        content="Goal memory recent",
        memory_type=MemoryType.goal,
        source="system",
        created_at=now - datetime.timedelta(hours=2),
    )
    rec3_older = MemoryRecord(
        content="Goal memory older",
        memory_type=MemoryType.goal,
        source="system",
        created_at=now - datetime.timedelta(hours=48),
    )

    # 2. Setup mock embedding provider
    mock_embed = AsyncMock(return_value=[[0.1] * 1536])
    store = LongTermStore(embedding_provider=mock_embed)

    # Scenarios 1 & 2 execution
    mock_session_1 = AsyncMock()
    mock_result_1 = MagicMock()
    # Mock query returns tuples of (MemoryRecord, cosine_distance)
    mock_result_1.all.return_value = [
        (rec1, 0.05),  # Old (Similarity = 0.95)
        (rec2, 0.60),  # Recent (Similarity = 0.40)
    ]
    mock_session_1.execute.return_value = mock_result_1

    results_1 = await store.retrieve_relevant(
        session=mock_session_1,
        query="test query",
        top_k=2,
        recency_weight=0.3,
    )

    assert len(results_1) == 2
    # Verify old high-similarity ranks first
    assert results_1[0].record == rec1
    assert pytest.approx(results_1[0].similarity_score, abs=1e-4) == 0.95
    assert pytest.approx(results_1[0].recency_score, abs=1e-4) == 0.4317
    assert pytest.approx(results_1[0].blended_score, abs=1e-4) == 0.7945

    # Verify recent low-similarity ranks second
    assert results_1[1].record == rec2
    assert pytest.approx(results_1[1].similarity_score, abs=1e-4) == 0.40
    assert pytest.approx(results_1[1].recency_score, abs=1e-4) == 0.9950
    assert pytest.approx(results_1[1].blended_score, abs=1e-4) == 0.5785

    # Scenario 3 execution (Equal similarity tie-breaker)
    mock_session_2 = AsyncMock()
    mock_result_2 = MagicMock()
    mock_result_2.all.return_value = [
        (rec3_older, 0.20),  # 48 hrs old (Similarity = 0.80)
        (rec3_recent, 0.20),  # 2 hrs old (Similarity = 0.80)
    ]
    mock_session_2.execute.return_value = mock_result_2

    results_2 = await store.retrieve_relevant(
        session=mock_session_2,
        query="tie-break query",
        top_k=2,
        recency_weight=0.3,
    )

    assert len(results_2) == 2
    # The more recent one (rec3_recent) must rank first due to higher recency score
    assert results_2[0].record == rec3_recent
    assert results_2[1].record == rec3_older

    # Verify tie-breaker blended scores
    assert pytest.approx(results_2[0].blended_score, abs=1e-4) == 0.8570
    assert pytest.approx(results_2[1].blended_score, abs=1e-4) == 0.7960
