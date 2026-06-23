from personal_os.core.exceptions import (
    ConfigurationError,
    IntegrationError,
    LLMProviderError,
    PersonalOSError,
    StorageError,
)
from personal_os.core.logging import configure_logging, correlation_id_var, get_logger


def test_exception_inheritance() -> None:
    """Verifies that all domain exceptions derive from PersonalOSError."""
    assert issubclass(ConfigurationError, PersonalOSError)
    assert issubclass(LLMProviderError, PersonalOSError)
    assert issubclass(IntegrationError, PersonalOSError)
    assert issubclass(StorageError, PersonalOSError)

    # Validate constructor arguments mapping
    msg = "Operation failed"
    details = {"record_id": 42}
    err = PersonalOSError(msg, details)
    assert err.message == msg
    assert err.details == details


def test_correlation_id_lifecycle() -> None:
    """Validates trace correlation ID contextvar binding and retrieval."""
    assert correlation_id_var.get() is None
    token = correlation_id_var.set("trace-12345")
    assert correlation_id_var.get() == "trace-12345"
    correlation_id_var.reset(token)
    assert correlation_id_var.get() is None


def test_logger_retrieval() -> None:
    """Ensures structlog wrapper behaves correctly and log levels register without error."""
    configure_logging(env="development", log_level="DEBUG")
    log = get_logger("test_module")
    assert log is not None
