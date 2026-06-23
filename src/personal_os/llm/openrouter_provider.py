import asyncio
import time
from typing import Any

import httpx

from personal_os.core.exceptions import LLMProviderError
from personal_os.core.logging import get_logger
from personal_os.llm.base import EmbeddingProvider, LLMProvider, LLMResponse, Message

logger = get_logger(__name__)


class OpenRouterProvider(LLMProvider):
    """LLM provider wrapper for the OpenRouter API service."""

    def __init__(
        self,
        api_key: str | None,
        model: str,
        base_url: str = "https://openrouter.ai/api/v1",
        timeout: float = 30.0,
        max_retries: int = 3,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.base_url = base_url
        self.timeout = timeout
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
        start_time = time.perf_counter()
        attempt = 0
        backoff = 1.0

        while True:
            attempt += 1
            try:
                async with httpx.AsyncClient(timeout=self.timeout) as client:
                    response = await client.post(url, headers=headers, json=payload)

                    if response.status_code != 200:
                        logger.error(
                            "OpenRouter request failed",
                            status_code=response.status_code,
                            body=response.text,
                            attempt=attempt,
                        )
                        raise LLMProviderError(
                            f"OpenRouter API error (HTTP {response.status_code}): {response.text}"
                        )

                    data = response.json()
                    latency_ms = (time.perf_counter() - start_time) * 1000.0

                    try:
                        text = data["choices"][0]["message"]["content"]
                        usage = data.get("usage", {})
                        token_usage = {
                            "prompt_tokens": usage.get("prompt_tokens", 0),
                            "completion_tokens": usage.get("completion_tokens", 0),
                            "total_tokens": usage.get("total_tokens", 0),
                        }

                        return LLMResponse(
                            text=text,
                            model_name=self.model,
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
                logger.warning(
                    "Network error during OpenRouter call",
                    attempt=attempt,
                    max_retries=self.max_retries,
                    error=str(e),
                )
                if attempt >= self.max_retries:
                    raise LLMProviderError(
                        f"OpenRouter API call failed after {self.max_retries} attempts: {str(e)}"
                    )
                await asyncio.sleep(backoff)
                backoff *= 2.0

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
        timeout: float = 30.0,
        max_retries: int = 3,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.base_url = base_url
        self.timeout = timeout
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

        while True:
            attempt += 1
            try:
                async with httpx.AsyncClient(timeout=self.timeout) as client:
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
