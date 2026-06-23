from typing import Any

from pydantic import BaseModel, Field


class ErrorDetail(BaseModel):
    field: str | None = Field(
        default=None, description="The field that caused the error, if applicable."
    )
    message: str = Field(description="Detailed error message.")


class ErrorResponse(BaseModel):
    error: str = Field(
        description="A machine-readable error code/identifier (e.g. LLM_PROVIDER_ERROR)."
    )
    message: str = Field(description="A human-readable description of the error.")
    details: dict[str, Any] | None = Field(
        default=None, description="Additional context or validation details."
    )
