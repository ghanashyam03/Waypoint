from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

_engine: AsyncEngine | None = None
_sessionmaker: async_sessionmaker[AsyncSession] | None = None


def init_db(database_url: str, echo: bool = False) -> None:
    """Initialize the global database engine and sessionmaker.

    Called during the FastAPI lifespan startup hook.
    """
    global _engine, _sessionmaker
    _engine = create_async_engine(
        database_url,
        echo=echo,
        future=True,
        pool_pre_ping=True,  # Detect and recover from dropped pool connections
    )
    _sessionmaker = async_sessionmaker(
        bind=_engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )


async def close_db() -> None:
    """Close the global database engine.

    Called during the FastAPI lifespan shutdown hook.
    """
    global _engine, _sessionmaker
    if _engine is not None:
        await _engine.dispose()
        _engine = None
    _sessionmaker = None


def get_engine() -> AsyncEngine:
    """Retrieve the initialized global database engine."""
    if _engine is None:
        raise RuntimeError("Database engine has not been initialized. Call init_db() first.")
    return _engine


def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    """Retrieve the initialized global database sessionmaker."""
    if _sessionmaker is None:
        raise RuntimeError("Database sessionmaker has not been initialized. Call init_db() first.")
    return _sessionmaker


class Base(DeclarativeBase):
    """Declarative base class for all SQLAlchemy ORM models."""

    pass
