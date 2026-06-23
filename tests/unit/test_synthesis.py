import datetime

from personal_os.integrations.google_calendar.client import CalendarEvent
from personal_os.integrations.google_calendar.synthesis import (
    detect_conflicts,
    detect_free_blocks,
)


def make_event(
    id_val: str,
    title: str,
    start: datetime.datetime,
    end: datetime.datetime,
    is_all_day: bool = False,
) -> CalendarEvent:
    return CalendarEvent(
        id=id_val,
        title=title,
        start=start,
        end=end,
        attendees=[],
        location=None,
        description=None,
        is_all_day=is_all_day,
        status="confirmed",
    )


def test_conflict_detection_basic_and_all_day() -> None:
    """Verifies that overlaps are detected, but all-day events are ignored."""
    tz = datetime.timezone.utc
    day = datetime.date(2026, 6, 24)

    # 1. Back-to-back events (no conflict)
    evt1 = make_event(
        "e1",
        "Meeting A",
        datetime.datetime.combine(day, datetime.time(9, 0), tzinfo=tz),
        datetime.datetime.combine(day, datetime.time(10, 0), tzinfo=tz),
    )
    evt2 = make_event(
        "e2",
        "Meeting B",
        datetime.datetime.combine(day, datetime.time(10, 0), tzinfo=tz),
        datetime.datetime.combine(day, datetime.time(11, 0), tzinfo=tz),
    )
    assert len(detect_conflicts([evt1, evt2])) == 0

    # 2. Overlapping events (conflict)
    evt3 = make_event(
        "e3",
        "Meeting C",
        datetime.datetime.combine(day, datetime.time(10, 30), tzinfo=tz),
        datetime.datetime.combine(day, datetime.time(11, 30), tzinfo=tz),
    )
    conflicts = detect_conflicts([evt1, evt2, evt3])
    assert len(conflicts) == 1
    assert conflicts[0].event_a == evt2
    assert conflicts[0].event_b == evt3

    # 3. All-day event overlap (no conflict as all-day events are ignored)
    evt_allday = make_event(
        "e_all",
        "Holiday",
        datetime.datetime.combine(day, datetime.time(0, 0), tzinfo=tz),
        datetime.datetime.combine(day, datetime.time(23, 59), tzinfo=tz),
        is_all_day=True,
    )
    assert len(detect_conflicts([evt2, evt3, evt_allday])) == 1


def test_free_blocks_edge_cases() -> None:
    """Verifies free block partition boundary logic covering empty, fully booked, spanning, and back-to-back scenarios."""
    tz = datetime.timezone.utc
    day = datetime.date(2026, 6, 24)
    work_start = datetime.time(9, 0)
    work_end = datetime.time(17, 0)

    # 1. Empty calendar day -> Entire day is free (9:00 to 17:00 = 8 hours = 480 minutes)
    blocks_empty = detect_free_blocks([], work_start, work_end, 30, day, day)
    assert len(blocks_empty) == 1
    assert blocks_empty[0].start == datetime.datetime.combine(
        day, work_start, tzinfo=tz
    )
    assert blocks_empty[0].end == datetime.datetime.combine(day, work_end, tzinfo=tz)
    assert blocks_empty[0].duration_minutes == 480

    # 2. Fully booked day -> Zero free blocks
    evt_full = make_event(
        "e_full",
        "All Day Block",
        datetime.datetime.combine(day, work_start, tzinfo=tz),
        datetime.datetime.combine(day, work_end, tzinfo=tz),
    )
    blocks_full = detect_free_blocks([evt_full], work_start, work_end, 30, day, day)
    assert len(blocks_full) == 0

    # 3. Back-to-back events (9:00-10:00 & 10:00-11:00) -> One free block from 11:00 to 17:00 (360 minutes)
    evt1 = make_event(
        "e1",
        "A",
        datetime.datetime.combine(day, datetime.time(9, 0), tzinfo=tz),
        datetime.datetime.combine(day, datetime.time(10, 0), tzinfo=tz),
    )
    evt2 = make_event(
        "e2",
        "B",
        datetime.datetime.combine(day, datetime.time(10, 0), tzinfo=tz),
        datetime.datetime.combine(day, datetime.time(11, 0), tzinfo=tz),
    )
    blocks_b2b = detect_free_blocks([evt1, evt2], work_start, work_end, 30, day, day)
    assert len(blocks_b2b) == 1
    assert blocks_b2b[0].start == datetime.datetime.combine(
        day, datetime.time(11, 0), tzinfo=tz
    )
    assert blocks_b2b[0].end == datetime.datetime.combine(day, work_end, tzinfo=tz)
    assert blocks_b2b[0].duration_minutes == 360

    # 4. Spanning midnight -> Event starts at 15:00 Day 1 and ends at 10:00 Day 2
    day2 = datetime.date(2026, 6, 25)
    evt_span = make_event(
        "e_span",
        "Spanning",
        datetime.datetime.combine(day, datetime.time(15, 0), tzinfo=tz),
        datetime.datetime.combine(day2, datetime.time(10, 0), tzinfo=tz),
    )

    # Analyze Day 1: work hours 9:00-17:00. Event overlaps 15:00-17:00. Free block should be 9:00-15:00 (360 mins)
    blocks_day1 = detect_free_blocks([evt_span], work_start, work_end, 30, day, day)
    assert len(blocks_day1) == 1
    assert blocks_day1[0].start == datetime.datetime.combine(day, work_start, tzinfo=tz)
    assert blocks_day1[0].end == datetime.datetime.combine(
        day, datetime.time(15, 0), tzinfo=tz
    )
    assert blocks_day1[0].duration_minutes == 360

    # Analyze Day 2: work hours 9:00-17:00. Event overlaps 9:00-10:00. Free block should be 10:00-17:00 (420 mins)
    blocks_day2 = detect_free_blocks([evt_span], work_start, work_end, 30, day2, day2)
    assert len(blocks_day2) == 1
    assert blocks_day2[0].start == datetime.datetime.combine(
        day2, datetime.time(10, 0), tzinfo=tz
    )
    assert blocks_day2[0].end == datetime.datetime.combine(day2, work_end, tzinfo=tz)
    assert blocks_day2[0].duration_minutes == 420
