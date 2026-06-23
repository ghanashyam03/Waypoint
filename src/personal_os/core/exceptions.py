from typing import Any


class PersonalOSError(Exception):
    """Base exception for all Personal OS application-specific errors."""

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class ConfigurationError(PersonalOSError):
    """Raised when there is a missing, invalid, or mismatched configuration."""


class LLMProviderError(PersonalOSError):
    """Raised when communication with or processing in an LLM provider fails."""


class IntegrationError(PersonalOSError):
    """Raised when an external API or service integration fails (e.g. Google Calendar)."""


class StorageError(PersonalOSError):
    """Raised when database, cache, or file system storage operations fail."""
