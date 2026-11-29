import os

import pytest

from app.config import ApiSettings, load_api_settings


@pytest.fixture
def api_settings() -> ApiSettings:
    return load_api_settings({"SNOWFLAKE_NODE_ID": "1", **os.environ})
