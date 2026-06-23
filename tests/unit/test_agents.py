import datetime
from typing import Any
from unittest.mock import AsyncMock

import pytest
from personal_os.agents.context_agent import ContextAgent
from personal_os.agents.prioritization_agent import PrioritizationAgent
from personal_os.agents.reflection_agent import ReflectionAgent
from personal_os.agents.risk_agent import RiskAgent
from personal_os.agents.schedule_agent import ScheduleAgent
from personal_os.config import Settings
from personal_os.db.models.memory_record import MemoryType
from personal_os.integrations.google_calendar import FreeBlock
from personal_os.llm.base import LLMProvider, LLMResponse, Message
from personal_os.memory.context_builder import (
    CommitmentSnapshot,
    ContextSnapshot,
    GoalSnapshot,
    TaskSnapshot,
)
from personal_os.reasoning.models import PriorityItem


class FakeLLMProvider(LLMProvider):
    """Injected mock LLM provider for isolated agent unit tests."""

    def __init__(self, response_text: str = ""):
        self.response_text = response_text
        self.chat_calls = []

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


@pytest.mark.asyncio
async def test_context_agent_normalization() -> None:
    """Verifies that ContextAgent cleans titles, drops non-active items, and sets UTC timezones."""
    now = datetime.datetime.now()  # naive
    task_active = TaskSnapshot(
        id="t-1",
        title="  Clean Title  ",
        status="todo",
        priority="high",
        due_date=now,
    )
    task_inactive = TaskSnapshot(
        id="t-2",
        title="Ignore me",
        status="completed",
        priority="low",
    )

    snapshot = ContextSnapshot(
        as_of_timestamp=now,
        active_tasks=[task_active, task_inactive],
        active_goals=[],
        active_commitments=[],
    )

    agent = ContextAgent()
    cleaned = await agent.execute(snapshot)

    assert len(cleaned.active_tasks) == 1
    assert cleaned.active_tasks[0].title == "Clean Title"
    assert cleaned.active_tasks[0].status == "todo"
    assert cleaned.active_tasks[0].due_date.tzinfo == datetime.timezone.utc


@pytest.mark.asyncio
async def test_prioritization_agent_json_adjustment() -> None:
    """Verifies PrioritizationAgent parses qualitative adjustments and keeps critical items on top."""
    settings = Settings(
        NEGLECT_DAYS_THRESHOLD=7,
        PRIORITY_WEIGHT_URGENCY=0.5,
        PRIORITY_WEIGHT_IMPORTANCE=0.5,
        PRIORITY_WEIGHT_EFFORT=0.0,
        PRIORITY_WEIGHT_NEGLECT=0.0,
        PRIORITY_WEIGHT_GOAL=0.0,
    )

    now = datetime.datetime.now(datetime.timezone.utc)

    # Task 1: Non-critical item (due in 5 days)
    t1 = TaskSnapshot(
        id="task-1",
        title="Refactor routes (1h)",
        status="todo",
        priority="high",
        due_date=now + datetime.timedelta(days=5),
        created_at=now,
        updated_at=now,
    )

    # Task 2: Critical item (due in 1 hour)
    t2 = TaskSnapshot(
        id="task-2",
        title="Fix prod bug (1h)",
        status="todo",
        priority="low",
        due_date=now + datetime.timedelta(hours=1),
        created_at=now,
        updated_at=now,
    )

    snapshot = ContextSnapshot(
        as_of_timestamp=now,
        active_tasks=[t1, t2],
        active_goals=[],
        active_commitments=[],
        detected_free_blocks=[],
    )

    # Mock response returns adjustments
    response_json = """
    {
      "adjustments": [
        {
          "item_id": "task-1",
          "qualitative_adjustment": 0.12,
          "rationale": "High priority structural improvements"
        },
        {
          "item_id": "task-2",
          "qualitative_adjustment": -0.05,
          "rationale": "Slight markdown fix"
        }
      ]
    }
    """
    fake_llm = FakeLLMProvider(response_json)
    agent = PrioritizationAgent(llm_provider=fake_llm, settings=settings)

    prioritized = await agent.execute(snapshot)
    assert len(prioritized) == 2

    # Verify Task 2 (critical deadline) ranks first, overriding any higher score of Task 1
    assert prioritized[0].item_id == "task-2"
    assert prioritized[1].item_id == "task-1"

    # Task 1 adjustment loaded and clamped correctly
    assert prioritized[1].qualitative_adjustment == 0.12
    assert prioritized[1].rationale == "High priority structural improvements"


