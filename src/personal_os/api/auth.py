"""Single-user setup and session-cookie authentication endpoints."""

import bcrypt
from fastapi import APIRouter, Depends, Form, HTTPException, Request, Response, status
from personal_os.api.deps import (
    SESSION_COOKIE_NAME,
    SESSION_MAX_AGE_SECONDS,
    create_session_cookie,
    get_current_user,
    get_user_credentials,
    save_user_credentials,
    verify_password,
    verify_session_cookie,
)
from personal_os.config import Settings, get_settings
from personal_os.core.logging import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/api/auth", tags=["Authentication"])


@router.get(
    "/setup-status",
    summary="Get setup status",
    description="Returns whether the application has been set up with a user account.",
)
async def setup_status(settings: Settings = Depends(get_settings)) -> dict[str, bool]:
    """Check if the user account is set up."""
    creds = get_user_credentials(settings)
    return {"setup_completed": creds is not None}


@router.post(
    "/setup",
    summary="First-run setup",
    description="Sets the single user account credentials. Only works if no account exists yet.",
)
async def setup_account(
    response: Response,
    username: str = Form(...),
    password: str = Form(...),
    settings: Settings = Depends(get_settings),
) -> dict[str, str]:
    """Set the user credentials on first run."""
    creds = get_user_credentials(settings)
    if creds is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Account setup has already been completed.",
        )

    username = username.strip()
    if not username:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Username cannot be empty.",
        )

    if len(password) < 8:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must be at least 8 characters long.",
        )

    # Hash the password and save credentials
    password_hash = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
    save_user_credentials(username, password_hash)

    # Log the user in immediately
    token = create_session_cookie(settings.SECRET_KEY, username)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_MAX_AGE_SECONDS,
        httponly=True,
        samesite="lax",
        secure=settings.ENV.lower() == "production",
    )

    logger.info("Application user setup and logged in successfully.", username=username)
    return {"status": "ok", "message": "Account set up successfully."}


@router.post(
    "/login",
    summary="Log in",
    description="Authenticate with the app credentials. Sets a signed session cookie on success.",
)
async def login(
    response: Response,
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    settings: Settings = Depends(get_settings),
) -> dict[str, str]:
    """Verify credentials and issue a session cookie."""
    creds = get_user_credentials(settings)
    if not creds:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No user account exists yet. Please complete first-run setup first.",
        )

    if username.strip() != creds["username"] or not verify_password(password, creds["password_hash"]):
        logger.warning("Failed login attempt.")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password.",
        )

    token = create_session_cookie(settings.SECRET_KEY, creds["username"])
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_MAX_AGE_SECONDS,
        httponly=True,
        samesite="lax",
        secure=settings.ENV.lower() == "production",
    )
    logger.info("User logged in successfully.", username=creds["username"])
    return {"status": "ok", "message": "Logged in successfully."}


@router.post(
    "/logout",
    summary="Log out",
    description="Clear and invalidate the session cookie and session.",
)
async def logout(request: Request, response: Response) -> dict[str, str]:
    """Clear session data and delete the session cookie."""
    # Fully invalidate the session server-side
    request.session.clear()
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
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        return {"authenticated": False}
    user_id = verify_session_cookie(settings.SECRET_KEY, token)
    if not user_id:
        return {"authenticated": False}
    creds = get_user_credentials(settings)
    if not creds or user_id != creds["username"]:
        return {"authenticated": False}
    return {"authenticated": True}


@router.get(
    "/me",
    summary="Current User",
    description="Returns the current authenticated user's identifier.",
    dependencies=[Depends(get_current_user)],
)
async def get_me(
    user_id: str = Depends(get_current_user),
) -> dict[str, str]:
    """Return the authenticated user ID."""
    return {"user_id": user_id, "note": "Single-user MVP — multi-tenancy not supported."}
