import datetime
from dataclasses import dataclass
from typing import Any

from personal_os.agents.base import BaseAgent
from personal_os.memory.context_builder import ContextSnapshot
from personal_os.reasoning.decision_engine import parse_effort_hours
from personal_os.reasoning.models import PriorityItem, ScheduleBlock


@dataclass
class _BlockAlloc:
    start: datetime.datetime
    end: datetime.datetime
    remaining_minutes: int
    current_offset_minutes: int = 0


class ScheduleAgent(BaseAgent):
    """Schedule Agent: schedules prioritized focus tasks into detected calendar free blocks."""

    async def run(
        self,
        snapshot: ContextSnapshot,
        prioritized_items: list[PriorityItem] | None = None,
        **kwargs: Any,
    ) -> tuple[list[ScheduleBlock], list[PriorityItem]]:
        """Schedules tasks by packing them into available free time slots.

        Returns a tuple: (list[ScheduleBlock], list[PriorityItem] representing unscheduled items).
        """
        if not prioritized_items:
            return [], []

        # Sort free blocks chronologically by start time
        free_blocks = sorted(snapshot.detected_free_blocks, key=lambda x: x.start)

        # Track remaining time in each free block using typed dataclass
        block_allocations = [
            _BlockAlloc(
                start=b.start,
                end=b.end,
                remaining_minutes=b.duration_minutes,
                current_offset_minutes=0,
            )
            for b in free_blocks
        ]

        scheduled_blocks: list[ScheduleBlock] = []
        unscheduled_items: list[PriorityItem] = []

        # Process prioritized items in order of rank
        for item in prioritized_items:
            # Retrieve effort estimate for task/commitment
            task = next(
                (t for t in snapshot.active_tasks if str(t.id) == item.item_id), None
            )
            comm = next(
                (c for c in snapshot.active_commitments if str(c.id) == item.item_id),
                None,
            )
            title = task.title if task else (comm.title if comm else item.title)
            desc = task.description if task else (comm.description if comm else None)

            effort_hours = parse_effort_hours(title, desc)
            effort_mins = int(effort_hours * 60.0)

            scheduled = False
            for alloc in block_allocations:
                if effort_mins <= alloc.remaining_minutes:
                    # Schedule it inside this block
                    task_start = alloc.start + datetime.timedelta(
                        minutes=alloc.current_offset_minutes
                    )
                    task_end = task_start + datetime.timedelta(minutes=effort_mins)

                    scheduled_blocks.append(
                        ScheduleBlock(
                            item_id=item.item_id,
                            item_type=item.item_type,
                            title=title,
                            start_time=task_start,
                            end_time=task_end,
                            duration_minutes=effort_mins,
                        )
                    )

                    # Update block cursors
                    alloc.current_offset_minutes += effort_mins
                    alloc.remaining_minutes -= effort_mins
                    scheduled = True
                    break

            if not scheduled:
                # If we couldn't schedule it, add it to the unscheduled list
                unscheduled_items.append(item)

        return scheduled_blocks, unscheduled_items
