import datetime

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from personal_os.core.logging import get_logger
from personal_os.db.models.commitment import Commitment
from personal_os.db.models.goal import Goal
from personal_os.db.models.memory_record import MemoryType
from personal_os.db.models.task import Task
from personal_os.db.models.working_memory import WorkingMemoryEntry
from personal_os.integrations.google_calendar import (
    CalendarEvent,
    ConflictPair,
    FreeBlock,
    GoogleCalendarClient,
    detect_conflicts,
    detect_free_blocks,
)
from personal_os.memory.long_term_store import LongTermStore
from personal_os.memory.short_term_store import ShortTermStore

logger = get_logger(__name__)


class TaskSnapshot(BaseModel):
    id: str
    title: str
    description: str | None = None
    status: str
    priority: str
    due_date: datetime.datetime | None = None
    created_at: datetime.datetime | None = None
    updated_at: datetime.datetime | None = None


class GoalSnapshot(BaseModel):
    id: str
    title: str
    description: str | None = None
    status: str
    priority: str
    target_date: datetime.datetime | None = None
    created_at: datetime.datetime | None = None
    updated_at: datetime.datetime | None = None


class CommitmentSnapshot(BaseModel):
    id: str
    title: str
    description: str | None = None
    committed_to: str | None = None
    deadline: datetime.datetime | None = None
    status: str
    created_at: datetime.datetime | None = None
    updated_at: datetime.datetime | None = None


class MemorySnapshot(BaseModel):
    id: str
    content: str
    memory_type: str
    source: str
    similarity_score: float
    recency_score: float
    blended_score: float


class ContextSnapshot(BaseModel):
    """Unified context object containing all calendar events, tasks, conflicts, and relevant memory context."""

    as_of_timestamp: datetime.datetime = Field(
        default_factory=lambda: datetime.datetime.now(datetime.timezone.utc)
    )
    calendar_events: list[CalendarEvent] = Field(default_factory=list)
    active_tasks: list[TaskSnapshot] = Field(default_factory=list)
    active_goals: list[GoalSnapshot] = Field(default_factory=list)
    active_commitments: list[CommitmentSnapshot] = Field(default_factory=list)
    relevant_long_term_memories: dict[str, list[MemorySnapshot]] = Field(
        default_factory=dict
    )
    detected_calendar_conflicts: list[ConflictPair] = Field(default_factory=list)
    detected_free_blocks: list[FreeBlock] = Field(default_factory=list)


