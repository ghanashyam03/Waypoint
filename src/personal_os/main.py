"""Personal OS — FastAPI application entry point.

Wires together all API routers, middleware, exception handlers, and static file serving.
"""

import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Request, Response, status
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.sessions import SessionMiddleware

from personal_os.api.auth import router as auth_router
from personal_os.api.calendar import router as calendar_router
from personal_os.api.commitments import router as commitments_router
from personal_os.api.deps import get_db
from personal_os.api.goals import router as goals_router
from personal_os.api.health import router as health_router
from personal_os.api.preferences import router as preferences_router
from personal_os.api.recommendations import router as recommendations_router
from personal_os.api.tasks import router as tasks_router
from personal_os.config import get_settings
from personal_os.core.exceptions import (
    ConfigurationError,
    IntegrationError,
    LLMProviderError,
    PersonalOSError,
    StorageError,
)
from personal_os.core.logging import configure_logging, correlation_id_var, get_logger

settings = get_settings()

def ensure_secret_key() -> str:
    import os
    import secrets
    key = settings.SECRET_KEY
    if not key or key in {"change-me-in-production-please", "change-me", ""}:
        key = secrets.token_hex(32)
        settings.SECRET_KEY = key
        env_path = ".env"
        if os.path.exists(env_path):
            try:
                with open(env_path, "r", encoding="utf-8") as f:
                    lines = f.readlines()
                found = False
                for i, line in enumerate(lines):
                    if line.strip().startswith("SECRET_KEY="):
                        lines[i] = f"SECRET_KEY={key}\n"
                        found = True
                        break
                if not found:
                    if lines and not lines[-1].endswith("\n"):
                        lines.append("\n")
                    lines.append(f"SECRET_KEY={key}\n")
                with open(env_path, "w", encoding="utf-8") as f:
                    f.writelines(lines)
                logger.info("Automatically generated and saved a new SECRET_KEY to .env")
            except Exception as e:
                logger.error(f"Failed to write automatically generated SECRET_KEY to .env: {e}")
    return key

# Ensure a secure secret key is loaded before app and SessionMiddleware initialization
secret_key = ensure_secret_key()

# Initialize structured logging configurations
configure_logging(env=settings.ENV, log_level=settings.LOG_LEVEL)
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    from personal_os.db.base import init_db, close_db
    # 1. Initialize database connection pool and ORM session maker
    init_db(settings.DATABASE_URL, echo=settings.ENV.lower() == "development")

    # Startup validation checks for Google credentials
    if settings.ENV.lower() != "test":
        import json
        creds_path = Path(settings.GOOGLE_CALENDAR_CREDENTIALS_PATH)
        if creds_path.exists():
            try:
                with open(creds_path, "r", encoding="utf-8") as f:
                    creds_data = json.load(f)

                # Check type
                if "installed" in creds_data:
                    err_msg = (
                        "Google OAuth credentials in credentials.json are of type 'installed' (Desktop App). "
                        "Personal OS requires 'web' (Web Application) credentials. "
                        "Please create a new OAuth Client ID of type 'Web application' in Google Cloud Console, "
                        "configure the Authorized Redirect URIs, and replace secrets/credentials.json."
                    )
                    logger.critical(err_msg)
                    raise RuntimeError(err_msg)

                # Check redirect_uris
                client_info = creds_data.get("web", {})
                redirect_uris = client_info.get("redirect_uris") or []
                if not redirect_uris:
                    err_msg = (
                        "Google OAuth client secrets in credentials.json are missing the 'redirect_uris' configuration. "
                        "Please configure Authorized Redirect URIs in Google Cloud Console, download the new JSON, and replace secrets/credentials.json."
                    )
                    logger.critical(err_msg)
                    raise RuntimeError(err_msg)

                if settings.GOOGLE_OAUTH_REDIRECT_URI not in redirect_uris:
                    err_msg = (
                        f"Configured GOOGLE_OAUTH_REDIRECT_URI '{settings.GOOGLE_OAUTH_REDIRECT_URI}' "
                        f"is not listed in Authorized Redirect URIs in credentials.json: {redirect_uris}. "
                        "Please update Google Cloud Console Authorized redirect URIs or your settings."
                    )
                    logger.critical(err_msg)
                    raise RuntimeError(err_msg)
            except Exception as e:
                if isinstance(e, RuntimeError):
                    raise
                logger.warning(f"Error parsing Google credentials file at startup: {e}")
    yield
    # 2. Teardown database connection pool
    await close_db()


# ---------------------------------------------------------------------------
# FastAPI App
# ---------------------------------------------------------------------------
app = FastAPI(
    title="Personal OS",
    description=(
        "Agentic AI Chief-of-Staff System — answers 'What should I focus on right now?' "
        "through multi-agent reasoning, transparent explanations, and calendar-aware scheduling.\n\n"
        "**MVP Notice**: This is a single-user system. Multi-tenant auth is not supported."
    ),
    version="0.4.0",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)

# ---------------------------------------------------------------------------
# Middleware
# ---------------------------------------------------------------------------


class CorrelationIdMiddleware(BaseHTTPMiddleware):
    """Middleware to inject correlation IDs into log trace contexts and response headers."""

    async def dispatch(self, request: Request, call_next: Any) -> Response:
        correlation_id = request.headers.get("X-Correlation-ID") or str(uuid.uuid4())
        token = correlation_id_var.set(correlation_id)
        try:
            response: Response = await call_next(request)
            response.headers["X-Correlation-ID"] = correlation_id
            return response
        finally:
            correlation_id_var.reset(token)


