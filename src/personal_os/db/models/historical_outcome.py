import datetime
import uuid
from typing import Any

from personal_os.db.base import Base
from sqlalchemy import JSON, DateTime, Float, String, Text
from sqlalchemy.orm import Mapped, mapped_column


class HistoricalOutcome(Base):
    __tablename__ = "historical_outcomes"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    activity_type: Mapped[str] = mapped_column(String(50), nullable=False)
    activity_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    outcome_rating: Mapped[float | None] = mapped_column(Float, nullable=True)
    feedback: Mapped[str | None] = mapped_column(Text, nullable=True)
    context_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.datetime.now(datetime.timezone.utc),
        nullable=False,
    )
