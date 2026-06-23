from abc import ABC, abstractmethod
from typing import Any

from pydantic import BaseModel, Field


class Message(BaseModel):
    """Represents a chat message in the LLM conversation."""

    role: str = Field(
        ..., description="Role of the message author (e.g. system, user, assistant)"
    )
    content: str = Field(..., description="Content of the message text")


class LLMResponse(BaseModel):
    """Standardized response schema returned by all LLM providers."""

    text: str = Field(..., description="The generated completion/response text")
    model_name: str = Field(
        ..., description="The name of the model that generated the text"
    )
    provider_name: str = Field(
        ..., description="The name of the provider utilized (e.g., OpenRouter, Ollama)"
    )
    token_usage: dict[str, int] | None = Field(
        default=None, description="Token usage details if available"
    )
    latency_ms: float = Field(
        ..., description="Latency of the completion request in milliseconds"
    )
    raw_response: dict[str, Any] | None = Field(
        default=None, description="The raw API response dictionary for debugging"
    )


class LLMProvider(ABC):
    """Abstract interface class that all LLM provider adapters must implement."""

    @abstractmethod
    async def complete(self, prompt: str, **kwargs: Any) -> LLMResponse:
        """Sends a simple single-turn prompt to the model and returns the response."""
        pass

    @abstractmethod
    async def chat(self, messages: list[Message], **kwargs: Any) -> LLMResponse:
        """Sends a multi-turn chat message history to the model and returns the response."""
        pass


class EmbeddingProvider(ABC):
    """Abstract interface class that all embedding provider adapters must implement."""

    @abstractmethod
    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Generates high-dimensional vector embeddings for a list of input texts.

        Args:
            texts: List of string inputs to embed.

        Returns:
            A list of float lists, representing the vector embeddings.
        """
        pass
