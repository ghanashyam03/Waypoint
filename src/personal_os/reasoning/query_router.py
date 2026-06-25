from typing import Any, cast

from personal_os.agents.context_agent import ContextAgent
from personal_os.agents.coordinator import Coordinator
from personal_os.agents.prioritization_agent import PrioritizationAgent
from personal_os.agents.risk_agent import RiskAgent
from personal_os.agents.schedule_agent import ScheduleAgent
from personal_os.config import Settings
from personal_os.integrations.google_calendar import GoogleCalendarClient
from personal_os.memory.context_builder import ContextSnapshot, build_context_snapshot
from personal_os.memory.long_term_store import LongTermStore
from personal_os.memory.short_term_store import ShortTermStore
from personal_os.reasoning.models import (
    PriorityItem,
    Recommendation,
    RiskItem,
    ScheduleBlock,
)
from sqlalchemy.ext.asyncio import AsyncSession


async def focus_today(
    user_id: str,
    db_session: AsyncSession | None = None,
    redis_store: ShortTermStore | None = None,
    gcal_client: GoogleCalendarClient | None = None,
    long_term_store: LongTermStore | None = None,
    llm_provider: Any = None,
    settings: Settings | None = None,
) -> Recommendation:
    """Gets the consolidated focus recommendations and schedule for today."""
    snapshot = await build_context_snapshot(
        user_id=user_id,
        lookahead_days=1,
        bypass_cache=True,
        db_session=db_session,
        redis_store=redis_store,
        gcal_client=gcal_client,
        long_term_store=long_term_store,
    )
    coordinator = Coordinator(llm_provider=llm_provider, settings=settings)
    res = await coordinator.execute(
        snapshot, db_session=db_session, long_term_store=long_term_store
    )
    return cast(Recommendation, res)


async def focus_this_week(
    user_id: str,
    db_session: AsyncSession | None = None,
    redis_store: ShortTermStore | None = None,
    gcal_client: GoogleCalendarClient | None = None,
    long_term_store: LongTermStore | None = None,
    llm_provider: Any = None,
    settings: Settings | None = None,
) -> Recommendation:
    """Gets the consolidated focus recommendations and schedule for this week (7 days)."""
    snapshot = await build_context_snapshot(
        user_id=user_id,
        lookahead_days=7,
        bypass_cache=True,
        db_session=db_session,
        redis_store=redis_store,
        gcal_client=gcal_client,
        long_term_store=long_term_store,
    )
    coordinator = Coordinator(llm_provider=llm_provider, settings=settings)
    res = await coordinator.execute(
        snapshot, db_session=db_session, long_term_store=long_term_store
    )
    return cast(Recommendation, res)


async def what_am_i_neglecting(
    user_id: str,
    db_session: AsyncSession | None = None,
    redis_store: ShortTermStore | None = None,
    gcal_client: GoogleCalendarClient | None = None,
    long_term_store: LongTermStore | None = None,
    settings: Settings | None = None,
) -> list[RiskItem]:
    """Retrieves list of items that are neglected (commitments or tasks untouched)."""
    snapshot = await build_context_snapshot(
        user_id=user_id,
        lookahead_days=7,
        db_session=db_session,
        redis_store=redis_store,
        gcal_client=gcal_client,
        long_term_store=long_term_store,
    )
    context_agent = ContextAgent()
    risk_agent = RiskAgent(settings=settings)

    cleaned_snapshot = cast(ContextSnapshot, await context_agent.execute(snapshot))
    risks = cast(list[RiskItem], await risk_agent.execute(cleaned_snapshot))

    # Filter for neglect (untouched or inactive)
    return [
        r
        for r in risks
        if "untouched" in r.reason.lower() or "inactive" in r.reason.lower()
    ]


