import datetime

from personal_os.integrations.google_calendar.client import CalendarEvent
from pydantic import BaseModel, Field


class ConflictPair(BaseModel):
    """Pydantic model representing a pair of overlapping calendar events."""

    event_a: CalendarEvent = Field(..., description="First event in conflict")
    event_b: CalendarEvent = Field(..., description="Second event in conflict")


class FreeBlock(BaseModel):
    """Pydantic model representing a contiguous free time block in work hours."""

    start: datetime.datetime = Field(
        ..., description="Start of free block (timezone-aware)"
    )
    end: datetime.datetime = Field(
        ..., description="End of free block (timezone-aware)"
    )
    duration_minutes: int = Field(..., description="Duration of the block in minutes")


def detect_conflicts(events: list[CalendarEvent]) -> list[ConflictPair]:
    """Identifies overlapping events.

    All-day events are excluded because they are full-day boundaries/OOO markers
    and do not block specific hourly intervals on the calendar grid.
    """
    # 1. Filter out all-day events and cancelled events
    active_events = [
        e for e in events if not e.is_all_day and e.status.lower() != "cancelled"
    ]

    # 2. Sort active events by start time, and then by end time
    active_events.sort(key=lambda x: (x.start, x.end))

    conflicts: list[ConflictPair] = []

    # 3. Double loop to find all overlaps
    n = len(active_events)
    for i in range(n):
        for j in range(i + 1, n):
            event_a = active_events[i]
            event_b = active_events[j]

            # If event_b starts before event_a ends, they overlap
            if event_b.start < event_a.end:
                conflicts.append(ConflictPair(event_a=event_a, event_b=event_b))
            else:
                # Since events are sorted by start time, once event_b starts
                # after or when event_a ends, no subsequent event can overlap event_a.
                break

    return conflicts


def detect_free_blocks(
    events: list[CalendarEvent],
    work_hours_start: datetime.time = datetime.time(9, 0),
    work_hours_end: datetime.time = datetime.time(17, 0),
    min_block_minutes: int = 30,
    start_date: datetime.date | None = None,
    end_date: datetime.date | None = None,
) -> list[FreeBlock]:
    """Segments daily work hours into candidate focus times.

    Excludes all-day events. Clips all overlapping timed events on each day,
    merges them to compute busy intervals, and yields empty spaces of size
    >= min_block_minutes.

    If start_date/end_date are not provided, they are inferred from the events' dates.
    """
    # Filter active, non-all-day events
    active_events = [
        e for e in events if not e.is_all_day and e.status.lower() != "cancelled"
    ]

    if not start_date or not end_date:
        if not events:
            # If no events and no dates, default to today
            today = datetime.datetime.now(datetime.timezone.utc).date()
            start_date = today
            end_date = today
        else:
            # Infer from events
            start_date = min(e.start.date() for e in events)
            end_date = max(e.end.date() for e in events)

    # Resolve timezone (prefer event tz, default to UTC)
    tz: datetime.tzinfo = datetime.timezone.utc
    for e in active_events:
        if e.start.tzinfo:
            tz = e.start.tzinfo
            break

    free_blocks: list[FreeBlock] = []

    # Iterate over every date in the range
    current_date = start_date
    while current_date <= end_date:
        # Define work hours for the day
        day_start = datetime.datetime.combine(current_date, work_hours_start, tzinfo=tz)
        day_end = datetime.datetime.combine(current_date, work_hours_end, tzinfo=tz)

        # 1. Filter events that overlap with today's work hours
        day_events = []
        for e in active_events:
            # Check if event overlaps with day_start to day_end
            if e.start < day_end and e.end > day_start:
                # Clip event boundaries to work hours for calculation
                clipped_start = max(e.start, day_start)
                clipped_end = min(e.end, day_end)
                if clipped_start < clipped_end:
                    day_events.append((clipped_start, clipped_end))

        # 2. Merge overlapping busy intervals
        day_events.sort(key=lambda x: x[0])
        busy_intervals: list[tuple[datetime.datetime, datetime.datetime]] = []
        for start, end in day_events:
            if not busy_intervals:
                busy_intervals.append((start, end))
            else:
                last_start, last_end = busy_intervals[-1]
                if start <= last_end:
                    # Overlapping or back-to-back: merge
                    busy_intervals[-1] = (last_start, max(last_end, end))
                else:
                    busy_intervals.append((start, end))

        # 3. Extract free blocks between busy intervals
        current_time = day_start
        for start, end in busy_intervals:
            if start > current_time:
                duration = int((start - current_time).total_seconds() / 60)
                if duration >= min_block_minutes:
                    free_blocks.append(
                        FreeBlock(
                            start=current_time, end=start, duration_minutes=duration
                        )
                    )
            current_time = max(current_time, end)

        # Gap after the last event to day_end
        if day_end > current_time:
            duration = int((day_end - current_time).total_seconds() / 60)
            if duration >= min_block_minutes:
                free_blocks.append(
                    FreeBlock(
                        start=current_time, end=day_end, duration_minutes=duration
                    )
                )

        current_date += datetime.timedelta(days=1)

    return free_blocks


ZOOM_OUT_TODO = """
# TODO(prompt-3): Allow users to define custom work hours preferences per weekday.
"""
