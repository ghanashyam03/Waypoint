import asyncio
import time
from typing import Any

import httpx

from personal_os.core.exceptions import LLMProviderError
from personal_os.core.logging import get_logger
from personal_os.llm.base import LLMProvider, LLMResponse, Message

logger = get_logger(__name__)


class OllamaProvider(LLMProvider):
    """LLM provider wrapper for the locally running Ollama API service."""

    def __init__(
        self,
        host: str,
        model: str,
        connect_timeout: float = 10.0,
        read_timeout: float = 30.0,
        max_retries: int = 3,
    ) -> None:
        self.host = host.rstrip("/")
        self.model = model
        self.connect_timeout = connect_timeout
        self.read_timeout = read_timeout
        self.max_retries = max_retries

    async def _request(self, payload: dict[str, Any]) -> LLMResponse:
        url = f"{self.host}/api/chat"
        start_time = time.perf_counter()
        attempt = 0
        backoff = 1.0

        timeout_config = httpx.Timeout(self.read_timeout, connect=self.connect_timeout)
        while True:
            attempt += 1
            try:
                async with httpx.AsyncClient(timeout=timeout_config) as client:
                    response = await client.post(url, json=payload)

                    if response.status_code != 200:
                        logger.error(
                            "Ollama request failed",
                            status_code=response.status_code,
                            body=response.text,
                            attempt=attempt,
                        )
                        raise LLMProviderError(
                            f"Ollama API error (HTTP {response.status_code}): {response.text}"
                        )

                    data = response.json()
                    latency_ms = (time.perf_counter() - start_time) * 1000.0

                    try:
                        text = data["message"]["content"]
                        prompt_tokens = data.get("prompt_eval_count", 0)
                        completion_tokens = data.get("eval_count", 0)
                        token_usage = {
                            "prompt_tokens": prompt_tokens,
                            "completion_tokens": completion_tokens,
                            "total_tokens": prompt_tokens + completion_tokens,
                        }

                        return LLMResponse(
                            text=text,
                            model_name=self.model,
                            provider_name="Ollama",
                            token_usage=token_usage,
                            latency_ms=latency_ms,
                            raw_response=data,
                        )
                    except KeyError as e:
                        raise LLMProviderError(
                            f"Malformed response structure from Ollama: {str(e)}"
                        )

            except (httpx.HTTPError, asyncio.TimeoutError) as e:
                logger.warning(
                    "Network error during Ollama call",
                    attempt=attempt,
                    max_retries=self.max_retries,
                    error=str(e),
                )
                if attempt >= self.max_retries:
                    raise LLMProviderError(
                        f"Ollama API call failed after {self.max_retries} attempts: {str(e)}"
                    )
                await asyncio.sleep(backoff)
                backoff *= 2.0

    async def complete(self, prompt: str, **kwargs: Any) -> LLMResponse:
        payload = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
            **kwargs,
        }
        return await self._request(payload)

    async def chat(self, messages: list[Message], **kwargs: Any) -> LLMResponse:
        payload = {
            "model": self.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "stream": False,
            **kwargs,
        }
        return await self._request(payload)