async def at_risk_deadlines(
    user_id: str,
    db_session: AsyncSession | None = None,
    redis_store: ShortTermStore | None = None,
    gcal_client: GoogleCalendarClient | None = None,
    long_term_store: LongTermStore | None = None,
    settings: Settings | None = None,
) -> list[RiskItem]:
    """Retrieves list of deadlines that are at risk of missing due to time constraints."""
    snapshot = await build_context_snapshot(
        user_id=user_id,
        lookahead_days=7,
        db_session=db_session,
        redis_store=redis_store,
        gcal_client=gcal_client,
        long_term_store=long_term_store,
    )
    context_agent = ContextAgent()
    risk_agent = RiskAgent(settings=settings)

    cleaned_snapshot = cast(ContextSnapshot, await context_agent.execute(snapshot))
    risks = cast(list[RiskItem], await risk_agent.execute(cleaned_snapshot))

    # Filter for deadline risks
    return [r for r in risks if "deadline" in r.reason.lower()]


async def what_should_i_do_next(
    user_id: str,
    db_session: AsyncSession | None = None,
    redis_store: ShortTermStore | None = None,
    gcal_client: GoogleCalendarClient | None = None,
    long_term_store: LongTermStore | None = None,
    llm_provider: Any = None,
    settings: Settings | None = None,
) -> ScheduleBlock | PriorityItem | None:
    """Returns the immediate next block in schedule, or top prioritized item if unscheduled."""
    snapshot = await build_context_snapshot(
        user_id=user_id,
        lookahead_days=1,
        db_session=db_session,
        redis_store=redis_store,
        gcal_client=gcal_client,
        long_term_store=long_term_store,
    )
    context_agent = ContextAgent()
    prioritization_agent = PrioritizationAgent(
        llm_provider=llm_provider, settings=settings
    )
    schedule_agent = ScheduleAgent()

    cleaned_snapshot = cast(ContextSnapshot, await context_agent.execute(snapshot))
    prioritized = cast(
        list[PriorityItem], await prioritization_agent.execute(cleaned_snapshot)
    )

    if not prioritized:
        return None

    schedule_res = await schedule_agent.execute(
        cleaned_snapshot, prioritized_items=prioritized
    )
    schedule, _ = cast(tuple[list[ScheduleBlock], list[PriorityItem]], schedule_res)

    if schedule:
        # Return block that starts first
        return sorted(schedule, key=lambda x: x.start_time)[0]

    return prioritized[0]


async def whats_blocking_progress(
    user_id: str,
    db_session: AsyncSession | None = None,
    redis_store: ShortTermStore | None = None,
    gcal_client: GoogleCalendarClient | None = None,
    long_term_store: LongTermStore | None = None,
    settings: Settings | None = None,
) -> list[RiskItem]:
    """Identifies blockers like active goals lacking recent task updates."""
    snapshot = await build_context_snapshot(
        user_id=user_id,
        lookahead_days=7,
        db_session=db_session,
        redis_store=redis_store,
        gcal_client=gcal_client,
        long_term_store=long_term_store,
    )
    context_agent = ContextAgent()
    risk_agent = RiskAgent(settings=settings)

    cleaned_snapshot = cast(ContextSnapshot, await context_agent.execute(snapshot))
    risks = cast(list[RiskItem], await risk_agent.execute(cleaned_snapshot))

    # Filter for goal inactivity or lacking tasks
    return [r for r in risks if r.item_type == "goal"]


async def forgotten_commitments(
    user_id: str,
    db_session: AsyncSession | None = None,
    redis_store: ShortTermStore | None = None,
    gcal_client: GoogleCalendarClient | None = None,
    long_term_store: LongTermStore | None = None,
    settings: Settings | None = None,
) -> list[RiskItem]:
    """Lists pending commitments untouched for longer than threshold."""
    snapshot = await build_context_snapshot(
        user_id=user_id,
        lookahead_days=7,
        db_session=db_session,
        redis_store=redis_store,
        gcal_client=gcal_client,
        long_term_store=long_term_store,
    )
    context_agent = ContextAgent()
    risk_agent = RiskAgent(settings=settings)

    cleaned_snapshot = cast(ContextSnapshot, await context_agent.execute(snapshot))
    risks = cast(list[RiskItem], await risk_agent.execute(cleaned_snapshot))

    # Filter specifically for commitment items
    return [r for r in risks if r.item_type == "commitment"]
