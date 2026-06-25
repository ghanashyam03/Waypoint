import asyncio
import time
from collections.abc import Iterable
from typing import Any

import httpx

from personal_os.core.exceptions import LLMProviderError
from personal_os.core.logging import get_logger
from personal_os.llm.base import EmbeddingProvider, LLMProvider, LLMResponse, Message

logger = get_logger(__name__)

DEFAULT_FREE_MODEL_FALLBACKS = (
    "openai/gpt-oss-20b:free",
    "qwen/qwen3-coder:free",
    "meta-llama/llama-3.3-70b-instruct:free",
    "openrouter/free",
)

_FALLBACK_STATUS_CODES = {404, 408, 409, 422, 429, 500, 502, 503, 504}


def _dedupe_models(models: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for model in models:
        cleaned = model.strip()
        if cleaned and cleaned not in seen:
            result.append(cleaned)
            seen.add(cleaned)
    return result


class OpenRouterProvider(LLMProvider):
    """LLM provider wrapper for the OpenRouter API service."""

    def __init__(
        self,
        api_key: str | None,
        model: str,
        fallback_models: list[str] | None = None,
        base_url: str = "https://openrouter.ai/api/v1",
        connect_timeout: float = 10.0,
        read_timeout: float = 30.0,
        max_retries: int = 3,
     ) -> None:
        self.api_key = api_key
        self.model = model
        configured_fallbacks = fallback_models or list(DEFAULT_FREE_MODEL_FALLBACKS)
        self.fallback_models = _dedupe_models([model, *configured_fallbacks])
        self.base_url = base_url
        self.connect_timeout = connect_timeout
        self.read_timeout = read_timeout
        self.max_retries = max_retries

    async def _request(self, payload: dict[str, Any]) -> LLMResponse:
        if not self.api_key:
            raise LLMProviderError(
                "OpenRouter API key is missing. Please set OPENROUTER_API_KEY."
            )

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://github.com/personal-os/personal-os",
            "X-Title": "Personal OS",
        }

        url = f"{self.base_url}/chat/completions"
        overall_start = time.perf_counter()
        last_error: str | None = None

        timeout_config = httpx.Timeout(self.read_timeout, connect=self.connect_timeout)
        async with httpx.AsyncClient(timeout=timeout_config) as client:
            for model_name in self.fallback_models:
                model_payload = {**payload, "model": model_name}
                attempt = 0
                backoff = 1.0

                while attempt < self.max_retries:
                    attempt += 1
                    try:
                        response = await client.post(
                            url, headers=headers, json=model_payload
                        )

                        if response.status_code != 200:
                            last_error = (
                                f"OpenRouter API error (HTTP {response.status_code}): "
                                f"{response.text}"
                            )
                            logger.warning(
                                "OpenRouter request failed",
                                status_code=response.status_code,
                                body=response.text,
                                attempt=attempt,
                                model=model_name,
                            )
                            if response.status_code in _FALLBACK_STATUS_CODES:
                                break
                            raise LLMProviderError(last_error)

                        data = response.json()
                        latency_ms = (time.perf_counter() - overall_start) * 1000.0

                        try:
                            choice = data["choices"][0]
                            message = choice.get("message", {})
                            text = message.get("content") or choice.get("text")
                            if not isinstance(text, str) or not text.strip():
                                last_error = (
                                    "OpenRouter response did not include text content."
                                )
                                logger.warning(
                                    "OpenRouter response missing text content",
                                    attempt=attempt,
                                    model=model_name,
                                )
                                break
                            usage = data.get("usage", {})
                            token_usage = {
                                "prompt_tokens": usage.get("prompt_tokens", 0),
                                "completion_tokens": usage.get("completion_tokens", 0),
                                "total_tokens": usage.get("total_tokens", 0),
                            }

                            if model_name != self.model:
                                logger.debug(
                                    "OpenRouter fallback model served response",
                                    configured_model=self.model,
                                    served_model=model_name,
                                )

                            return LLMResponse(
                                text=text,
                                model_name=model_name,
                                provider_name="OpenRouter",
                                token_usage=token_usage,
                                latency_ms=latency_ms,
                                raw_response=data,
                            )
                        except (KeyError, IndexError) as e:
                            raise LLMProviderError(
                                f"Malformed response structure from OpenRouter: {str(e)}"
                            )

                    except (httpx.HTTPError, asyncio.TimeoutError) as e:
                        last_error = str(e)
                        logger.warning(
                            "Network error during OpenRouter call",
                            attempt=attempt,
                            max_retries=self.max_retries,
                            model=model_name,
                            error=str(e),
                        )
                        if attempt >= self.max_retries:
                            break
                        await asyncio.sleep(backoff)
                        backoff *= 2.0

        raise LLMProviderError(
            "OpenRouter API call failed for all configured fallback models: "
            f"{', '.join(self.fallback_models)}. Last error: {last_error}"
        )

    async def complete(self, prompt: str, **kwargs: Any) -> LLMResponse:
        payload = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            **kwargs,
        }
        return await self._request(payload)

    async def chat(self, messages: list[Message], **kwargs: Any) -> LLMResponse:
        payload = {
            "model": self.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            **kwargs,
        }
        return await self._request(payload)


class OpenRouterEmbeddingProvider(EmbeddingProvider):
    """Embedding provider wrapper for the OpenRouter API service."""

    def __init__(
        self,
        api_key: str | None,
        model: str,
        base_url: str = "https://openrouter.ai/api/v1",
        connect_timeout: float = 10.0,
        read_timeout: float = 30.0,
        max_retries: int = 3,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.base_url = base_url
        self.connect_timeout = connect_timeout
        self.read_timeout = read_timeout
        self.max_retries = max_retries

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not self.api_key:
            raise LLMProviderError(
                "OpenRouter API key is missing. Please set OPENROUTER_API_KEY."
            )

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://github.com/personal-os/personal-os",
            "X-Title": "Personal OS",
        }

        url = f"{self.base_url}/embeddings"
        payload = {
            "model": self.model,
            "input": texts,
        }

        attempt = 0
        backoff = 1.0

        timeout_config = httpx.Timeout(self.read_timeout, connect=self.connect_timeout)
        while True:
            attempt += 1
            try:
                async with httpx.AsyncClient(timeout=timeout_config) as client:
                    response = await client.post(url, headers=headers, json=payload)

                    if response.status_code != 200:
                        logger.error(
                            "OpenRouter embedding request failed",
                            status_code=response.status_code,
                            body=response.text,
                            attempt=attempt,
                        )
                        raise LLMProviderError(
                            f"OpenRouter embedding API error (HTTP {response.status_code}): {response.text}"
                        )

                    data = response.json()
                    try:
                        sorted_data = sorted(data["data"], key=lambda x: x["index"])
                        return [item["embedding"] for item in sorted_data]
                    except (KeyError, TypeError, IndexError) as e:
                        raise LLMProviderError(
                            f"Malformed response structure from OpenRouter embeddings: {str(e)}"
                        )

            except (httpx.HTTPError, asyncio.TimeoutError) as e:
                logger.warning(
                    "Network error during OpenRouter embedding call",
                    attempt=attempt,
                    max_retries=self.max_retries,
                    error=str(e),
                )
                if attempt >= self.max_retries:
                    raise LLMProviderError(
                        f"OpenRouter embedding call failed after {self.max_retries} attempts: {str(e)}"
                    )
                await asyncio.sleep(backoff)
                backoff *= 2.0
