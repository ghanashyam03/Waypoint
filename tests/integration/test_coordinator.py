import datetime
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from personal_os.agents.coordinator import Coordinator
from personal_os.config import Settings
from personal_os.integrations.google_calendar import FreeBlock
from personal_os.llm.base import LLMProvider, LLMResponse, Message
from personal_os.memory.context_builder import (
    CommitmentSnapshot,
    ContextSnapshot,
    GoalSnapshot,
    TaskSnapshot,
)
from personal_os.reasoning.models import (
    PriorityItem,
    Recommendation,
    RiskItem,
    ScheduleBlock,
)
from personal_os.reasoning.query_router import (
    at_risk_deadlines,
    focus_this_week,
    focus_today,
    forgotten_commitments,
    what_am_i_neglecting,
    what_should_i_do_next,
    whats_blocking_progress,
)


class FakeLLMProvider(LLMProvider):
    """Injected mock LLM provider for coordinator integration tests."""

    def __init__(self, response_text: str = ""):
        self.response_text = response_text
        self.chat_calls: list[list[Message]] = []

    async def complete(self, prompt: str, **kwargs: Any) -> LLMResponse:
        return LLMResponse(
            text=self.response_text,
            model_name="fake-model",
            provider_name="FakeProvider",
            latency_ms=10.0,
        )

    async def chat(self, messages: list[Message], **kwargs: Any) -> LLMResponse:
        self.chat_calls.append(messages)
        return LLMResponse(
            text=self.response_text,
            model_name="fake-model",
            provider_name="FakeProvider",
            latency_ms=10.0,
        )


@pytest.fixture
def seeded_snapshot() -> ContextSnapshot:
    """Fixture returning a pre-seeded ContextSnapshot with various tasks, goals, and blocks."""
    now = datetime.datetime.now(datetime.timezone.utc)

    # Task 1: Urgent + Important
    t1 = TaskSnapshot(
        id="t-1",
        title="Emergency patch (1h)",
        description="Fix prod server issues immediately",
        status="todo",
        priority="high",
        due_date=now + datetime.timedelta(hours=2),
        created_at=now - datetime.timedelta(days=1),
        updated_at=now - datetime.timedelta(days=1),
    )

    # Task 2: Low priority + Neglected
    t2 = TaskSnapshot(
        id="t-2",
        title="Tidy workspace (30m)",
        description="Clean dev desk",
        status="todo",
        priority="low",
        due_date=None,
        created_at=now - datetime.timedelta(days=12),
        updated_at=now - datetime.timedelta(days=12),
    )

    # Goal
    goal = GoalSnapshot(
        id="g-1",
        title="Maintain server reliability",
        status="active",
        priority="high",
    )

    # Commitment (untouched/forgotten)
    comm = CommitmentSnapshot(
        id="c-1",
        title="Email client project update",
        status="pending",
        created_at=now - datetime.timedelta(days=8),
        updated_at=now - datetime.timedelta(days=8),
    )

    # Focus Free Blocks: 2 blocks of 90 minutes (180 minutes total)
    b1 = FreeBlock(
        start=now + datetime.timedelta(hours=1),
        end=now + datetime.timedelta(hours=2, minutes=30),
        duration_minutes=90,
    )
    b2 = FreeBlock(
        start=now + datetime.timedelta(hours=4),
        end=now + datetime.timedelta(hours=5, minutes=30),
        duration_minutes=90,
    )

    return ContextSnapshot(
        as_of_timestamp=now,
        calendar_events=[],
        active_tasks=[t1, t2],
        active_goals=[goal],
        active_commitments=[comm],
        relevant_long_term_memories={},
        detected_calendar_conflicts=[],
        detected_free_blocks=[b1, b2],
    )


@pytest.mark.asyncio
async def test_coordinator_pipeline_success(seeded_snapshot: ContextSnapshot) -> None:
    """Verifies full sequential pipeline runs and reflection is saved in Postgres."""
    fake_llm = FakeLLMProvider(
        '{"adjustments": [{"item_id": "t-1", "qualitative_adjustment": 0.05, "rationale": "High urgency item"}]}'
    )
    settings = Settings(NEGLECT_DAYS_THRESHOLD=7, RISK_WINDOW_DAYS=3)

    mock_db = AsyncMock()
    mock_longterm = AsyncMock()

    coordinator = Coordinator(llm_provider=fake_llm, settings=settings)
    recommendation = await coordinator.execute(
        seeded_snapshot, db_session=mock_db, long_term_store=mock_longterm
    )

    assert isinstance(recommendation, Recommendation)
    assert not recommendation.degraded
    assert len(recommendation.prioritized_items) == 3
    assert len(recommendation.risk_items) > 0
    assert len(recommendation.schedule) > 0

    # Reflection Agent was triggered and committed record to database
    mock_longterm.write_memory.assert_called_once()


