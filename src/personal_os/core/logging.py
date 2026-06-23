import logging
import sys
from contextvars import ContextVar
from typing import Any

import structlog

# Context variable to hold correlation IDs across async task/request contexts
correlation_id_var: ContextVar[str | None] = ContextVar("correlation_id", default=None)


def add_correlation_id(
    logger: Any, method_name: str, event_dict: dict[str, Any]
) -> dict[str, Any]:
    """structlog processor to automatically inject the correlation ID if set."""
    cid = correlation_id_var.get()
    if cid:
        event_dict["correlation_id"] = cid
    return event_dict


def configure_logging(env: str = "development", log_level: str = "INFO") -> None:
    """Configures structured logging standard settings."""
    numeric_level = getattr(logging, log_level.upper(), logging.INFO)

    # Base list of processors executed for each log statement
    shared_processors: list[Any] = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        add_correlation_id,
    ]

    if env.lower() == "production":
        # Format as JSON for production
        processors = shared_processors + [structlog.processors.JSONRenderer()]
        handler = logging.StreamHandler(sys.stdout)
    else:
        # Developer friendly colorized logs for local development
        processors = shared_processors + [structlog.dev.ConsoleRenderer()]
        handler = logging.StreamHandler(sys.stderr)

    logging.basicConfig(
        format="%(message)s",
        level=numeric_level,
        handlers=[handler],
    )

    structlog.configure(
        processors=processors,
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )


def get_logger(name: str) -> Any:
    """Returns a structlog logger."""
    return structlog.get_logger(name)
