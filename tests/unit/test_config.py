from personal_os.config import Settings, get_settings


def test_settings_load() -> None:
    """Verifies that settings can be loaded and default configuration checks pass."""
    settings = get_settings()
    assert isinstance(settings, Settings)
    assert settings.ENV in ("development", "production")
    assert settings.VECTOR_DIMENSION > 0


def test_settings_singleton() -> None:
    """Verifies that get_settings() behaves as a singleton using lru_cache."""
    s1 = get_settings()
    s2 = get_settings()
    assert s1 is s2
