import uuid

import pytest
from personal_os.db.models.calendar_event import CalendarEventCache
from personal_os.db.models.commitment import Commitment
from personal_os.db.models.goal import Goal
from personal_os.db.models.historical_outcome import HistoricalOutcome
from personal_os.db.models.memory_record import MemoryRecord, MemoryType
from personal_os.db.models.preference import UserPreference
from personal_os.db.models.task import Task


def test_task_instantiation() -> None:
    """Verifies that the Task ORM model fields initialize correctly."""
    task_id = uuid.uuid4()
    task = Task(
        id=task_id,
        title="Infrastructure Setup",
        description="Verify backend databases",
        status="todo",
        priority="high",
    )
    assert task.title == "Infrastructure Setup"
    assert task.description == "Verify backend databases"
    assert task.status == "todo"
    assert task.priority == "high"
    assert task.id == task_id


def test_goal_instantiation() -> None:
    """Verifies that the Goal ORM model fields initialize correctly."""
    goal_id = uuid.uuid4()
    goal = Goal(
        id=goal_id,
        title="Personal OS v1.0",
        description="Launch MVP",
        status="active",
        priority="medium",
    )
    assert goal.title == "Personal OS v1.0"
    assert goal.status == "active"
    assert goal.priority == "medium"
    assert goal.id == goal_id


def test_commitment_instantiation() -> None:
    """Verifies that the Commitment ORM model fields initialize correctly."""
    comm = Commitment(
        title="Report Submission",
        committed_to="Manager",
        status="pending",
    )
    assert comm.title == "Report Submission"
    assert comm.committed_to == "Manager"
    assert comm.status == "pending"


def test_calendar_event_cache_instantiation() -> None:
    """Verifies that CalendarEventCache fields map correctly."""
    import datetime

    now = datetime.datetime.now(datetime.timezone.utc)
    evt = CalendarEventCache(
        id="google-evt-100",
        title="Sync Meeting",
        start_time=now,
        end_time=now + datetime.timedelta(hours=1),
        is_all_day=False,
    )
    assert evt.id == "google-evt-100"
    assert evt.title == "Sync Meeting"
    assert evt.start_time == now
    assert not evt.is_all_day


def test_user_preference_instantiation() -> None:
    """Verifies that UserPreference maps correctly."""
    pref = UserPreference(
        key="weekly_focus_hours",
        value={"target": 20, "flexible": True},
        category="productivity",
    )
    assert pref.key == "weekly_focus_hours"
    assert pref.value == {"target": 20, "flexible": True}
    assert pref.category == "productivity"


def test_historical_outcome_instantiation() -> None:
    """Verifies that HistoricalOutcome fields initialize correctly."""
    outcome = HistoricalOutcome(
        activity_type="focus_session",
        activity_id="evt-abc",
        outcome_rating=0.85,
        feedback="Highly productive session",
    )
    assert outcome.activity_type == "focus_session"
    assert outcome.activity_id == "evt-abc"
    assert outcome.outcome_rating == 0.85
    assert outcome.feedback == "Highly productive session"


def test_memory_record_instantiation() -> None:
    """Verifies that MemoryRecord fields initialize correctly."""
    record = MemoryRecord(
        content="Prefers working at night.",
        memory_type=MemoryType.preference,
        source="user_interview",
        importance_score=0.92,
    )
    assert record.content == "Prefers working at night."
    assert record.memory_type == MemoryType.preference
    assert record.source == "user_interview"
    assert record.importance_score == 0.92


@pytest.mark.asyncio
async def test_get_db_session_generator() -> None:
    """Verifies that get_db() yields a database session and closes it afterwards."""
    from unittest.mock import AsyncMock, MagicMock, patch

    from personal_os.api.deps import get_db

    mock_session = AsyncMock()
    mock_session.__aenter__.return_value = mock_session
    mock_session_local = MagicMock(return_value=mock_session)

    with patch("personal_os.db.base.get_sessionmaker", MagicMock(return_value=mock_session_local)):
        async for session in get_db():
            assert session == mock_session

    # In SQLAlchemy async sessionmaker context, close is typically called via __aexit__ or session.close
    # We yield the session and close it. Since __aexit__ is called on the context block, it handles closing.
    mock_session.__aexit__.assert_called_once()



@pytest.mark.asyncio
async def test_long_term_store_operations() -> None:
    """Verifies SQLAlchemy CRUD and similarity search stubs in LongTermStore using AsyncMocks."""
    from unittest.mock import AsyncMock, MagicMock

    from personal_os.core.exceptions import StorageError
    from personal_os.memory.long_term_store import LongTermStore

    store = LongTermStore()
    mock_session = AsyncMock()
    mock_session.refresh = AsyncMock()

    # 1. Test add_memory
    record = await store.add_memory(
        session=mock_session,
        content="AI alignment is critical",
        memory_type=MemoryType.reflection,
        source="system_eval",
        importance_score=0.88,
    )
    assert record.content == "AI alignment is critical"
    assert record.memory_type == MemoryType.reflection
    assert record.source == "system_eval"
    assert record.importance_score == 0.88

    mock_session.add.assert_called_once()
    mock_session.commit.assert_called_once()
    mock_session.refresh.assert_called_once()

    # 2. Test get_memory
    mock_session_get = AsyncMock()
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = record
    mock_session_get.execute.return_value = mock_result

    fetched = await store.get_memory(mock_session_get, record.id)
    assert fetched == record
    mock_session_get.execute.assert_called_once()

    # 3. Test delete_memory success
    mock_session_del = AsyncMock()
    mock_result_del = MagicMock()
    mock_result_del.scalar_one_or_none.return_value = record
    mock_session_del.execute.return_value = mock_result_del

    deleted = await store.delete_memory(mock_session_del, record.id)
    assert deleted is True
    mock_session_del.delete.assert_called_once_with(record)
    mock_session_del.commit.assert_called_once()

    # 4. Test delete_memory not found
    mock_session_del_fail = AsyncMock()
    mock_result_fail = MagicMock()
    mock_result_fail.scalar_one_or_none.return_value = None
    mock_session_del_fail.execute.return_value = mock_result_fail

    deleted_fail = await store.delete_memory(mock_session_del_fail, uuid.uuid4())
    assert deleted_fail is False
    mock_session_del_fail.delete.assert_not_called()

    # 5. Test search similarity stub return
    mock_session_search = AsyncMock()
    mock_search_result = MagicMock()
    mock_search_result.scalars.return_value.all.return_value = []
    mock_session_search.execute.return_value = mock_search_result
    search_res = await store.search_similar_memories(
        mock_session_search, query_embedding=[0.1] * 1536, limit=3
    )
    assert search_res == []

    # 6. Test exception raising mapping
    mock_session_error = AsyncMock()
    mock_session_error.commit.side_effect = Exception("DB error")
    with pytest.raises(StorageError):
        await store.add_memory(
            session=mock_session_error,
            content="Error content",
            memory_type=MemoryType.reflection,
            source="test",
        )
