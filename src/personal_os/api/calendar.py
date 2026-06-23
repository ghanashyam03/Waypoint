"""Google Calendar OAuth web flow and status endpoints."""

import os

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse

from personal_os.api.deps import get_current_user
from personal_os.config import Settings, get_settings
from personal_os.core.logging import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/api/calendar", tags=["Google Calendar"])

SCOPES = ["https://www.googleapis.com/auth/calendar.events.readonly"]


@router.get(
    "/status",
    summary="Calendar Connection Status",
    description="Returns whether Google Calendar is connected and the authorized email if available.",
    dependencies=[Depends(get_current_user)],
)
async def calendar_status(
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    """Check if a valid Google Calendar token exists."""
    token_path = settings.GOOGLE_CALENDAR_TOKEN_PATH
    connected = os.path.exists(token_path)

    email: str | None = None
    if connected:
        try:
            from google.oauth2.credentials import Credentials

            creds = Credentials.from_authorized_user_file(token_path, SCOPES)  # type: ignore[no-untyped-call]
            # Try to extract the email from the token file if available
            import json

            with open(token_path) as f:
                token_data = json.load(f)
            email = token_data.get("client_email") or token_data.get("email")
            connected = creds is not None and (creds.valid or creds.refresh_token is not None)
        except Exception as exc:
            logger.warning("Could not read calendar token.", error=str(exc))
            connected = False

    return {
        "connected": connected,
        "email": email,
        "note": "Connect Google Calendar via GET /api/calendar/authorize",
    }


@router.get(
    "/authorize",
    summary="Start Google Calendar OAuth",
    description=(
        "Initiates the Google Calendar OAuth 2.0 web flow. "
        "Redirects the browser to Google's authorization page. "
        "Requires credentials.json to be present at GOOGLE_CALENDAR_CREDENTIALS_PATH."
    ),
    dependencies=[Depends(get_current_user)],
)
async def calendar_authorize(
    settings: Settings = Depends(get_settings),
) -> RedirectResponse:
    """Generate an OAuth authorization URL and redirect the user to Google."""
    credentials_path = settings.GOOGLE_CALENDAR_CREDENTIALS_PATH
    if not os.path.exists(credentials_path):
        from fastapi import HTTPException, status

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                f"Google OAuth credentials file not found at '{credentials_path}'. "
                "Please download credentials.json from Google Cloud Console and place it "
                "at the configured path."
            ),
        )

    from google_auth_oauthlib.flow import Flow  # type: ignore[import-untyped]

    flow = Flow.from_client_secrets_file(
        credentials_path,
        scopes=SCOPES,
        redirect_uri=settings.GOOGLE_OAUTH_REDIRECT_URI,
    )
    auth_url, _ = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",
    )
    logger.info("Redirecting user to Google OAuth.", redirect_uri=settings.GOOGLE_OAUTH_REDIRECT_URI)
    return RedirectResponse(url=auth_url)


@router.get(
    "/callback",
    summary="Google Calendar OAuth Callback",
    description=(
        "OAuth 2.0 callback endpoint. Google redirects here with an authorization code "
        "after the user grants access. Exchanges the code for tokens and saves them."
    ),
)
async def calendar_callback(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> RedirectResponse:
    """Exchange the OAuth authorization code for tokens and persist them."""
    credentials_path = settings.GOOGLE_CALENDAR_CREDENTIALS_PATH
    token_path = settings.GOOGLE_CALENDAR_TOKEN_PATH

    code = request.query_params.get("code")
    if not code:
        from fastapi import HTTPException, status

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing 'code' parameter in OAuth callback.",
        )

    try:
        from google_auth_oauthlib.flow import Flow  # type: ignore[import-untyped]

        flow = Flow.from_client_secrets_file(
            credentials_path,
            scopes=SCOPES,
            redirect_uri=settings.GOOGLE_OAUTH_REDIRECT_URI,
        )
        flow.fetch_token(code=code)
        creds = flow.credentials

        # Persist token to disk
        os.makedirs(os.path.dirname(token_path), exist_ok=True)
        with open(token_path, "w") as f:
            f.write(creds.to_json())

        logger.info("Google Calendar token obtained and saved successfully.")
    except Exception as exc:
        logger.error("Failed to exchange OAuth code for token.", error=str(exc))
        from fastapi import HTTPException, status

        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Google OAuth token exchange failed: {str(exc)}",
        )

    # Redirect back to the dashboard with a success indicator
    return RedirectResponse(url="/?calendar=connected")


@router.delete(
    "/disconnect",
    summary="Disconnect Google Calendar",
    description="Remove the stored Google Calendar token, disconnecting the integration.",
    dependencies=[Depends(get_current_user)],
)
async def calendar_disconnect(
    settings: Settings = Depends(get_settings),
) -> dict[str, str]:
    """Delete the stored token to disconnect Google Calendar."""
    token_path = settings.GOOGLE_CALENDAR_TOKEN_PATH
    if os.path.exists(token_path):
        os.remove(token_path)
        logger.info("Google Calendar token removed.")
        return {"status": "ok", "message": "Google Calendar disconnected."}
    return {"status": "ok", "message": "Google Calendar was not connected."}
