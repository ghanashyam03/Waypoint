from unittest.mock import patch

import httpx
import pytest
from personal_os.config import Settings
from personal_os.core.exceptions import ConfigurationError, LLMProviderError
from personal_os.llm import get_embedding_provider
from personal_os.llm.local_provider import LocalEmbeddingProvider
from personal_os.llm.openrouter_provider import OpenRouterEmbeddingProvider


def test_embedding_provider_selection() -> None:
    """Verifies that the embedding factory instantiates the correct adapter class."""
    # 1. Test OpenRouter selection
    settings_or = Settings(
        EMBEDDING_PROVIDER="openrouter",
        OPENROUTER_API_KEY="test-key",
    )
    provider_or = get_embedding_provider(settings_or)
    assert isinstance(provider_or, OpenRouterEmbeddingProvider)

    # 2. Test Local selection
    settings_local = Settings(
        EMBEDDING_PROVIDER="local",
        LOCAL_EMBEDDING_MODEL="mock-model",
    )
    provider_local = get_embedding_provider(settings_local)
    assert isinstance(provider_local, LocalEmbeddingProvider)

    # 3. Test Invalid configuration
    settings_inv = Settings(EMBEDDING_PROVIDER="invalid-provider")
    with pytest.raises(ConfigurationError) as exc_info:
        get_embedding_provider(settings_inv)
    assert "Unsupported Embedding provider config" in str(exc_info.value)


@pytest.mark.asyncio
async def test_openrouter_embedding_success() -> None:
    """Verifies that OpenRouterEmbeddingProvider generates embeddings on HTTP 200."""
    provider = OpenRouterEmbeddingProvider(
        api_key="test-api-key", model="text-embedding-3-small", max_retries=1
    )

    mock_resp = httpx.Response(
        status_code=200, json={"data": [{"index": 0, "embedding": [0.1, 0.2, 0.3]}]}
    )

    with patch("httpx.AsyncClient.post", return_value=mock_resp):
        res = await provider.embed(["hello"])
        assert res == [[0.1, 0.2, 0.3]]


@pytest.mark.asyncio
async def test_openrouter_embedding_missing_key() -> None:
    """Verifies that OpenRouterEmbeddingProvider raises error when API key is missing."""
    provider = OpenRouterEmbeddingProvider(api_key=None, model="text-embedding-3-small")
    with pytest.raises(LLMProviderError) as exc_info:
        await provider.embed(["hello"])
    assert "OpenRouter API key is missing" in str(exc_info.value)


@pytest.mark.asyncio
async def test_openrouter_embedding_http_error() -> None:
    """Verifies that OpenRouterEmbeddingProvider raises LLMProviderError on HTTP failure."""
    provider = OpenRouterEmbeddingProvider(
        api_key="test-key", model="text-embedding-3-small", max_retries=1
    )
    mock_resp = httpx.Response(status_code=500, content="Error")

    with patch("httpx.AsyncClient.post", return_value=mock_resp):
        with pytest.raises(LLMProviderError) as exc_info:
            await provider.embed(["hello"])
        assert "OpenRouter embedding API error" in str(exc_info.value)


@pytest.mark.asyncio
async def test_openrouter_embedding_malformed_response() -> None:
    """Verifies that OpenRouterEmbeddingProvider raises LLMProviderError on malformed JSON payload."""
    provider = OpenRouterEmbeddingProvider(
        api_key="test-key", model="text-embedding-3-small", max_retries=1
    )
    mock_resp = httpx.Response(
        status_code=200, json={"data": [{"no_embedding_field": 123}]}
    )

    with patch("httpx.AsyncClient.post", return_value=mock_resp):
        with pytest.raises(LLMProviderError):
            await provider.embed(["hello"])


@pytest.mark.asyncio
async def test_local_embedding_mock_mode() -> None:
    """Verifies that LocalEmbeddingProvider returns vectors of correct size in mock mode."""
    provider = LocalEmbeddingProvider(model_name="mock-model")
    res = await provider.embed(["test sentence"])
    assert len(res) == 1
    assert len(res[0]) == 384  # Default dimension in settings config
    assert res[0][0] == 0.1


@pytest.mark.asyncio
async def test_local_embedding_default_dimension_matches_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verifies default local embeddings produce the configured 384-dimensional vectors."""
    settings = Settings(
        EMBEDDING_PROVIDER="local",
        LOCAL_EMBEDDING_MODEL="all-MiniLM-L6-v2",
        VECTOR_DIMENSION=384,
    )

    class FakeEmbedding:
        def tolist(self) -> list[float]:
            return [0.1] * settings.VECTOR_DIMENSION

    class FakeModel:
        def encode(self, texts: list[str]) -> list[FakeEmbedding]:
            return [FakeEmbedding() for _ in texts]

    provider = LocalEmbeddingProvider(model_name=settings.LOCAL_EMBEDDING_MODEL)
    monkeypatch.setattr(provider, "_load_model", lambda: FakeModel())

    res = await provider.embed(["dimension check"])

    assert len(res[0]) == settings.VECTOR_DIMENSION


@pytest.mark.asyncio
async def test_local_embedding_transformer_error() -> None:
    """Verifies that LocalEmbeddingProvider handles import/runtime errors cleanly."""
    provider = LocalEmbeddingProvider(model_name="non-existent-model")

    # Mock sentence_transformers import error selectively
    real_import = __import__

    def mock_import(name, *args, **kwargs):
        if name == "sentence_transformers":
            raise ImportError("No module named sentence_transformers")
        return real_import(name, *args, **kwargs)

    with patch("builtins.__import__", side_effect=mock_import):
        with pytest.raises(LLMProviderError) as exc_info:
            await provider.embed(["hello"])
        assert "Local embedding dependencies not installed" in str(exc_info.value)
