import os
from collections.abc import Mapping
from dataclasses import dataclass

DEFAULT_POSTGRES_DSN = "postgresql://postgres:postgres@127.0.0.1:5432/key_service"


@dataclass(frozen=True)
class Settings:
    postgres_dsn: str


def load_settings(env: Mapping[str, str] = os.environ) -> Settings:
    return Settings(postgres_dsn=env.get("POSTGRES_DSN", DEFAULT_POSTGRES_DSN))
