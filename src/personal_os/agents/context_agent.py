import datetime
from typing import Any

from personal_os.agents.base import BaseAgent
from personal_os.memory.context_builder import (
    CommitmentSnapshot,
    ContextSnapshot,
    GoalSnapshot,
    TaskSnapshot,
)


class ContextAgent(BaseAgent):
    """Context Agent: normalizes and cleans the ContextSnapshot for downstream agent consumption."""

    async def run(self, snapshot: ContextSnapshot, **kwargs: Any) -> ContextSnapshot:
        """Processes and returns a cleaned, normalized copy of the ContextSnapshot."""
        cleaned_tasks: list[TaskSnapshot] = []
        for task in snapshot.active_tasks:
            # Only process active statuses
            if task.status.lower() not in ["todo", "in_progress"]:
                continue

            # Normalize title and priority
            cleaned_tasks.append(
                TaskSnapshot(
                    id=task.id,
                    title=task.title.strip(),
                    description=task.description.strip() if task.description else None,
                    status=task.status.lower(),
                    priority=task.priority.lower().strip(),
                    due_date=self._normalize_tz(task.due_date),
                    created_at=self._normalize_tz(task.created_at),
                    updated_at=self._normalize_tz(task.updated_at),
                )
            )

        cleaned_goals: list[GoalSnapshot] = []
        for goal in snapshot.active_goals:
            if goal.status.lower() != "active":
                continue
            cleaned_goals.append(
                GoalSnapshot(
                    id=goal.id,
                    title=goal.title.strip(),
                    description=goal.description.strip() if goal.description else None,
                    status=goal.status.lower(),
                    priority=goal.priority.lower().strip(),
                    target_date=self._normalize_tz(goal.target_date),
                    created_at=self._normalize_tz(goal.created_at),
                    updated_at=self._normalize_tz(goal.updated_at),
                )
            )

        cleaned_commitments: list[CommitmentSnapshot] = []
        for commitment in snapshot.active_commitments:
            if commitment.status.lower() != "pending":
                continue
            cleaned_commitments.append(
                CommitmentSnapshot(
                    id=commitment.id,
                    title=commitment.title.strip(),
                    description=commitment.description.strip()
                    if commitment.description
                    else None,
                    committed_to=commitment.committed_to.strip()
                    if commitment.committed_to
                    else None,
                    deadline=self._normalize_tz(commitment.deadline),
                    status=commitment.status.lower(),
                    created_at=self._normalize_tz(commitment.created_at),
                    updated_at=self._normalize_tz(commitment.updated_at),
                )
            )

        return ContextSnapshot(
            as_of_timestamp=self._normalize_tz(snapshot.as_of_timestamp)
            or datetime.datetime.now(datetime.timezone.utc),
            calendar_events=snapshot.calendar_events,
            active_tasks=cleaned_tasks,
            active_goals=cleaned_goals,
            active_commitments=cleaned_commitments,
            relevant_long_term_memories=snapshot.relevant_long_term_memories,
            detected_calendar_conflicts=snapshot.detected_calendar_conflicts,
            detected_free_blocks=snapshot.detected_free_blocks,
        )

    def _normalize_tz(self, dt: datetime.datetime | None) -> datetime.datetime | None:
        """Helper to ensure dates are timezone-aware in UTC."""
        if dt is None:
            return None
        if dt.tzinfo is None:
            return dt.replace(tzinfo=datetime.timezone.utc)
        return dt.astimezone(datetime.timezone.utc)
