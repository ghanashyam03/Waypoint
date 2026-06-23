import datetime
from unittest.mock import AsyncMock, MagicMock

import fakeredis.aioredis as fakeredis
import pytest
from personal_os.db.models.commitment import Commitment
from personal_os.db.models.goal import Goal
from personal_os.db.models.memory_record import MemoryRecord, MemoryType
from personal_os.db.models.task import Task
from personal_os.integrations.google_calendar import CalendarEvent
from personal_os.memory.context_builder import ContextSnapshot, build_context_snapshot
from personal_os.memory.long_term_store import ScoredMemoryRecord
from personal_os.memory.short_term_store import ShortTermStore


@pytest.mark.asyncio
async def test_build_context_snapshot_pipeline() -> None:
    """Verifies that ContextSnapshot coordinates DB queries, Google Calendar APIs, Redis caching, and re-ranking."""
    now = datetime.datetime.now(datetime.timezone.utc)

    # 1. Setup mock calendar events (containing one conflict)
    evt1 = CalendarEvent(
        id="evt-1",
        title="Engineering Sync",
        start=now.replace(hour=10, minute=0, second=0, microsecond=0),
        end=now.replace(hour=11, minute=0, second=0, microsecond=0),
        status="confirmed",
    )
    evt2 = CalendarEvent(
        id="evt-2",
        title="Architectural Review",
        start=now.replace(hour=10, minute=30, second=0, microsecond=0),
        end=now.replace(hour=11, minute=30, second=0, microsecond=0),
        status="confirmed",
    )
    mock_gcal = AsyncMock()
    mock_gcal.list_events.return_value = [evt1, evt2]

    # 2. Setup mock DB Session with active Task, Goal, and Commitment
    mock_session = AsyncMock()

    task = Task(title="Scaffold Prompt 2", status="in_progress", priority="high")
    goal = Goal(
        title="Deliver Context Synthesis Layer", status="active", priority="high"
    )
    commitment = Commitment(title="Publish infrastructure specs", status="pending")

    # Mock DB query executions returned in sequence: Task, Goal, Commitment
    mock_task_res = MagicMock()
    mock_task_res.scalars().all.return_value = [task]
    mock_goal_res = MagicMock()
    mock_goal_res.scalars().all.return_value = [goal]
    mock_comm_res = MagicMock()
    mock_comm_res.scalars().all.return_value = [commitment]

    mock_session.execute.side_effect = [mock_task_res, mock_goal_res, mock_comm_res]

    # 3. Setup mock LongTermStore
    memory = MemoryRecord(
        content="Goal memory context", memory_type=MemoryType.goal, source="test"
    )
    mock_scored = ScoredMemoryRecord(
        record=memory,
        similarity_score=0.92,
        recency_score=0.75,
        blended_score=0.87,
    )
    mock_longterm = AsyncMock()
    mock_longterm.retrieve_relevant.return_value = [mock_scored]

    # 4. Setup mock Redis Store using fakeredis
    fake_redis = fakeredis.FakeRedis(decode_responses=True)
    redis_store = ShortTermStore(client=fake_redis)

    # 5. First build execution: Cache Miss, compiles everything
    snapshot = await build_context_snapshot(
        user_id="user-426",
        lookahead_days=1,
        bypass_cache=False,
        db_session=mock_session,
        redis_store=redis_store,
        gcal_client=mock_gcal,
        long_term_store=mock_longterm,
    )

    # Check structural compilation correctness
    assert isinstance(snapshot, ContextSnapshot)
    assert len(snapshot.calendar_events) == 2
    assert len(snapshot.active_tasks) == 1
    assert snapshot.active_tasks[0].title == "Scaffold Prompt 2"
    assert len(snapshot.active_goals) == 1
    assert snapshot.active_goals[0].title == "Deliver Context Synthesis Layer"
    assert len(snapshot.active_commitments) == 1
    assert snapshot.active_commitments[0].title == "Publish infrastructure specs"

    # Check synthesis outputs
    assert len(snapshot.detected_calendar_conflicts) == 1
    assert snapshot.detected_calendar_conflicts[0].event_a.title == "Engineering Sync"
    assert (
        snapshot.detected_calendar_conflicts[0].event_b.title == "Architectural Review"
    )
    assert len(snapshot.detected_free_blocks) > 0

    # Check re-ranked memory mapping keying by Goal ID
    goal_id_str = snapshot.active_goals[0].id
    assert goal_id_str in snapshot.relevant_long_term_memories
    assert (
        snapshot.relevant_long_term_memories[goal_id_str][0].content
        == "Goal memory context"
    )

    # Verify that the ContextSnapshot is correctly cached in Redis
    cached_entry = await redis_store.get_entry("wm:context:user-426")
    assert cached_entry is not None
    assert cached_entry.value["active_tasks"][0]["title"] == "Scaffold Prompt 2"

    # 6. Second build execution: Cache Hit, skips DB and Calendar APIs
    mock_session.execute.side_effect = Exception(
        "Should not query Postgres during cache hit"
    )
    mock_gcal.list_events.side_effect = Exception(
        "Should not query Google API during cache hit"
    )

    cached_snapshot = await build_context_snapshot(
        user_id="user-426",
        lookahead_days=1,
        bypass_cache=False,
        db_session=mock_session,
        redis_store=redis_store,
        gcal_client=mock_gcal,
        long_term_store=mock_longterm,
    )

    assert cached_snapshot.active_tasks[0].title == "Scaffold Prompt 2"

    # 7. Third build execution: Cache Bypass, triggers recomputation
    mock_session.execute.reset_mock()
    mock_gcal.list_events.reset_mock()

    # Re-enable the mock return values
    mock_session.execute.side_effect = [mock_task_res, mock_goal_res, mock_comm_res]
    mock_gcal.list_events.side_effect = None
    mock_gcal.list_events.return_value = [evt1, evt2]

    await build_context_snapshot(
        user_id="user-426",
        lookahead_days=1,
        bypass_cache=True,
        db_session=mock_session,
        redis_store=redis_store,
        gcal_client=mock_gcal,
        long_term_store=mock_longterm,
    )

    # Verify that the DB and calendar client were called due to cache bypass
    assert mock_session.execute.call_count >= 3
    mock_gcal.list_events.assert_called_once()
