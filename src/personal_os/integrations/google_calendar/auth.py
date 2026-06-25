import os

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from personal_os.config import get_settings
from personal_os.core.exceptions import IntegrationError
from personal_os.core.logging import get_logger

logger = get_logger(__name__)

# Scopes required: read-only access to calendar events
SCOPES = ["https://www.googleapis.com/auth/calendar.events.readonly"]


def get_calendar_credentials() -> Credentials:
    """Retrieves or refreshes the OAuth2 credentials for Google Calendar access.

    Raises:
        IntegrationError: If credentials are missing, expired, or the refresh fails.
    """
    settings = get_settings()
    token_path = settings.GOOGLE_CALENDAR_TOKEN_PATH

    creds = None

    # Load stored access/refresh token from token file if it exists
    if os.path.exists(token_path):
        try:
            creds = Credentials.from_authorized_user_file(token_path, SCOPES)  # type: ignore[no-untyped-call]
            logger.debug("Successfully loaded Google Calendar token from file cache.")
        except Exception as e:
            logger.warning(
                "Stored Google Calendar token is corrupt or invalid.",
                error=str(e),
            )

    # Refresh credentials if expired and refresh token is present
    if creds and not creds.valid:
        if creds.expired and creds.refresh_token:
            try:
                logger.info("Google Calendar token expired. Attempting refresh...")
                creds.refresh(Request())

                # Update local token store with refreshed credentials
                os.makedirs(os.path.dirname(token_path), exist_ok=True)
                with open(token_path, "w") as token_file:
                    token_file.write(creds.to_json())

                logger.info("Google Calendar token refreshed successfully.")
            except Exception as e:
                logger.warning("Failed to refresh Google Calendar token.", error=str(e))
                creds = None
        else:
            creds = None

    # No credentials found or they are invalid/expired and could not be refreshed
    if not creds:
        raise IntegrationError(
            "No valid Google Calendar credentials found. Please connect your Google Calendar in the dashboard."
        )

    return creds  # type: ignore[no-any-return]
