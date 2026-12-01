from dataclasses import dataclass


@dataclass(frozen=True)
class Key:
    unique_key: str
    used: bool = False
