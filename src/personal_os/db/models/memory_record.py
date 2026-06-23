import datetime
import enum
import uuid
from typing import Any

from personal_os.config import get_settings
from personal_os.db.base import Base
from pgvector.sqlalchemy import Vector
from sqlalchemy import JSON, DateTime, Float, String, Text
from sqlalchemy import Enum as SQLEnum
from sqlalchemy.orm import Mapped, mapped_column

settings = get_settings()


class MemoryType(str, enum.Enum):
    goal = "goal"
    preference = "preference"
    commitment = "commitment"
    outcome = "outcome"
    reflection = "reflection"


class MemoryRecord(Base):
    __tablename__ = "memory_records"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    content: Mapped[str] = mapped_column(Text, nullable=False)

    # Embedding column utilizing the pgvector PostgreSQL extension
    embedding: Mapped[Vector | None] = mapped_column(
        Vector(settings.VECTOR_DIMENSION), nullable=True
    )

    memory_type: Mapped[MemoryType] = mapped_column(
        SQLEnum(MemoryType, name="memory_type_enum", native_enum=True),
        nullable=False,
    )
    source: Mapped[str] = mapped_column(String(255), nullable=False)

    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.datetime.now(datetime.timezone.utc),
        nullable=False,
    )
    last_accessed_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.datetime.now(datetime.timezone.utc),
        onupdate=lambda: datetime.datetime.now(datetime.timezone.utc),
        nullable=False,
    )
    importance_score: Mapped[float | None] = mapped_column(
        Float, default=None, nullable=True
    )
    metadata_dict: Mapped[dict[str, Any] | None] = mapped_column(
        "metadata", JSON, nullable=True
    )


ZOOM_OUT_TODO = """
# TODO(prompt-3): Add vector similarity query method to retrieve relevant context items
# from long-term memory based on cosine distance.
"""
