import datetime

from pydantic import BaseModel, Field


class ReasoningFactor(BaseModel):
    """Represents a single deterministic scoring factor (e.g. urgency, importance)."""

    name: str = Field(
        ..., description="The name of the scoring factor (e.g. Urgency, Importance)"
    )
    value: float = Field(
        ..., description="The raw unweighted score feature value in range [0, 1]"
    )
    contribution: float = Field(
        ..., description="The weighted contribution of this factor to the score"
    )
    description: str = Field(
        ..., description="Human-readable detail/reason for the score assignment"
    )


class PriorityItem(BaseModel):
    """Represents an item scored and ranked for prioritization."""

    item_id: str = Field(..., description="The stringified UUID or ID of the item")
    item_type: str = Field(
        ..., description="The entity type: 'task', 'commitment', or 'goal'"
    )
    title: str = Field(..., description="The title of the item")
    deterministic_score: float = Field(
        ..., description="The calculated deterministic score"
    )
    qualitative_adjustment: float = Field(
        default=0.0, description="The adjustment factor from the LLM"
    )
    final_score: float = Field(
        ..., description="The final combined score used for ranking"
    )
    reasoning_factors: list[ReasoningFactor] = Field(
        default_factory=list, description="A list of contributing reasoning factors"
    )
    rationale: str = Field(
        ..., description="A narrative rationale explaining the item's ranking"
    )


class RiskItem(BaseModel):
    """Represents an identified risk, such as a neglected task or risky deadline."""

    item_id: str = Field(..., description="The ID of the at-risk item")
    item_type: str = Field(
        ..., description="The type of the item: 'task', 'commitment', or 'goal'"
    )
    title: str = Field(..., description="The title of the item")
    severity: str = Field(..., description="Severity level: 'high', 'medium', or 'low'")
    reason: str = Field(
        ..., description="The descriptive reason why this item is marked as at-risk"
    )


class ScheduleBlock(BaseModel):
    """Represents a scheduled block of time assigned to a priority item."""

    item_id: str = Field(..., description="The ID of the scheduled item")
    item_type: str = Field(..., description="The type of the item")
    title: str = Field(..., description="The title of the item")
    start_time: datetime.datetime = Field(..., description="The start timestamp")
    end_time: datetime.datetime = Field(..., description="The end timestamp")
    duration_minutes: int = Field(..., description="The duration in minutes")


class Recommendation(BaseModel):
    """The final structured output artifact containing prioritized recommendations and schedule."""

    as_of_timestamp: datetime.datetime = Field(
        default_factory=lambda: datetime.datetime.now(datetime.timezone.utc),
        description="Timestamp when the recommendation was generated",
    )
    prioritized_items: list[PriorityItem] = Field(
        default_factory=list, description="The ordered list of prioritized items"
    )
    risk_items: list[RiskItem] = Field(
        default_factory=list, description="Surfaced risks and neglected commitments"
    )
    schedule: list[ScheduleBlock] = Field(
        default_factory=list,
        description="Daily focus schedule blocks mapped into free time",
    )
    unscheduled_items: list[PriorityItem] = Field(
        default_factory=list,
        description="High-priority items that did not fit in the schedule",
    )
    degraded: bool = Field(
        default=False,
        description="Flag indicating if the recommendation was built in degraded mode",
    )
    degraded_note: str | None = Field(
        default=None, description="Explains what failed or is missing if degraded"
    )