@pytest.mark.asyncio
async def test_coordinator_partial_failure_degraded(
    seeded_snapshot: ContextSnapshot,
) -> None:
    """Verifies that Risk Agent exception does not crash coordinator, returning degraded recommendation."""
    fake_llm = FakeLLMProvider("{}")

    # Mock RiskAgent to throw an exception
    mock_risk_agent = AsyncMock()
    mock_risk_agent.execute.side_effect = Exception("Database failure in Risk Agent")
    mock_risk_agent.name = "RiskAgent"

    coordinator = Coordinator(
        llm_provider=fake_llm,
        risk_agent=mock_risk_agent,
    )

    recommendation = await coordinator.execute(seeded_snapshot)

    assert recommendation.degraded
    assert (
        "RiskAgent failed: Database failure in Risk Agent"
        in recommendation.degraded_note
    )

    # Rest of the pipeline worked
    assert len(recommendation.prioritized_items) == 3
    assert len(recommendation.schedule) > 0


@pytest.mark.asyncio
async def test_query_router_entry_points(seeded_snapshot: ContextSnapshot) -> None:
    """Verifies all seven query router router entry points return correctly shaped models."""
    fake_llm = FakeLLMProvider('{"adjustments": []}')
    mock_db = AsyncMock()
    mock_redis = AsyncMock()
    mock_gcal = AsyncMock()
    mock_longterm = AsyncMock()

    settings = Settings()

    # Patch build_context_snapshot to return our seeded fixture
    with patch(
        "personal_os.reasoning.query_router.build_context_snapshot",
        return_value=seeded_snapshot,
    ):
        # 1. focus_today
        today_res = await focus_today(
            user_id="user-1",
            db_session=mock_db,
            redis_store=mock_redis,
            gcal_client=mock_gcal,
            long_term_store=mock_longterm,
            llm_provider=fake_llm,
            settings=settings,
        )
        assert isinstance(today_res, Recommendation)
        assert len(today_res.prioritized_items) == 3

        # 2. focus_this_week
        week_res = await focus_this_week(
            user_id="user-1",
            db_session=mock_db,
            redis_store=mock_redis,
            gcal_client=mock_gcal,
            long_term_store=mock_longterm,
            llm_provider=fake_llm,
            settings=settings,
        )
        assert isinstance(week_res, Recommendation)

        # 3. what_am_i_neglecting
        neglecting = await what_am_i_neglecting(
            user_id="user-1",
            db_session=mock_db,
            redis_store=mock_redis,
            gcal_client=mock_gcal,
            long_term_store=mock_longterm,
            settings=settings,
        )
        assert isinstance(neglecting, list)
        assert all(isinstance(r, RiskItem) for r in neglecting)

        # 4. at_risk_deadlines
        at_risk = await at_risk_deadlines(
            user_id="user-1",
            db_session=mock_db,
            redis_store=mock_redis,
            gcal_client=mock_gcal,
            long_term_store=mock_longterm,
            settings=settings,
        )
        assert isinstance(at_risk, list)
        assert all(isinstance(r, RiskItem) for r in at_risk)

        # 5. what_should_i_do_next
        next_todo = await what_should_i_do_next(
            user_id="user-1",
            db_session=mock_db,
            redis_store=mock_redis,
            gcal_client=mock_gcal,
            long_term_store=mock_longterm,
            llm_provider=fake_llm,
            settings=settings,
        )
        assert next_todo is not None
        assert isinstance(next_todo, (ScheduleBlock, PriorityItem))

        # 6. whats_blocking_progress
        blocking = await whats_blocking_progress(
            user_id="user-1",
            db_session=mock_db,
            redis_store=mock_redis,
            gcal_client=mock_gcal,
            long_term_store=mock_longterm,
            settings=settings,
        )
        assert isinstance(blocking, list)
        assert all(isinstance(r, RiskItem) for r in blocking)

        # 7. forgotten_commitments
        forgotten = await forgotten_commitments(
            user_id="user-1",
            db_session=mock_db,
            redis_store=mock_redis,
            gcal_client=mock_gcal,
            long_term_store=mock_longterm,
            settings=settings,
        )
        assert isinstance(forgotten, list)
        assert all(isinstance(r, RiskItem) for r in forgotten)
