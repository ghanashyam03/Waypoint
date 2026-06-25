from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    ENV: str = "development"
    LOG_LEVEL: str = "INFO"

    # Database & Redis Settings
    DATABASE_URL: str = Field(
        default="postgresql+asyncpg://postgres:postgres@localhost:5432/personal_os_dev"
    )
    REDIS_URL: str = Field(default="redis://localhost:6379/0")

    # LLM Provider Configuration
    LLM_PROVIDER: str = Field(default="openrouter")  # openrouter | ollama | local

    # Embedding Provider Configuration
    EMBEDDING_PROVIDER: str = Field(default="local")  # openrouter | local
    OPENROUTER_EMBEDDING_MODEL: str = Field(default="openai/text-embedding-3-small")
    LOCAL_EMBEDDING_MODEL: str = Field(default="all-MiniLM-L6-v2")

    # OpenRouter
    OPENROUTER_API_KEY: str | None = Field(default=None)
    OPENROUTER_MODEL: str = Field(default="openai/gpt-oss-20b:free")

    # Ollama
    OLLAMA_HOST: str = Field(default="http://localhost:11434")
    OLLAMA_MODEL: str = Field(default="llama3.1")

    # Local Model
    LOCAL_MODEL_PATH: str | None = Field(default=None)

    # LLM Timeout Configurations (Item 4a)
    LLM_CONNECT_TIMEOUT: float = Field(default=10.0)
    LLM_READ_TIMEOUT: float = Field(default=30.0)

    # Google Calendar
    GOOGLE_CALENDAR_CREDENTIALS_PATH: str = Field(default="secrets/credentials.json")
    GOOGLE_CALENDAR_TOKEN_PATH: str = Field(default="secrets/token.json")
    GOOGLE_OAUTH_REDIRECT_URI: str = Field(
        default="http://localhost:8000/api/calendar/callback"
    )

    # Single-User Auth (MVP)
    # Generate APP_PASSWORD_HASH via: python -c "import bcrypt; print(bcrypt.hashpw(b'yourpassword', bcrypt.gensalt()).decode())"
    APP_PASSWORD_HASH: str | None = Field(
        default=None,
        description="bcrypt hash of the single-user app password. Required for auth.",
    )
    SECRET_KEY: str = Field(
        default="change-me-in-production-please",
        description="Signing key for session cookies. Must be a long random string in production.",
    )
    USER_ID: str = Field(
        default="default",
        description="Single-user identifier used throughout the system.",
    )

    # Vector / Memory Configuration
    VECTOR_DIMENSION: int = Field(default=384)

    # Prioritization weights (sum to 1.0)
    PRIORITY_WEIGHT_URGENCY: float = Field(default=0.35)
    PRIORITY_WEIGHT_IMPORTANCE: float = Field(default=0.30)
    PRIORITY_WEIGHT_EFFORT: float = Field(
        default=0.15
    )  # weight for quick wins: 1.0 / (1.0 + effort_hours)
    PRIORITY_WEIGHT_NEGLECT: float = Field(default=0.10)  # weight for neglect boost
    PRIORITY_WEIGHT_GOAL: float = Field(default=0.10)  # weight for goal alignment

    # Prioritization threshold settings
    NEGLECT_DAYS_THRESHOLD: int = Field(
        default=7
    )  # Tau constant for neglect growth (in days)
    RISK_WINDOW_DAYS: int = Field(
        default=3
    )  # Window (in days) to check for risky deadlines
    GOAL_INACTIVITY_DAYS: int = Field(
        default=14
    )  # Window (in days) to check for goal inactivity


@lru_cache
def get_settings() -> Settings:
    """Returns a cached singleton of the application settings."""
    return Settings()
