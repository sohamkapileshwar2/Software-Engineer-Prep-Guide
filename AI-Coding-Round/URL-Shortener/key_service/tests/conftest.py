import pytest

from app.config import Settings, load_settings


@pytest.fixture
def settings() -> Settings:
    return load_settings()
