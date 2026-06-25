import importlib.util
from pathlib import Path

import pytest

VALIDATE_ENV_PATH = Path(__file__).resolve().parents[2] / "scripts" / "validate_env.py"
spec = importlib.util.spec_from_file_location("validate_env", VALIDATE_ENV_PATH)
assert spec and spec.loader
validate_env_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(validate_env_module)
validate_env = validate_env_module.validate_env


def test_validate_env_fails_fast_for_missing_required_value(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text(
        "\n".join(
            [
                "OPENROUTER_API_KEY=your-openrouter-api-key-here",
                "APP_PASSWORD_HASH=",
                "SECRET_KEY=change-me-in-production-please",
                "VECTOR_DIMENSION=384",
                "EMBEDDING_PROVIDER=local",
                "LOCAL_EMBEDDING_MODEL=all-MiniLM-L6-v2",
            ]
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError) as exc_info:
        validate_env(str(env))

    message = str(exc_info.value)
    assert "OPENROUTER_API_KEY" in message
    assert "APP_PASSWORD_HASH" in message
    assert "SECRET_KEY" in message


def test_validate_env_rejects_local_embedding_dimension_mismatch(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text(
        "\n".join(
            [
                "OPENROUTER_API_KEY=sk-or-test",
                "APP_PASSWORD_HASH=$2b$12$testtesttesttesttesttesttesttesttesttesttesttesttes",
                "SECRET_KEY=0123456789abcdef0123456789abcdef",
                "VECTOR_DIMENSION=1536",
                "EMBEDDING_PROVIDER=local",
                "LOCAL_EMBEDDING_MODEL=all-MiniLM-L6-v2",
            ]
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="VECTOR_DIMENSION must be 384"):
        validate_env(str(env))
