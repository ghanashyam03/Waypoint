from typing import Any

from personal_os.agents.base import BaseAgent
from personal_os.agents.context_agent import ContextAgent
from personal_os.agents.prioritization_agent import PrioritizationAgent
from personal_os.agents.reflection_agent import ReflectionAgent
from personal_os.agents.risk_agent import RiskAgent
from personal_os.agents.schedule_agent import ScheduleAgent
from personal_os.memory.context_builder import ContextSnapshot
from personal_os.reasoning.models import Recommendation, ScheduleBlock
from sqlalchemy.ext.asyncio import AsyncSession


class Coordinator(BaseAgent):
    """Coordinator: sequences agent operations and handles partial execution failures gracefully."""

    def __init__(
        self,
        llm_provider: Any = None,
        settings: Any = None,
        context_agent: ContextAgent | None = None,
        prioritization_agent: PrioritizationAgent | None = None,
        risk_agent: RiskAgent | None = None,
        schedule_agent: ScheduleAgent | None = None,
        reflection_agent: ReflectionAgent | None = None,
    ) -> None:
        self.context_agent = context_agent or ContextAgent()
        self.prioritization_agent = prioritization_agent or PrioritizationAgent(
            llm_provider=llm_provider, settings=settings
        )
        self.risk_agent = risk_agent or RiskAgent(settings=settings)
        self.schedule_agent = schedule_agent or ScheduleAgent()
        self.reflection_agent = reflection_agent or ReflectionAgent(
            llm_provider=llm_provider, settings=settings
        )

    async def run(
        self,
        snapshot: ContextSnapshot,
        db_session: AsyncSession | None = None,
        long_term_store: Any = None,
        **kwargs: Any,
    ) -> Recommendation:
        """Sequences all specialist agents and handles partial agent errors."""
        degraded = False
        degraded_notes = []

        # 1. Context Normalization
        try:
            normalized_snapshot = await self.context_agent.execute(snapshot)
        except Exception as e:
            normalized_snapshot = snapshot
            degraded = True
            degraded_notes.append(f"ContextAgent failed: {str(e)}")

        # 2. Prioritization
        prioritized_items = []
        try:
            prioritized_items = await self.prioritization_agent.execute(
                normalized_snapshot
            )
        except Exception as e:
            degraded = True
            degraded_notes.append(f"PrioritizationAgent failed: {str(e)}")

        # 3. Risk Assessment
        risk_items = []
        try:
            risk_items = await self.risk_agent.execute(normalized_snapshot)
        except Exception as e:
            degraded = True
            degraded_notes.append(f"RiskAgent failed: {str(e)}")

        # 4. Focus Schedule Fitting
        schedule_blocks = []
        unscheduled_items = []
        try:
            schedule_blocks, unscheduled_items = await self.schedule_agent.execute(
                normalized_snapshot, prioritized_items=prioritized_items
            )
        except Exception as e:
            degraded = True
            degraded_notes.append(f"ScheduleAgent failed: {str(e)}")
            unscheduled_items = prioritized_items

        calendar_blocks = [
            ScheduleBlock(
                item_id=event.id,
                item_type="calendar_event",
                title=event.title,
                start_time=event.start,
                end_time=event.end,
                duration_minutes=max(
                    0, int((event.end - event.start).total_seconds() // 60)
                ),
            )
            for event in normalized_snapshot.calendar_events
            if event.start.date() == normalized_snapshot.as_of_timestamp.date()
        ]

        # 5. Reflection Memory Logging
        try:
            await self.reflection_agent.execute(
                normalized_snapshot,
                prioritized_items=prioritized_items,
                db_session=db_session,
                long_term_store=long_term_store,
            )
        except Exception as e:
            degraded = True
            degraded_notes.append(f"ReflectionAgent failed: {str(e)}")

        return Recommendation(
            as_of_timestamp=normalized_snapshot.as_of_timestamp,
            prioritized_items=prioritized_items,
            risk_items=risk_items,
            schedule=sorted(
                [*schedule_blocks, *calendar_blocks],
                key=lambda block: block.start_time,
            ),
            unscheduled_items=unscheduled_items,
            degraded=degraded,
            degraded_note="; ".join(degraded_notes) if degraded_notes else None,
        )
