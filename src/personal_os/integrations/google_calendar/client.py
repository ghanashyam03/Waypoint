import asyncio
import datetime
from typing import Any

from googleapiclient.discovery import build
from personal_os.core.exceptions import IntegrationError
from personal_os.core.logging import get_logger
from personal_os.integrations.google_calendar.auth import get_calendar_credentials
from pydantic import BaseModel, Field

logger = get_logger(__name__)


class CalendarEvent(BaseModel):
    """Pydantic model representing a Google Calendar Event."""

    id: str = Field(..., description="Unique event identifier from Google Calendar.")
    title: str = Field(..., description="The summary/title of the calendar event.")
    start: datetime.datetime = Field(
        ..., description="Event start time (timezone-aware)."
    )
    end: datetime.datetime = Field(..., description="Event end time (timezone-aware).")
    attendees: list[str] = Field(
        default_factory=list, description="List of participant emails."
    )
    location: str | None = Field(default=None, description="Physical/virtual location.")
    description: str | None = Field(
        default=None, description="Event description notes."
    )
    is_all_day: bool = Field(
        default=False, description="Flag indicating an all-day event."
    )
    status: str = Field(
        default="confirmed",
        description="Event status (e.g. confirmed, tentative, cancelled).",
    )


def parse_google_datetime(date_dict: dict[str, Any]) -> tuple[datetime.datetime, bool]:
    """Helper to parse Google Calendar's start/end datetime structure.

    Google returns either 'dateTime' (for timed events) or 'date' (for all-day events).
    """
    if "dateTime" in date_dict:
        # Parse ISO 8601 datetime format
        dt = datetime.datetime.fromisoformat(date_dict["dateTime"])
        return dt, False
    elif "date" in date_dict:
        # All-day event. Set time to midnight UTC.
        dt = datetime.datetime.combine(
            datetime.date.fromisoformat(date_dict["date"]),
            datetime.time.min,
            tzinfo=datetime.timezone.utc,
        )
        return dt, True
    raise ValueError("Google date structure lacks both 'dateTime' and 'date' fields.")


def parse_raw_event(raw: dict[str, Any]) -> CalendarEvent:
    """Parses a raw API JSON event into a standard Pydantic CalendarEvent."""
    try:
        event_id = raw["id"]
        title = raw.get("summary", "(No Title)")
        location = raw.get("location")
        description = raw.get("description")
        status = raw.get("status", "confirmed")

        # Parse attendee emails
        attendees = [
            att["email"] for att in raw.get("attendees", []) if att.get("email")
        ]

        start_dict = raw.get("start", {})
        end_dict = raw.get("end", {})

        start_dt, start_all_day = parse_google_datetime(start_dict)
        end_dt, end_all_day = parse_google_datetime(end_dict)

        return CalendarEvent(
            id=event_id,
            title=title,
            start=start_dt,
            end=end_dt,
            attendees=attendees,
            location=location,
            description=description,
            is_all_day=start_all_day or end_all_day,
            status=status,
        )
    except Exception as e:
        raise ValueError(f"Event structure parsing failed: {str(e)}")


class GoogleCalendarClient:
    """Client wrapper for raw read queries against the Google Calendar v3 API."""

    def __init__(self) -> None:
        self._service: Any = None

    def _get_service(self) -> Any:
        """Lazily creates and builds the calendar service object."""
        if self._service is None:
            try:
                creds = get_calendar_credentials()
                self._service = build("calendar", "v3", credentials=creds)
            except Exception as e:
                raise IntegrationError(
                    f"Failed to instantiate Google Calendar discovery service: {str(e)}"
                )
        return self._service

    async def list_events(
        self, time_min: datetime.datetime, time_max: datetime.datetime
    ) -> list[CalendarEvent]:
        """Lists events for the primary user calendar between time_min and time_max.

        Executes the blocking Google API client library query inside an async thread pool.
        """
        # Execute blocking HTTP calls inside a separate thread to prevent event loop starvation
        return await asyncio.to_thread(self._list_events_sync, time_min, time_max)

    def _list_events_sync(
        self, time_min: datetime.datetime, time_max: datetime.datetime
    ) -> list[CalendarEvent]:
        service = self._get_service()
        try:
            # Convert timezone aware datetimes to strings
            time_min_str = time_min.isoformat()
            time_max_str = time_max.isoformat()

            logger.info(
                "Fetching events list from Google Calendar API...",
                timeMin=time_min_str,
                timeMax=time_max_str,
            )

            events_result = (
                service.events()
                .list(
                    calendarId="primary",
                    timeMin=time_min_str,
                    timeMax=time_max_str,
                    singleEvents=True,
                    orderBy="startTime",
                )
                .execute()
            )

            raw_items = events_result.get("items", [])
            parsed_events: list[CalendarEvent] = []

            for item in raw_items:
                try:
                    parsed_events.append(parse_raw_event(item))
                except Exception as e:
                    logger.warning(
                        "Skipping unparseable calendar event.",
                        eventId=item.get("id"),
                        error=str(e),
                    )

            return parsed_events

        except Exception as e:
            raise IntegrationError(
                f"Google Calendar API events list request failed: {str(e)}"
            )

    async def get_event(self, event_id: str) -> CalendarEvent:
        """Retrieves a single event from the primary user calendar by its ID."""
        return await asyncio.to_thread(self._get_event_sync, event_id)

    def _get_event_sync(self, event_id: str) -> CalendarEvent:
        service = self._get_service()
        try:
            logger.info(
                "Fetching single event from Google Calendar API...", eventId=event_id
            )
            raw_event = (
                service.events().get(calendarId="primary", eventId=event_id).execute()
            )
            return parse_raw_event(raw_event)
        except Exception as e:
            raise IntegrationError(
                f"Google Calendar API single event fetch failed (id {event_id}): {str(e)}"
            )


ZOOM_OUT_TODO = """
# TODO(prompt-3): Build event deduplication and calendar write/update operations.
"""