@pytest.mark.asyncio
async def test_risk_agent_rule_matching() -> None:
    """Verifies that RiskAgent surfaces neglected commitments and at-risk task deadlines."""
    settings = Settings(
        NEGLECT_DAYS_THRESHOLD=5,
        RISK_WINDOW_DAYS=2,
        GOAL_INACTIVITY_DAYS=10,
    )

    now = datetime.datetime.now(datetime.timezone.utc)

    # Neglected commitment (untouched for 10 days)
    comm = CommitmentSnapshot(
        id="comm-1",
        title="Send specs",
        status="pending",
        created_at=now - datetime.timedelta(days=10),
        updated_at=now - datetime.timedelta(days=10),
    )

    # At-risk task: due in 24 hours, effort = 5 hours, but remaining free time is 1 hour
    task = TaskSnapshot(
        id="task-1",
        title="Write tests (5h)",
        status="todo",
        priority="medium",
        due_date=now + datetime.timedelta(hours=24),
        created_at=now,
        updated_at=now,
    )

    # Inactive Goal: active goal, zero matched tasks in snapshot
    goal = GoalSnapshot(
        id="goal-1",
        title="Deliver platform stability",
        status="active",
        priority="medium",
    )

    snapshot = ContextSnapshot(
        as_of_timestamp=now,
        active_tasks=[task],
        active_goals=[goal],
        active_commitments=[comm],
        detected_free_blocks=[
            # Remaining focus time = 60 minutes (1 hour)
            FreeBlock(
                start=now, end=now + datetime.timedelta(hours=1), duration_minutes=60
            )
        ],
    )

    agent = RiskAgent(settings=settings)
    risks = await agent.execute(snapshot)

    # Should identify all three risks
    assert len(risks) == 3
    risk_types = [r.item_type for r in risks]
    assert "commitment" in risk_types
    assert "task" in risk_types
    assert "goal" in risk_types


@pytest.mark.asyncio
async def test_schedule_agent_packing() -> None:
    """Verifies that ScheduleAgent packs tasks by duration and outputs unscheduled items."""
    now = datetime.datetime.now(datetime.timezone.utc)

    # Task 1: 2-hour task (fits in block)
    item1 = PriorityItem(
        item_id="task-1",
        item_type="task",
        title="Task A (2h)",
        deterministic_score=0.8,
        final_score=0.8,
        rationale="",
    )

    # Task 2: 4-hour task (does not fit in block)
    item2 = PriorityItem(
        item_id="task-2",
        item_type="task",
        title="Task B (4h)",
        deterministic_score=0.7,
        final_score=0.7,
        rationale="",
    )

    # Single free block of 3 hours (180 mins)
    snapshot = ContextSnapshot(
        as_of_timestamp=now,
        active_tasks=[
            TaskSnapshot(
                id="task-1", title="Task A (2h)", status="todo", priority="medium"
            ),
            TaskSnapshot(
                id="task-2", title="Task B (4h)", status="todo", priority="medium"
            ),
        ],
        active_goals=[],
        active_commitments=[],
        detected_free_blocks=[
            FreeBlock(
                start=now, end=now + datetime.timedelta(hours=3), duration_minutes=180
            )
        ],
    )

    agent = ScheduleAgent()
    schedule, unscheduled = await agent.execute(
        snapshot, prioritized_items=[item1, item2]
    )

    assert len(schedule) == 1
    assert schedule[0].item_id == "task-1"
    assert schedule[0].duration_minutes == 120

    assert len(unscheduled) == 1
    assert unscheduled[0].item_id == "task-2"


@pytest.mark.asyncio
async def test_reflection_agent_write_loop() -> None:
    """Verifies ReflectionAgent calls LLM and writes results back to LongTermStore."""
    now = datetime.datetime.now(datetime.timezone.utc)

    item = PriorityItem(
        item_id="task-1",
        item_type="task",
        title="Urgent Refactoring",
        deterministic_score=0.9,
        final_score=0.9,
        rationale="Critical stability fix",
    )

    snapshot = ContextSnapshot(as_of_timestamp=now)
    fake_llm = FakeLLMProvider("Prioritized urgent refactoring to improve stability.")
    mock_db = AsyncMock()

    mock_longterm = AsyncMock()
    mock_longterm.write_memory = AsyncMock()

    agent = ReflectionAgent(llm_provider=fake_llm)
    reflection = await agent.execute(
        snapshot,
        prioritized_items=[item],
        db_session=mock_db,
        long_term_store=mock_longterm,
    )

    assert reflection == "Prioritized urgent refactoring to improve stability."
    mock_longterm.write_memory.assert_called_once_with(
        session=mock_db,
        content="Prioritized urgent refactoring to improve stability.",
        memory_type=MemoryType.reflection,
        source="reflection_agent",
    )
