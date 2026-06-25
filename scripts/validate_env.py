"""Validate local Personal OS environment configuration."""

from __future__ import annotations

import sys
from pathlib import Path

from personal_os.config.settings import Settings


def validate_env(env_file: str = ".env") -> None:
    env_path = Path(env_file)
    if not env_path.exists():
        raise ValueError(f"{env_file} does not exist.")

    settings = Settings(_env_file=str(env_path))  # type: ignore[call-arg]
    missing: list[str] = []

    if not settings.OPENROUTER_API_KEY or settings.OPENROUTER_API_KEY.startswith("your-"):
        missing.append("OPENROUTER_API_KEY")
    if not settings.APP_PASSWORD_HASH:
        missing.append("APP_PASSWORD_HASH")
    if settings.SECRET_KEY == "change-me-in-production-please":
        missing.append("SECRET_KEY")
    if settings.VECTOR_DIMENSION <= 0:
        missing.append("VECTOR_DIMENSION")

    if missing:
        joined = ", ".join(missing)
        raise ValueError(f"Missing or placeholder configuration values: {joined}")

    if settings.EMBEDDING_PROVIDER.lower() == "local":
        expected = 384 if settings.LOCAL_EMBEDDING_MODEL == "all-MiniLM-L6-v2" else None
        if expected is not None and settings.VECTOR_DIMENSION != expected:
            raise ValueError(
                "VECTOR_DIMENSION must be 384 for LOCAL_EMBEDDING_MODEL="
                "all-MiniLM-L6-v2."
            )


def main() -> int:
    try:
        validate_env(sys.argv[1] if len(sys.argv) > 1 else ".env")
    except Exception as exc:
        print(f"Environment validation failed: {exc}", file=sys.stderr)
        return 1

    print("Environment validation passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
