"""REST endpoints exposing the seven reasoning/recommendation entry points."""

from typing import Any

from fastapi import APIRouter, Depends
from personal_os.api.deps import (
    get_current_user,
    get_db,
    get_gcal_client,
    get_llm_provider,
    get_long_term_store,
    get_short_term_store,
)
from personal_os.core.logging import get_logger
from personal_os.memory.long_term_store import LongTermStore
from personal_os.memory.short_term_store import ShortTermStore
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
from sqlalchemy.ext.asyncio import AsyncSession

logger = get_logger(__name__)
router = APIRouter(prefix="/api/recommendations", tags=["Recommendations"])


@router.get(
    "/focus-today",
    response_model=Recommendation,
    summary="Today's Focus",
    description=(
        "Run the full multi-agent reasoning pipeline for today (1-day lookahead). "
        "Returns prioritized items, risks, today's schedule, and unscheduled high-priority tasks. "
        "Each recommendation includes reasoning_factors for transparent 'Why?' explanation."
    ),
)
async def get_focus_today(
    user_id: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis: ShortTermStore = Depends(get_short_term_store),
    llm: Any = Depends(get_llm_provider),
    long_term: LongTermStore = Depends(get_long_term_store),
    gcal: Any = Depends(get_gcal_client),
) -> Recommendation:
    logger.info("focus_today request received.", user_id=user_id)
    return await focus_today(
        user_id=user_id,
        db_session=db,
        redis_store=redis,
        gcal_client=gcal,
        long_term_store=long_term,
        llm_provider=llm,
    )


@router.get(
    "/focus-week",
    response_model=Recommendation,
    summary="This Week's Focus",
    description=(
        "Run the full reasoning pipeline with a 7-day lookahead. "
        "Returns prioritized items and schedule for the entire week."
    ),
)
async def get_focus_week(
    user_id: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis: ShortTermStore = Depends(get_short_term_store),
    llm: Any = Depends(get_llm_provider),
    long_term: LongTermStore = Depends(get_long_term_store),
    gcal: Any = Depends(get_gcal_client),
) -> Recommendation:
    logger.info("focus_this_week request received.", user_id=user_id)
    return await focus_this_week(
        user_id=user_id,
        db_session=db,
        redis_store=redis,
        gcal_client=gcal,
        long_term_store=long_term,
        llm_provider=llm,
    )


@router.get(
    "/neglecting",
    response_model=list[RiskItem],
    summary="What Am I Neglecting?",
    description=(
        "Returns items (tasks, commitments, goals) that have been untouched or inactive "
        "beyond their neglect thresholds."
    ),
)
async def get_neglecting(
    user_id: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis: ShortTermStore = Depends(get_short_term_store),
    long_term: LongTermStore = Depends(get_long_term_store),
    gcal: Any = Depends(get_gcal_client),
) -> list[RiskItem]:
    logger.info("what_am_i_neglecting request received.", user_id=user_id)
    return await what_am_i_neglecting(
        user_id=user_id,
        db_session=db,
        redis_store=redis,
        gcal_client=gcal,
        long_term_store=long_term,
    )


@router.get(
    "/at-risk",
    response_model=list[RiskItem],
    summary="At-Risk Deadlines",
    description=(
        "Returns tasks and commitments with deadlines within the risk window "
        "that are likely to be missed given current capacity."
    ),
)
async def get_at_risk(
    user_id: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis: ShortTermStore = Depends(get_short_term_store),
    long_term: LongTermStore = Depends(get_long_term_store),
    gcal: Any = Depends(get_gcal_client),
) -> list[RiskItem]:
    logger.info("at_risk_deadlines request received.", user_id=user_id)
    return await at_risk_deadlines(
        user_id=user_id,
        db_session=db,
        redis_store=redis,
        gcal_client=gcal,
        long_term_store=long_term,
    )


@router.get(
    "/next-action",
    response_model=ScheduleBlock | PriorityItem | None,
    summary="What Should I Do Next?",
    description=(
        "Returns the immediate next action: either the first scheduled block for today "
        "or the top-ranked unscheduled priority item."
    ),
)
async def get_next_action(
    user_id: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis: ShortTermStore = Depends(get_short_term_store),
    llm: Any = Depends(get_llm_provider),
    long_term: LongTermStore = Depends(get_long_term_store),
    gcal: Any = Depends(get_gcal_client),
) -> ScheduleBlock | PriorityItem | None:
    logger.info("what_should_i_do_next request received.", user_id=user_id)
    return await what_should_i_do_next(
        user_id=user_id,
        db_session=db,
        redis_store=redis,
        gcal_client=gcal,
        long_term_store=long_term,
        llm_provider=llm,
    )


@router.get(
    "/blockers",
    response_model=list[RiskItem],
    summary="What's Blocking Progress?",
    description=(
        "Returns active goals that lack recent task activity, indicating stalled progress."
    ),
)
async def get_blockers(
    user_id: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis: ShortTermStore = Depends(get_short_term_store),
    long_term: LongTermStore = Depends(get_long_term_store),
    gcal: Any = Depends(get_gcal_client),
) -> list[RiskItem]:
    logger.info("whats_blocking_progress request received.", user_id=user_id)
    return await whats_blocking_progress(
        user_id=user_id,
        db_session=db,
        redis_store=redis,
        gcal_client=gcal,
        long_term_store=long_term,
    )


@router.get(
    "/forgotten-commitments",
    response_model=list[RiskItem],
    summary="Forgotten Commitments",
    description=(
        "Returns pending commitments that have not been updated within the neglect threshold. "
        "These are things you promised to someone else that may have slipped your mind."
    ),
)
async def get_forgotten_commitments(
    user_id: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    redis: ShortTermStore = Depends(get_short_term_store),
    long_term: LongTermStore = Depends(get_long_term_store),
    gcal: Any = Depends(get_gcal_client),
) -> list[RiskItem]:
    logger.info("forgotten_commitments request received.", user_id=user_id)
    return await forgotten_commitments(
        user_id=user_id,
        db_session=db,
        redis_store=redis,
        gcal_client=gcal,
        long_term_store=long_term,
    )