class HostCheckMiddleware(BaseHTTPMiddleware):
    """Middleware to log a warning if accessed via 127.0.0.1 instead of localhost."""

    async def dispatch(self, request: Request, call_next: Any) -> Response:
        host = request.headers.get("host", "")
        if "127.0.0.1" in host:
            logger.warning(
                "LOUD WARNING: The application is being accessed via 127.0.0.1 instead of localhost! "
                "This will break Google OAuth and session cookies. Please access the application at http://localhost:8000 instead."
            )
        return await call_next(request)


app.add_middleware(CorrelationIdMiddleware)
app.add_middleware(HostCheckMiddleware)
app.add_middleware(
    SessionMiddleware,
    secret_key=secret_key,
    session_cookie="pos_server_session",
    max_age=60 * 60 * 24 * 7,  # 7 days
    https_only=settings.ENV.lower() == "production",
)


# ---------------------------------------------------------------------------
# Exception Handlers
# ---------------------------------------------------------------------------


@app.exception_handler(PersonalOSError)
async def personal_os_error_handler(
    request: Request, exc: PersonalOSError
) -> JSONResponse:
    """Catches and handles domain-specific Personal OS exceptions."""
    if isinstance(exc, (IntegrationError, LLMProviderError)):
        http_status = status.HTTP_502_BAD_GATEWAY
    elif isinstance(exc, StorageError):
        http_status = status.HTTP_503_SERVICE_UNAVAILABLE
    elif isinstance(exc, ConfigurationError):
        http_status = status.HTTP_500_INTERNAL_SERVER_ERROR
    else:
        http_status = status.HTTP_400_BAD_REQUEST

    logger.error(
        "Domain error occurred during request execution.",
        error_class=exc.__class__.__name__,
        message=exc.message,
        details=exc.details,
        http_status=http_status,
    )
    return JSONResponse(
        status_code=http_status,
        content={
            "error": exc.__class__.__name__,
            "message": exc.message,
            "details": exc.details,
        },
    )


from sqlalchemy.exc import SQLAlchemyError


@app.exception_handler(SQLAlchemyError)
@app.exception_handler(OSError)
async def database_error_handler(
    request: Request, exc: Exception
) -> JSONResponse:
    """Catches SQLAlchemy database-related and OS-level socket exceptions (e.g. lost connections)."""
    logger.error("Database or connection error occurred.", error=str(exc), exc_info=True)
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={
            "error": "DatabaseUnavailable",
            "message": "The database is temporarily unavailable. Please try again later.",
            "details": str(exc),
        },
    )


from fastapi.exceptions import RequestValidationError


@app.exception_handler(RequestValidationError)
async def validation_error_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """Standardizes validation error responses to match consistent shape."""
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "error": "ValidationError",
            "message": "Validation failed for request parameters.",
            "details": exc.errors(),
        },
    )


@app.exception_handler(Exception)
async def generic_error_handler(request: Request, exc: Exception) -> JSONResponse:
    """Catches any unhandled standard exception and prevents stacktrace leaks."""
    logger.error(
        "Unhandled system exception encountered.", error=str(exc), exc_info=True
    )
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "error": "InternalServerError",
            "message": "An unexpected error occurred on the server.",
            "details": None,
        },
    )


# ---------------------------------------------------------------------------
# Routers
# ---------------------------------------------------------------------------

from personal_os.api.views import router as views_router

app.include_router(health_router)
app.include_router(auth_router)
app.include_router(recommendations_router)
app.include_router(tasks_router)
app.include_router(goals_router)
app.include_router(commitments_router)
app.include_router(calendar_router)
app.include_router(preferences_router)
app.include_router(views_router)


@app.get("/metrics")
async def metrics(db: Any = Depends(get_db)) -> Response:
    """Exposes Prometheus metrics for tasks and goals."""
    from sqlalchemy import func, select

    from personal_os.db.models.goal import Goal
    from personal_os.db.models.task import Task

    # 1. Query Tasks
    task_query = select(Task.status, Task.priority, func.count(Task.id)).group_by(Task.status, Task.priority)
    task_res = await db.execute(task_query)
    task_counts = task_res.all()

    # 2. Query Goals
    goal_query = select(Goal.status, Goal.priority, func.count(Goal.id)).group_by(Goal.status, Goal.priority)
    goal_res = await db.execute(goal_query)
    goal_counts = goal_res.all()

    lines = []

    # Expose tasks
    lines.append("# HELP personal_os_tasks_total Total number of tasks by status and priority")
    lines.append("# TYPE personal_os_tasks_total gauge")
    for status_val, priority_val, count in task_counts:
        lines.append(f'personal_os_tasks_total{{status="{status_val}",priority="{priority_val}"}} {count}')

    # Expose goals
    lines.append("# HELP personal_os_goals_total Total number of goals by status and priority")
    lines.append("# TYPE personal_os_goals_total gauge")
    for status_val, priority_val, count in goal_counts:
        lines.append(f'personal_os_goals_total{{status="{status_val}",priority="{priority_val}"}} {count}')

    content = "\n".join(lines) + "\n"
    return Response(content=content, media_type="text/plain")


# ---------------------------------------------------------------------------
# Static files — serve the web dashboard at "/static"
# ---------------------------------------------------------------------------
_static_dir = Path(__file__).parent / "static"
if _static_dir.exists():
    app.mount("/static", StaticFiles(directory=str(_static_dir)), name="static")
