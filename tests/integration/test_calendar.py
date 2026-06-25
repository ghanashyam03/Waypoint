import datetime
from unittest.mock import MagicMock, patch

import pytest
from personal_os.integrations.google_calendar.client import (
    GoogleCalendarClient,
    parse_raw_event,
)


def test_parse_raw_timed_event() -> None:
    """Verifies that a raw Google Calendar JSON payload for a timed event is correctly parsed."""
    raw_event = {
        "id": "google-evt-12345",
        "summary": "Focus block: AI priorities",
        "location": "Virtual / Meet",
        "description": "Formulate core specifications.",
        "status": "confirmed",
        "attendees": [
            {"email": "chief@personalos.local", "responseStatus": "accepted"},
            {"email": "agent@personalos.local", "responseStatus": "needsAction"},
        ],
        "start": {"dateTime": "2026-06-24T10:00:00-07:00"},
        "end": {"dateTime": "2026-06-24T11:30:00-07:00"},
    }

    event = parse_raw_event(raw_event)
    assert event.id == "google-evt-12345"
    assert event.title == "Focus block: AI priorities"
    assert event.location == "Virtual / Meet"
    assert event.description == "Formulate core specifications."
    assert event.status == "confirmed"
    assert event.attendees == ["chief@personalos.local", "agent@personalos.local"]
    assert not event.is_all_day
    assert event.start == datetime.datetime.fromisoformat("2026-06-24T10:00:00-07:00")
    assert event.end == datetime.datetime.fromisoformat("2026-06-24T11:30:00-07:00")


def test_parse_raw_all_day_event() -> None:
    """Verifies that a raw Google Calendar JSON payload for an all-day event is correctly parsed."""
    raw_event = {
        "id": "holiday-evt",
        "summary": "Out of Office",
        "start": {"date": "2026-07-04"},
        "end": {"date": "2026-07-05"},
    }

    event = parse_raw_event(raw_event)
    assert event.id == "holiday-evt"
    assert event.title == "Out of Office"
    assert event.is_all_day
    # Validate start/end mapped to midnight UTC
    assert event.start == datetime.datetime(
        2026, 7, 4, 0, 0, tzinfo=datetime.timezone.utc
    )
    assert event.end == datetime.datetime(
        2026, 7, 5, 0, 0, tzinfo=datetime.timezone.utc
    )


@pytest.mark.asyncio
async def test_google_calendar_client_list_events() -> None:
    """Verifies that GoogleCalendarClient.list_events retrieves and parses items correctly using mocked responses."""
    client = GoogleCalendarClient()

    # Create mock response object matching Google API Client format
    mock_service = MagicMock()
    mock_list_call = MagicMock()
    mock_list_call.execute.return_value = {
        "items": [
            {
                "id": "evt-id-99",
                "summary": "Sprint Planning",
                "start": {"dateTime": "2026-06-24T14:00:00Z"},
                "end": {"dateTime": "2026-06-24T15:00:00Z"},
            }
        ]
    }
    mock_service.events().list.return_value = mock_list_call

    # Mock the internal service initialization
    with patch.object(client, "_get_service", return_value=mock_service):
        time_min = datetime.datetime.now(datetime.timezone.utc)
        time_max = time_min + datetime.timedelta(days=1)

        events = await client.list_events(time_min, time_max)

        assert len(events) == 1
        assert events[0].id == "evt-id-99"
        assert events[0].title == "Sprint Planning"
        assert events[0].start == datetime.datetime.fromisoformat(
            "2026-06-24T14:00:00Z"
        )


def test_google_calendar_token_refresh() -> None:
    """Verifies that an expired credentials token with a refresh token is transparently refreshed and saved."""
    from personal_os.integrations.google_calendar.auth import get_calendar_credentials

    mock_creds = MagicMock()
    mock_creds.valid = False
    mock_creds.expired = True
    mock_creds.refresh_token = "valid-refresh-token"
    mock_creds.to_json.return_value = '{"token": "new-access-token"}'

    with (
        patch("os.path.exists", side_effect=lambda _path: True),
        patch("os.makedirs"),
        patch("builtins.open", MagicMock()),
        patch("google.oauth2.credentials.Credentials.from_authorized_user_file", return_value=mock_creds),
    ):
        refreshed_creds = get_calendar_credentials()

        # Assert refresh was called
        mock_creds.refresh.assert_called_once()
        # Assert returned credentials are returned
        assert refreshed_creds == mock_creds

