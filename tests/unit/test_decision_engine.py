import datetime

from personal_os.config import Settings
from personal_os.integrations.google_calendar import FreeBlock
from personal_os.memory.context_builder import (
    ContextSnapshot,
    TaskSnapshot,
)
from personal_os.reasoning.decision_engine import (
    calculate_deterministic_priority,
    parse_effort_hours,
)


def test_parse_effort_hours() -> None:
    """Verifies that effort estimation parsing handles hours, minutes, and defaults."""
    assert parse_effort_hours("Fix production bug (2.5h)", None) == 2.5
    assert parse_effort_hours("Clean workspace (90m)", None) == 1.5
    assert parse_effort_hours("Write documentation", "Estimated: 45 minutes") == 0.75
    assert parse_effort_hours("Simple check", None) == 1.0  # default


def test_priority_urgency_vs_importance() -> None:
    """Verifies that urgent + important items score higher than non-urgent + important items."""
    settings = Settings(
        NEGLECT_DAYS_THRESHOLD=7,
        PRIORITY_WEIGHT_URGENCY=0.35,
        PRIORITY_WEIGHT_IMPORTANCE=0.30,
        PRIORITY_WEIGHT_EFFORT=0.15,
        PRIORITY_WEIGHT_NEGLECT=0.10,
        PRIORITY_WEIGHT_GOAL=0.10,
    )

    now = datetime.datetime.now(datetime.timezone.utc)

    # Task 1: High priority, due in 2 hours (Urgent + Important)
    t1 = TaskSnapshot(
        id="task-1",
        title="Fix prod crash (1h)",
        description="Urgent priority bug",
        status="todo",
        priority="high",
        due_date=now + datetime.timedelta(hours=2),
        created_at=now - datetime.timedelta(hours=1),
        updated_at=now - datetime.timedelta(hours=1),
    )

    # Task 2: High priority, due in 10 days (Not Urgent + Important)
    t2 = TaskSnapshot(
        id="task-2",
        title="Write release notes (1h)",
        description="Important but not urgent task",
        status="todo",
        priority="high",
        due_date=now + datetime.timedelta(days=10),
        created_at=now - datetime.timedelta(hours=1),
        updated_at=now - datetime.timedelta(hours=1),
    )

    snapshot = ContextSnapshot(
        as_of_timestamp=now,
        active_tasks=[t1, t2],
        active_goals=[],
        active_commitments=[],
        detected_free_blocks=[
            FreeBlock(
                start=now, end=now + datetime.timedelta(hours=3), duration_minutes=180
            )
        ],
    )

    prioritized = calculate_deterministic_priority(snapshot, settings)
    assert len(prioritized) == 2

    # Task 1 must rank first
    assert prioritized[0].item_id == "task-1"
    assert prioritized[1].item_id == "task-2"
    assert prioritized[0].final_score > prioritized[1].final_score


def test_neglect_boost_growth() -> None:
    """Verifies that the neglect boost scales up realistically over days, not minutes."""
    settings = Settings(
        NEGLECT_DAYS_THRESHOLD=7,
        PRIORITY_WEIGHT_URGENCY=0.35,
        PRIORITY_WEIGHT_IMPORTANCE=0.30,
        PRIORITY_WEIGHT_EFFORT=0.15,
        PRIORITY_WEIGHT_NEGLECT=0.20,  # make neglect weight higher to see boost impact
        PRIORITY_WEIGHT_GOAL=0.0,
    )

    now = datetime.datetime.now(datetime.timezone.utc)

    # Task 3: Low priority, updated 1 hour ago
    t3 = TaskSnapshot(
        id="task-3",
        title="Clean desk (1h)",
        status="todo",
        priority="low",
        created_at=now - datetime.timedelta(hours=1),
        updated_at=now - datetime.timedelta(hours=1),
    )

    # Task 4: Low priority, updated 14 days ago (Neglected)
    t4 = TaskSnapshot(
        id="task-4",
        title="Refactor tests (1h)",
        status="todo",
        priority="low",
        created_at=now - datetime.timedelta(days=14),
        updated_at=now - datetime.timedelta(days=14),
    )

    snapshot = ContextSnapshot(
        as_of_timestamp=now,
        active_tasks=[t3, t4],
        active_goals=[],
        active_commitments=[],
        detected_free_blocks=[
            FreeBlock(
                start=now, end=now + datetime.timedelta(hours=3), duration_minutes=180
            )
        ],
    )

    prioritized = calculate_deterministic_priority(snapshot, settings)
    assert len(prioritized) == 2

    # Task 4 (Neglected) must rank first due to neglect boost
    assert prioritized[0].item_id == "task-4"
    assert prioritized[1].item_id == "task-3"
    assert prioritized[0].final_score > prioritized[1].final_score


def test_critical_priority_mapping() -> None:
    """Verifies that calculate_importance_score maps priorities correctly, including critical."""
    from personal_os.reasoning.decision_engine import calculate_importance_score

    score, reason = calculate_importance_score("critical")
    assert score == 1.2
    assert "critical" in reason.lower()

    score, reason = calculate_importance_score("high")
    assert score == 1.0

    score, reason = calculate_importance_score("medium")
    assert score == 0.5

    score, reason = calculate_importance_score("low")
    assert score == 0.2

    score, reason = calculate_importance_score("unknown-value")
    assert score == 0.5

