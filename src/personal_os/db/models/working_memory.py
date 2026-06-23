import datetime
from typing import Any

from pydantic import BaseModel, Field


class WorkingMemoryEntry(BaseModel):
    """Pydantic model representing a short-term working memory entry stored in Redis."""

    key: str = Field(
        ...,
        description="Unique key for the entry, usually prefixed (e.g. 'wm:session:x')",
    )
    value: Any = Field(
        ...,
        description="Structured data stored in the working memory (serializable to JSON)",
    )
    created_at: datetime.datetime = Field(
        default_factory=lambda: datetime.datetime.now(datetime.timezone.utc),
        description="Time when the entry was written to Redis",
    )
    ttl_seconds: int | None = Field(
        default=None, description="Time to live in seconds, if applicable"
    )
