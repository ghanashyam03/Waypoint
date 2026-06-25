from unittest.mock import patch

import httpx
import pytest
from personal_os.config import Settings
from personal_os.core.exceptions import ConfigurationError, LLMProviderError
from personal_os.llm.base import Message
from personal_os.llm.factory import get_provider
from personal_os.llm.local_provider import LocalModelProvider
from personal_os.llm.ollama_provider import OllamaProvider
from personal_os.llm.openrouter_provider import OpenRouterProvider


@pytest.mark.asyncio
async def test_openrouter_provider_success() -> None:
    """Verifies that OpenRouterProvider requests parse successfully on HTTP 200."""
    provider = OpenRouterProvider(
        api_key="test-api-key", model="gemini-flash", max_retries=1
    )

    mock_resp = httpx.Response(
        status_code=200,
        json={
            "choices": [
                {"message": {"role": "assistant", "content": "Gemini response"}}
            ],
            "usage": {"prompt_tokens": 12, "completion_tokens": 8, "total_tokens": 20},
        },
    )

    with patch("httpx.AsyncClient.post", return_value=mock_resp):
        response = await provider.complete("Test prompt")
        assert response.text == "Gemini response"
        assert response.model_name == "gemini-flash"
        assert response.provider_name == "OpenRouter"
        assert response.token_usage is not None
        assert response.token_usage["total_tokens"] == 20
        assert response.latency_ms > 0


@pytest.mark.asyncio
async def test_openrouter_provider_http_error() -> None:
    """Verifies that OpenRouterProvider raises LLMProviderError on HTTP failure codes."""
    provider = OpenRouterProvider(
        api_key="test-api-key", model="gemini-flash", max_retries=1
    )
    mock_resp = httpx.Response(status_code=500, content="Internal Service Error")

    with patch("httpx.AsyncClient.post", return_value=mock_resp):
        with pytest.raises(LLMProviderError) as exc_info:
            await provider.complete("Test prompt")
        assert "OpenRouter API error (HTTP 500)" in str(exc_info.value)


@pytest.mark.asyncio
async def test_openrouter_provider_falls_back_on_rate_limit() -> None:
    """Verifies that OpenRouterProvider retries the next model after a 429."""
    provider = OpenRouterProvider(
        api_key="test-api-key",
        model="primary/free",
        fallback_models=["fallback/free"],
        max_retries=1,
    )

    rate_limited = httpx.Response(status_code=429, content="rate limited")
    ok = httpx.Response(
        status_code=200,
        json={"choices": [{"message": {"content": "fallback response"}}]},
    )

    with patch("httpx.AsyncClient.post", side_effect=[rate_limited, ok]) as post:
        response = await provider.complete("Test prompt")

    assert response.text == "fallback response"
    assert response.model_name == "fallback/free"
    assert post.call_args_list[0].kwargs["json"]["model"] == "primary/free"
    assert post.call_args_list[1].kwargs["json"]["model"] == "fallback/free"


@pytest.mark.asyncio
async def test_ollama_provider_success() -> None:
    """Verifies that OllamaProvider chat completions parse successfully on HTTP 200."""
    provider = OllamaProvider(
        host="http://localhost:11434", model="llama3", max_retries=1
    )

    mock_resp = httpx.Response(
        status_code=200,
        json={
            "message": {"role": "assistant", "content": "Llama response"},
            "prompt_eval_count": 15,
            "eval_count": 10,
        },
    )

    with patch("httpx.AsyncClient.post", return_value=mock_resp):
        msg = Message(role="user", content="Hello Llama")
        response = await provider.chat([msg])
        assert response.text == "Llama response"
        assert response.provider_name == "Ollama"
        assert response.token_usage is not None
        assert response.token_usage["total_tokens"] == 25


@pytest.mark.asyncio
async def test_local_provider_mock_execution() -> None:
    """Verifies that LocalModelProvider operates successfully in mock mode."""
    provider = LocalModelProvider(model_path="mock-model")
    response = await provider.complete("Input prompt")
    assert "Mock local response" in response.text
    assert response.provider_name == "LocalModel"


def test_llm_factory_selection() -> None:
    """Verifies that factory.get_provider returns the correct adapter type based on configuration."""
    # 1. Test OpenRouter select
    settings_or = Settings(LLM_PROVIDER="openrouter", OPENROUTER_API_KEY="test-key")
    provider_or = get_provider(settings_or)
    assert isinstance(provider_or, OpenRouterProvider)

    # 2. Test Ollama select
    settings_ol = Settings(LLM_PROVIDER="ollama")
    provider_ol = get_provider(settings_ol)
    assert isinstance(provider_ol, OllamaProvider)

    # 3. Test Local Model select
    settings_loc = Settings(LLM_PROVIDER="local", LOCAL_MODEL_PATH="mock-model")
    provider_loc = get_provider(settings_loc)
    assert isinstance(provider_loc, LocalModelProvider)

    # 4. Test Invalid provider configuration
    settings_inv = Settings(LLM_PROVIDER="unsupported-provider")
    with pytest.raises(ConfigurationError) as exc_info:
        get_provider(settings_inv)
    assert "Unsupported LLM provider config" in str(exc_info.value)
