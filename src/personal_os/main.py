"""Personal OS — FastAPI application entry point.

Wires together all API routers, middleware, exception handlers, and static file serving.
"""

import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request, Response, status
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.sessions import SessionMiddleware

from personal_os.api.auth import router as auth_router
from personal_os.api.calendar import router as calendar_router
from personal_os.api.commitments import router as commitments_router
from personal_os.api.goals import router as goals_router
from personal_os.api.health import router as health_router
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

# Initialize structured logging configurations
configure_logging(env=settings.ENV, log_level=settings.LOG_LEVEL)
logger = get_logger(__name__)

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
)

# ---------------------------------------------------------------------------
# Middleware
# ---------------------------------------------------------------------------


class CorrelationIdMiddleware(BaseHTTPMiddleware):
    """Middleware to inject correlation IDs into log trace contexts and response headers."""

    async def dispatch(self, request: Request, call_next: Any) -> Response:
        # Extract from client headers if present, else generate uuid4
        correlation_id = request.headers.get("X-Correlation-ID") or str(uuid.uuid4())

        # Bind correlation ID inside contextvar scope for the request duration
        token = correlation_id_var.set(correlation_id)
        try:
            response: Response = await call_next(request)
            response.headers["X-Correlation-ID"] = correlation_id
            return response
        finally:
            correlation_id_var.reset(token)


app.add_middleware(CorrelationIdMiddleware)
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.SECRET_KEY,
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
    # Map specific subtypes to appropriate HTTP status codes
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

app.include_router(health_router)
app.include_router(auth_router)
app.include_router(recommendations_router)
app.include_router(tasks_router)
app.include_router(goals_router)
app.include_router(commitments_router)
app.include_router(calendar_router)

# ---------------------------------------------------------------------------
# Static files — serve the web dashboard at "/"
# ---------------------------------------------------------------------------
_static_dir = Path(__file__).parent / "static"
if _static_dir.exists():
    app.mount("/", StaticFiles(directory=str(_static_dir), html=True), name="static")
