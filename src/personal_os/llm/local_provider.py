import time
from typing import Any

from personal_os.core.exceptions import LLMProviderError
from personal_os.core.logging import get_logger
from personal_os.llm.base import EmbeddingProvider, LLMProvider, LLMResponse, Message

logger = get_logger(__name__)


class LocalModelProvider(LLMProvider):
    """LLM provider wrapper that loads models locally using Hugging Face transformers."""

    def __init__(self, model_path: str | None, timeout: float = 30.0) -> None:
        self.model_path = model_path
        self.timeout = timeout
        self._pipeline: Any = None

    def _load_pipeline(self) -> Any:
        """Lazily imports and instantiates the transformers pipeline."""
        if self._pipeline is not None:
            return self._pipeline

        if not self.model_path:
            raise LLMProviderError(
                "Local model path or identifier is not configured. Please set LOCAL_MODEL_PATH."
            )

        # Allow bypass for testing or validation without heavy downloads
        if self.model_path == "mock-model":
            self._pipeline = "mock"
            return self._pipeline

        try:
            import torch
            from transformers import pipeline

            logger.info(
                "Loading local model via Hugging Face pipeline...",
                model_path=self.model_path,
            )

            # Setup device mapping and torch dtype based on GPU availability
            device_map = "auto" if torch.cuda.is_available() else None
            torch_dtype = torch.float16 if torch.cuda.is_available() else torch.float32

            self._pipeline = pipeline(
                "text-generation",
                model=self.model_path,
                torch_dtype=torch_dtype,
                device_map=device_map,
            )
            return self._pipeline
        except ImportError as e:
            logger.error(
                "Required ML libraries are missing (torch, transformers)", error=str(e)
            )
            raise LLMProviderError(
                f"Local model dependencies not installed. Ensure torch and transformers are available: {str(e)}"
            )
        except Exception as e:
            logger.error(
                "Failed to initialize local model pipeline",
                error=str(e),
                model_path=self.model_path,
            )
            raise LLMProviderError(
                f"Failed to load local model from path '{self.model_path}': {str(e)}"
            )

    async def complete(self, prompt: str, **kwargs: Any) -> LLMResponse:
        start_time = time.perf_counter()
        pipe = self._load_pipeline()

        # Handle mock mode execution for tests
        if pipe == "mock":
            latency_ms = (time.perf_counter() - start_time) * 1000.0
            return LLMResponse(
                text="Mock local response for: " + prompt[:30],
                model_name="mock-model",
                provider_name="LocalModel",
                latency_ms=latency_ms,
                raw_response={"mock": True},
            )

        try:
            max_new_tokens = kwargs.pop("max_new_tokens", kwargs.pop("max_tokens", 256))

            # Run text generation synchronously (or in threads if needed)
            import asyncio
            # Run the blocking transformers generation in a separate thread and enforce timeout
            result = await asyncio.wait_for(
                asyncio.to_thread(pipe, prompt, max_new_tokens=max_new_tokens, **kwargs),
                timeout=self.timeout,
            )

            generated_text = result[0]["generated_text"]

            # Remove prompt prefix if returned by transformers pipeline
            if generated_text.startswith(prompt):
                generated_text = generated_text[len(prompt) :]

            latency_ms = (time.perf_counter() - start_time) * 1000.0
            return LLMResponse(
                text=generated_text.strip(),
                model_name=self.model_path or "local",
                provider_name="LocalModel",
                latency_ms=latency_ms,
                raw_response={"result": result},
            )
        except Exception as e:
            logger.error("Local model generation error", error=str(e))
            raise LLMProviderError(f"Local inference generation failure: {str(e)}")

    async def chat(self, messages: list[Message], **kwargs: Any) -> LLMResponse:
        # Formulate a prompt string from the list of chat messages using standard ChatML format
        prompt = ""
        for m in messages:
            prompt += f"<|im_start|>{m.role}\n{m.content}<|im_end|>\n"
        prompt += "<|im_start|>assistant\n"

        return await self.complete(prompt, **kwargs)


class LocalEmbeddingProvider(EmbeddingProvider):
    """Embedding provider wrapper that loads models locally using sentence-transformers."""

    def __init__(self, model_name: str = "all-MiniLM-L6-v2") -> None:
        self.model_name = model_name
        self._model: Any = None

    def _load_model(self) -> Any:
        """Lazily imports and instantiates the sentence-transformers model."""
        if self._model is not None:
            return self._model

        if self.model_name == "mock-model":
            self._model = "mock"
            return self._model

        try:
            from sentence_transformers import SentenceTransformer

            logger.info("Loading local embedding model...", model_name=self.model_name)
            self._model = SentenceTransformer(self.model_name)
            return self._model
        except ImportError as e:
            logger.error(
                "Required ML libraries are missing (sentence-transformers)",
                error=str(e),
            )
            raise LLMProviderError(
                f"Local embedding dependencies not installed. Ensure sentence-transformers is available: {str(e)}"
            )
        except Exception as e:
            logger.error(
                "Failed to initialize local embedding model",
                error=str(e),
                model_name=self.model_name,
            )
            raise LLMProviderError(
                f"Failed to load local embedding model '{self.model_name}': {str(e)}"
            )

    async def embed(self, texts: list[str]) -> list[list[float]]:
        model = self._load_model()

        if model == "mock":
            from personal_os.config import get_settings

            dim = get_settings().VECTOR_DIMENSION
            return [[0.1] * dim for _ in texts]

        try:
            import asyncio

            # Run the blocking sentence-transformers encoding in a separate thread pool
            embeddings = await asyncio.to_thread(model.encode, texts)
            return [e.tolist() for e in embeddings]
        except Exception as e:
            logger.error("Local embedding generation error", error=str(e))
            raise LLMProviderError(f"Local embedding generation failure: {str(e)}")
