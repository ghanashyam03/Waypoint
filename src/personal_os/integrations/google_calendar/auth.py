import os

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from personal_os.config import get_settings
from personal_os.core.exceptions import IntegrationError
from personal_os.core.logging import get_logger

logger = get_logger(__name__)

# Scopes required: read-only access to calendar events
SCOPES = ["https://www.googleapis.com/auth/calendar.events.readonly"]


def get_calendar_credentials() -> Credentials:
    """Retrieves or refreshes the OAuth2 credentials for Google Calendar access.

    Raises:
        IntegrationError: If credentials.json is missing or the OAuth flow fails.
    """
    settings = get_settings()
    token_path = settings.GOOGLE_CALENDAR_TOKEN_PATH
    credentials_path = settings.GOOGLE_CALENDAR_CREDENTIALS_PATH

    creds = None

    # Load stored access/refresh token from token file if it exists
    if os.path.exists(token_path):
        try:
            creds = Credentials.from_authorized_user_file(token_path, SCOPES)  # type: ignore[no-untyped-call]
            logger.debug("Successfully loaded Google Calendar token from file cache.")
        except Exception as e:
            logger.warning(
                "Stored Google Calendar token is corrupt or invalid. Initiating fresh flow.",
                error=str(e),
            )

    # Refresh or request new credentials if they are missing or invalid
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            try:
                logger.info("Google Calendar token expired. Attempting refresh...")
                creds.refresh(Request())

                # Update local token store with refreshed credentials
                os.makedirs(os.path.dirname(token_path), exist_ok=True)
                with open(token_path, "w") as token_file:
                    token_file.write(creds.to_json())

                logger.info("Google Calendar token refreshed successfully.")
            except Exception as e:
                logger.warning(
                    "Failed to refresh Google Calendar token, falling back to full authorization.",
                    error=str(e),
                )
                creds = None

        if not creds:
            if not os.path.exists(credentials_path):
                raise IntegrationError(
                    f"Google OAuth client secrets file not found at '{credentials_path}'. "
                    "Please download credentials.json from Google Cloud Console."
                )

            try:
                logger.info("Starting Google OAuth client authorization server flow...")
                os.makedirs(os.path.dirname(token_path), exist_ok=True)

                flow = InstalledAppFlow.from_client_secrets_file(
                    credentials_path, SCOPES
                )
                # port=0 opens a random available port on localhost
                creds = flow.run_local_server(
                    port=0, prompt="consent", open_browser=True
                )

                # Save new credentials to the token file path
                with open(token_path, "w") as token_file:
                    token_file.write(creds.to_json())

                logger.info("Google Calendar token obtained and saved successfully.")
            except Exception as e:
                raise IntegrationError(
                    f"Failed to obtain Google Calendar credentials: {str(e)}"
                )

    return creds  # type: ignore[no-any-return]


ZOOM_OUT_TODO = """
# TODO(prompt-3): Encrypt token.json at rest in production environments.
"""
