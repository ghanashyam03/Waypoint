"""Single-user session-cookie authentication endpoints."""

from fastapi import APIRouter, Depends, Form, HTTPException, Request, Response, status

from personal_os.api.deps import (
    SESSION_COOKIE_NAME,
    SESSION_MAX_AGE_SECONDS,
    create_session_cookie,
    get_current_user,
    verify_password,
)
from personal_os.config import Settings, get_settings
from personal_os.core.logging import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/api/auth", tags=["Authentication"])


@router.post(
    "/login",
    summary="Log in",
    description=(
        "Authenticate with the app password. On success, sets a signed session cookie "
        "valid for 7 days. APP_PASSWORD_HASH must be configured in your .env file."
    ),
)
async def login(
    response: Response,
    password: str = Form(...),
    settings: Settings = Depends(get_settings),
) -> dict[str, str]:
    """Verify password and issue a session cookie."""
    if not settings.APP_PASSWORD_HASH:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Authentication is not configured. "
                "Please set APP_PASSWORD_HASH in your .env file. "
                "Generate it with: python -c \"import bcrypt; "
                "print(bcrypt.hashpw(b'yourpassword', bcrypt.gensalt()).decode())\""
            ),
        )

    if not verify_password(password, settings.APP_PASSWORD_HASH):
        logger.warning("Failed login attempt.")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect password.",
        )

    token = create_session_cookie(settings.SECRET_KEY, settings.USER_ID)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_MAX_AGE_SECONDS,
        httponly=True,
        samesite="lax",
        secure=settings.ENV.lower() == "production",
    )
    logger.info("User logged in successfully.", user_id=settings.USER_ID)
    return {"status": "ok", "message": "Logged in successfully."}


@router.post(
    "/logout",
    summary="Log out",
    description="Clear the session cookie, ending the authenticated session.",
)
async def logout(response: Response) -> dict[str, str]:
    """Clear the session cookie."""
    response.delete_cookie(key=SESSION_COOKIE_NAME)
    return {"status": "ok", "message": "Logged out."}


@router.get(
    "/status",
    summary="Auth Status",
    description="Returns whether the current request is authenticated.",
)
async def auth_status(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> dict[str, bool]:
    """Check if the current session is authenticated."""
    from personal_os.api.deps import verify_session_cookie

    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        return {"authenticated": False}
    user_id = verify_session_cookie(settings.SECRET_KEY, token)
    return {"authenticated": user_id is not None}


@router.get(
    "/me",
    summary="Current User",
    description="Returns the current authenticated user's identifier.",
    dependencies=[Depends(get_current_user)],
)
async def get_me(
    user_id: str = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, str]:
    """Return the authenticated user ID."""
    return {"user_id": user_id, "note": "Single-user MVP — multi-tenancy not supported."}
