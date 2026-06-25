from personal_os.integrations.google_calendar.auth import get_calendar_credentials
from personal_os.integrations.google_calendar.client import (
    CalendarEvent,
    GoogleCalendarClient,
)
from personal_os.integrations.google_calendar.synthesis import (
    ConflictPair,
    FreeBlock,
    detect_conflicts,
    detect_free_blocks,
)

__all__ = [
    "CalendarEvent",
    "GoogleCalendarClient",
    "get_calendar_credentials",
    "ConflictPair",
    "FreeBlock",
    "detect_conflicts",
    "detect_free_blocks",
]