async def build_context_snapshot(
    user_id: str,
    lookahead_days: int = 7,
    bypass_cache: bool = False,
    db_session: AsyncSession | None = None,
    redis_store: ShortTermStore | None = None,
    gcal_client: GoogleCalendarClient | None = None,
    long_term_store: LongTermStore | None = None,
    ttl_seconds: int = 900,
) -> ContextSnapshot:
    """Builds, caches, and returns a ContextSnapshot consolidating user state.

    Fetches today's active task/goal/commitment lists, reads upcoming calendar events,
    runs interval conflict/free-time synthesis, and retrieves relevant long-term memories
    indexed against each active goal.
    """
    cache_key = f"wm:context:{user_id}"

    # Initialize stores if not injected
    if redis_store is None:
        redis_store = ShortTermStore()
    if gcal_client is None:
        import os

        from personal_os.config import get_settings
        settings = get_settings()
        if os.path.exists(settings.GOOGLE_CALENDAR_TOKEN_PATH):
            gcal_client = GoogleCalendarClient()
        else:
            gcal_client = None

    if long_term_store is None:
        long_term_store = LongTermStore()

    # 1. Attempt to fetch from Redis cache if not bypassed
    if not bypass_cache:
        try:
            cached_entry = await redis_store.get_entry(cache_key)
            if cached_entry:
                logger.info("Context snapshot cache hit.", cache_key=cache_key)
                return ContextSnapshot.model_validate(cached_entry.value)
        except Exception as e:
            logger.warning(
                "Failed to read context snapshot from Redis cache.", error=str(e)
            )

    logger.info(
        "Context snapshot cache miss or bypassed. Building context...",
        cache_key=cache_key,
    )

    now = datetime.datetime.now(datetime.timezone.utc)
    time_min = now.replace(hour=0, minute=0, second=0, microsecond=0)
    time_max = time_min + datetime.timedelta(days=lookahead_days + 1)

    # 2. Fetch Calendar Events
    events: list[CalendarEvent] = []
    if gcal_client is not None:
        try:
            events = await gcal_client.list_events(time_min, time_max)
        except Exception as e:
            logger.warning(
                "Failed to fetch calendar events during context build. Proceeding with empty calendar.",
                error=str(e),
            )


    # 3. Pull Database Structures (Tasks, Goals, Commitments)
    tasks: list[Task] = []
    goals: list[Goal] = []
    commitments: list[Commitment] = []
    relevant_memories: dict[str, list[MemorySnapshot]] = {}

    if db_session is not None:
        try:
            # Active tasks: todo or in_progress status
            tasks_result = await db_session.execute(
                select(Task).where(Task.status.in_(["todo", "in_progress"]))
            )
            tasks = list(tasks_result.scalars().all())

            # Active goals: active status
            goals_result = await db_session.execute(
                select(Goal).where(Goal.status == "active")
            )
            goals = list(goals_result.scalars().all())

            # Active commitments: pending status
            commitments_result = await db_session.execute(
                select(Commitment).where(Commitment.status == "pending")
            )
            commitments = list(commitments_result.scalars().all())

            # Fetch relevant long-term memories for each active goal
            for goal in goals:
                try:
                    scored_memories = await long_term_store.retrieve_relevant(
                        session=db_session,
                        query=goal.title,
                        memory_types=[
                            MemoryType.goal,
                            MemoryType.reflection,
                            MemoryType.outcome,
                            MemoryType.preference,
                        ],
                        top_k=3,
                        recency_weight=0.3,
                    )
                    relevant_memories[str(goal.id)] = [
                        MemorySnapshot(
                            id=str(m.record.id),
                            content=m.record.content,
                            memory_type=m.record.memory_type.value,
                            source=m.record.source,
                            similarity_score=m.similarity_score,
                            recency_score=m.recency_score,
                            blended_score=m.blended_score,
                        )
                        for m in scored_memories
                    ]
                except Exception as e:
                    logger.warning(
                        "Failed to retrieve long-term memories for goal.",
                        goal_id=str(goal.id),
                        error=str(e),
                    )

        except Exception as e:
            logger.error("Failed to query active items from Postgres.", error=str(e))

    # 4. Synthesize conflicts and free blocks
    conflicts = detect_conflicts(events)
    free_blocks = detect_free_blocks(
        events=events,
        work_hours_start=datetime.time(9, 0),
        work_hours_end=datetime.time(17, 0),
        min_block_minutes=30,
        start_date=time_min.date(),
        end_date=(time_min + datetime.timedelta(days=lookahead_days)).date(),
    )

    # 5. Populate Snapshots
    snapshot = ContextSnapshot(
        as_of_timestamp=now,
        calendar_events=events,
        active_tasks=[
            TaskSnapshot(
                id=str(t.id),
                title=t.title,
                description=t.description,
                status=t.status,
                priority=t.priority,
                due_date=t.due_date,
                created_at=t.created_at,
                updated_at=t.updated_at,
            )
            for t in tasks
        ],
        active_goals=[
            GoalSnapshot(
                id=str(g.id),
                title=g.title,
                description=g.description,
                status=g.status,
                priority=g.priority,
                target_date=g.target_date,
                created_at=g.created_at,
                updated_at=g.updated_at,
            )
            for g in goals
        ],
        active_commitments=[
            CommitmentSnapshot(
                id=str(c.id),
                title=c.title,
                description=c.description,
                committed_to=c.committed_to,
                deadline=c.deadline,
                status=c.status,
                created_at=c.created_at,
                updated_at=c.updated_at,
            )
            for c in commitments
        ],
        relevant_long_term_memories=relevant_memories,
        detected_calendar_conflicts=conflicts,
        detected_free_blocks=free_blocks,
    )

    # 6. Save in Redis short-term cache
    try:
        entry = WorkingMemoryEntry(
            key=cache_key,
            value=snapshot.model_dump(),
            ttl_seconds=ttl_seconds,
        )
        await redis_store.set_entry(entry)
        logger.info(
            "Context snapshot written to Redis cache successfully.", cache_key=cache_key
        )
    except Exception as e:
        logger.warning("Failed to cache context snapshot to Redis.", error=str(e))

    return snapshot
