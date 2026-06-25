"""Google Calendar OAuth web flow and status endpoints."""

import json
import os
import uuid
from google_auth_oauthlib.flow import Flow

from fastapi import APIRouter, Depends, Request, HTTPException, status
from fastapi.responses import RedirectResponse
from personal_os.api.deps import get_current_user, get_short_term_store
from personal_os.config import Settings, get_settings
from personal_os.core.logging import get_logger
from personal_os.memory.short_term_store import ShortTermStore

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
            from googleapiclient.discovery import build

            creds = Credentials.from_authorized_user_file(token_path, SCOPES)  # type: ignore[no-untyped-call]

            # Read cached email from token file if present
            with open(token_path) as f:
                token_data = json.load(f)
            email = token_data.get("email") or token_data.get("client_email")

            # If not in token file, fetch dynamically from Google Calendar API
            if not email and creds and (creds.valid or creds.refresh_token):
                try:
                    import asyncio
                    # Run blocking build and api execution in a thread pool to avoid event loop starvation
                    def fetch_email():
                        service = build("calendar", "v3", credentials=creds, cache_discovery=False)
                        primary_cal = service.calendars().get(calendarId="primary").execute()
                        return primary_cal.get("id")

                    email = await asyncio.to_thread(fetch_email)

                    # Cache it back in token file so we don't hit the API on every status call
                    if email and "@" in email:
                        token_data["email"] = email
                        with open(token_path, "w") as f:
                            json.dump(token_data, f)
                except Exception as api_exc:
                    logger.debug("Failed to fetch email dynamically from GCal API", error=str(api_exc))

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
    request: Request,
    settings: Settings = Depends(get_settings),
    redis_store: ShortTermStore = Depends(get_short_term_store),
) -> RedirectResponse:
    """Generate an OAuth authorization URL and redirect the user to Google."""
    credentials_path = settings.GOOGLE_CALENDAR_CREDENTIALS_PATH
    if not os.path.exists(credentials_path):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                f"Google OAuth credentials file not found at '{credentials_path}'. "
                "Please download credentials.json from Google Cloud Console and place it "
                "at the configured path."
            ),
        )

    # Pre-validate credentials
    try:
        with open(credentials_path, "r", encoding="utf-8") as f:
            creds_data = json.load(f)
        client_info = creds_data.get("web", {})
        redirect_uris = client_info.get("redirect_uris") or []
        if not redirect_uris:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Google client secrets in '{credentials_path}' do not contain 'redirect_uris' configuration. "
                    "Please configure Authorized Redirect URIs in Google Cloud Console, download the new JSON, and replace it."
                ),
            )
        if settings.GOOGLE_OAUTH_REDIRECT_URI not in redirect_uris:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Configured GOOGLE_OAUTH_REDIRECT_URI '{settings.GOOGLE_OAUTH_REDIRECT_URI}' "
                    f"is not registered in credentials.json's Authorized redirect URIs: {redirect_uris}. "
                    "Please add this URI in your Google Cloud Console Authorized redirect URIs and download the new credentials file."
                ),
            )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Error parsing Google credentials file: {exc}",
        )

    # 1. Create a random attempt ID to key this authorization flow
    attempt_id = uuid.uuid4().hex

    # 2. Setup the Google Flow
    flow = Flow.from_client_secrets_file(
        credentials_path,
        scopes=SCOPES,
        redirect_uri=settings.GOOGLE_OAUTH_REDIRECT_URI,
    )

    # 3. Generate authorization url and get state + verifier
    auth_url, state = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",
    )
    code_verifier = flow.code_verifier

    # 4. Save attempt data to Redis with a 10-minute TTL
    try:
        redis_client = await redis_store._get_client()
        redis_data = json.dumps({"state": state, "code_verifier": code_verifier})
        redis_key = f"gcal:oauth:attempt:{attempt_id}"
        await redis_client.set(redis_key, redis_data, ex=600)
    except Exception as e:
        logger.error("Failed to write OAuth attempt to Redis", error=str(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to initialize secure OAuth session on the server. Please try again.",
        )

    # 5. Store attempt ID in the signed session cookie
    request.session["gcal_attempt_id"] = attempt_id

    logger.info("Redirecting user to Google OAuth.", redirect_uri=settings.GOOGLE_OAUTH_REDIRECT_URI, attempt_id=attempt_id)
    return RedirectResponse(url=auth_url)


@router.get(
    "/callback",
    summary="Google Calendar OAuth Callback",
    description="OAuth 2.0 callback endpoint. Google redirects here with authorization code.",
)
async def calendar_callback(
    request: Request,
    settings: Settings = Depends(get_settings),
    redis_store: ShortTermStore = Depends(get_short_term_store),
) -> RedirectResponse:
    """Exchange the OAuth authorization code for tokens and persist them."""
    credentials_path = settings.GOOGLE_CALENDAR_CREDENTIALS_PATH
    token_path = settings.GOOGLE_CALENDAR_TOKEN_PATH

    code = request.query_params.get("code")
    state = request.query_params.get("state")
    if not code:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing 'code' parameter in OAuth callback. Please restart Google Calendar connection.",
        )

    # 1. Retrieve attempt_id from the session cookie
    attempt_id = request.session.pop("gcal_attempt_id", None)
    if not attempt_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Your OAuth session expired before you completed Google's consent screen — please try connecting again.",
        )

    # 2. Look up the expected state and code_verifier in Redis
    try:
        redis_client = await redis_store._get_client()
        redis_key = f"gcal:oauth:attempt:{attempt_id}"
        redis_data_str = await redis_client.get(redis_key)
    except Exception as e:
        logger.error("Failed to connect to Redis during OAuth callback", error=str(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Server cache error during OAuth verification. Please try again.",
        )

    if not redis_data_str:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Your OAuth session expired before you completed Google's consent screen — please try connecting again.",
        )

    # 3. Delete the used attempt from Redis immediately (one-time use)
    try:
        await redis_client.delete(redis_key)
    except Exception as e:
        logger.warning("Failed to delete OAuth attempt key from Redis", error=str(e))

    # 4. Compare states and retrieve verifier
    try:
        redis_data = json.loads(redis_data_str)
    except Exception as e:
        logger.error("Failed to parse Redis OAuth data", error=str(e))
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid OAuth session format. Please try again.",
        )

    expected_state = redis_data.get("state")
    code_verifier = redis_data.get("code_verifier")

    if expected_state and state != expected_state:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="State mismatch — this can happen if you opened the connect link twice; please use only one connection attempt at a time.",
        )

    if not code_verifier:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing OAuth code verifier. Please restart Google Calendar connection.",
        )

    # 5. Exchange code for credentials
    try:
        flow = Flow.from_client_secrets_file(
            credentials_path,
            scopes=SCOPES,
            redirect_uri=settings.GOOGLE_OAUTH_REDIRECT_URI,
            state=state,
            code_verifier=code_verifier,
        )
        flow.fetch_token(code=code)
        creds = flow.credentials

        # Persist token to disk
        os.makedirs(os.path.dirname(token_path), exist_ok=True)
        with open(token_path, "w") as f:
            f.write(creds.to_json())

        logger.info("Google Calendar token obtained and saved successfully.", attempt_id=attempt_id)
    except Exception as exc:
        logger.error("Failed to exchange OAuth code for token.", error=str(exc))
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
