from personal_os.config import Settings, get_settings
from personal_os.core.exceptions import ConfigurationError
from personal_os.llm.base import EmbeddingProvider, LLMProvider
from personal_os.llm.local_provider import LocalEmbeddingProvider, LocalModelProvider
from personal_os.llm.ollama_provider import OllamaProvider
from personal_os.llm.openrouter_provider import (
    OpenRouterEmbeddingProvider,
    OpenRouterProvider,
)


def get_provider(settings: Settings | None = None) -> LLMProvider:
    """Returns a concrete implementation of LLMProvider based on configuration.

    Args:
        settings: Settings singleton override, default is cached get_settings().

    Raises:
        ConfigurationError: If the configured provider choice is not recognized.
    """
    if settings is None:
        settings = get_settings()

    provider_choice = settings.LLM_PROVIDER.strip().lower()

    if provider_choice == "openrouter":
        return OpenRouterProvider(
            api_key=settings.OPENROUTER_API_KEY,
            model=settings.OPENROUTER_MODEL,
            connect_timeout=settings.LLM_CONNECT_TIMEOUT,
            read_timeout=settings.LLM_READ_TIMEOUT,
        )
    elif provider_choice == "ollama":
        return OllamaProvider(
            host=settings.OLLAMA_HOST,
            model=settings.OLLAMA_MODEL,
            connect_timeout=settings.LLM_CONNECT_TIMEOUT,
            read_timeout=settings.LLM_READ_TIMEOUT,
        )
    elif provider_choice == "local":
        return LocalModelProvider(
            model_path=settings.LOCAL_MODEL_PATH,
            timeout=settings.LLM_READ_TIMEOUT,
        )
    else:
        raise ConfigurationError(
            f"Unsupported LLM provider config: '{settings.LLM_PROVIDER}'. "
            "Supported providers are: 'openrouter', 'ollama', 'local'."
        )


def get_embedding_provider(settings: Settings | None = None) -> EmbeddingProvider:
    """Returns a concrete implementation of EmbeddingProvider based on configuration.

    Args:
        settings: Settings singleton override, default is cached get_settings().

    Raises:
        ConfigurationError: If the configured provider choice is not recognized.
    """
    if settings is None:
        settings = get_settings()

    provider_choice = settings.EMBEDDING_PROVIDER.strip().lower()

    if provider_choice == "openrouter":
        return OpenRouterEmbeddingProvider(
            api_key=settings.OPENROUTER_API_KEY,
            model=settings.OPENROUTER_EMBEDDING_MODEL,
            connect_timeout=settings.LLM_CONNECT_TIMEOUT,
            read_timeout=settings.LLM_READ_TIMEOUT,
        )
    elif provider_choice == "local":
        return LocalEmbeddingProvider(
            model_name=settings.LOCAL_EMBEDDING_MODEL,
        )
    else:
        raise ConfigurationError(
            f"Unsupported Embedding provider config: '{settings.EMBEDDING_PROVIDER}'. "
            "Supported embedding providers are: 'openrouter', 'local'."
        )
