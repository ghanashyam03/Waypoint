import datetime
from typing import Any

from personal_os.agents.base import BaseAgent
from personal_os.config import Settings, get_settings
from personal_os.memory.context_builder import ContextSnapshot
from personal_os.reasoning.decision_engine import parse_effort_hours
from personal_os.reasoning.models import RiskItem


class RiskAgent(BaseAgent):
    """Risk Agent: analyzes deadlines, commitments, and goals to surface at-risk focus areas."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    async def run(self, snapshot: ContextSnapshot, **kwargs: Any) -> list[RiskItem]:
        """Runs rule-based checks on the context to compile a list of risks."""
        now = snapshot.as_of_timestamp or datetime.datetime.now(datetime.timezone.utc)
        if now.tzinfo is None:
            now = now.replace(tzinfo=datetime.timezone.utc)

        risks: list[RiskItem] = []

        # 1. Commitments Untouched
        # Untouched commitments for > NEGLECT_DAYS_THRESHOLD days
        for commitment in snapshot.active_commitments:
            ref_time = commitment.updated_at or commitment.created_at or now
            if ref_time.tzinfo is None:
                ref_time = ref_time.replace(tzinfo=datetime.timezone.utc)

            days_elapsed = (now - ref_time).total_seconds() / 86400.0
            if days_elapsed > self.settings.NEGLECT_DAYS_THRESHOLD:
                risks.append(
                    RiskItem(
                        item_id=commitment.id,
                        item_type="commitment",
                        title=commitment.title,
                        severity="medium",
                        reason=f"Commitment has been untouched for {days_elapsed:.1f} days (threshold is {self.settings.NEGLECT_DAYS_THRESHOLD} days).",
                    )
                )

        # 2. Deadlines with Insufficient Remaining Free Time
        # Sum all detected free blocks to get total available focus time
        total_free_minutes = sum(
            b.duration_minutes for b in snapshot.detected_free_blocks
        )
        total_free_hours = total_free_minutes / 60.0

        for task in snapshot.active_tasks:
            if not task.due_date:
                continue

            due_date = task.due_date
            if due_date.tzinfo is None:
                due_date = due_date.replace(tzinfo=datetime.timezone.utc)

            hours_until_due = (due_date - now).total_seconds() / 3600.0
            days_until_due = hours_until_due / 24.0

            # Only check deadlines within the risk window
            if 0 < days_until_due <= self.settings.RISK_WINDOW_DAYS:
                effort_hours = parse_effort_hours(task.title, task.description)

                # Risk trigger: effort required exceeds total free time available in calendar
                if effort_hours > total_free_hours:
                    risks.append(
                        RiskItem(
                            item_id=task.id,
                            item_type="task",
                            title=task.title,
                            severity="high",
                            reason=(
                                f"Deadline in {days_until_due:.1f} days. Requires {effort_hours:.1f} hours of effort, "
                                f"but only {total_free_hours:.1f} hours of focus time remain in the calendar."
                            ),
                        )
                    )

        # 3. Goals with zero linked task activity
        # Checks if active tasks matching goal text have not been updated within GOAL_INACTIVITY_DAYS
        for goal in snapshot.active_goals:
            matched_tasks = []
            goal_title_lower = goal.title.lower()

            for task in snapshot.active_tasks:
                if goal_title_lower in f"{task.title} {task.description or ''}".lower():
                    matched_tasks.append(task)

            if not matched_tasks:
                risks.append(
                    RiskItem(
                        item_id=goal.id,
                        item_type="goal",
                        title=goal.title,
                        severity="low",
                        reason="Goal has no active tasks linked to it in the current context.",
                    )
                )
            else:
                # Find most recent update time
                last_update = None
                for task in matched_tasks:
                    task_ref = task.updated_at or task.created_at
                    if task_ref:
                        if task_ref.tzinfo is None:
                            task_ref = task_ref.replace(tzinfo=datetime.timezone.utc)
                        if last_update is None or task_ref > last_update:
                            last_update = task_ref

                if last_update:
                    days_inactive = (now - last_update).total_seconds() / 86400.0
                    if days_inactive > self.settings.GOAL_INACTIVITY_DAYS:
                        risks.append(
                            RiskItem(
                                item_id=goal.id,
                                item_type="goal",
                                title=goal.title,
                                severity="medium",
                                reason=(
                                    f"Goal has zero active task activity in the last {days_inactive:.1f} days "
                                    f"(threshold is {self.settings.GOAL_INACTIVITY_DAYS} days)."
                                ),
                            )
                        )

        return risks
