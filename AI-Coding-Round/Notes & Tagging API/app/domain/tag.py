from dataclasses import dataclass

from app.domain.entity import Entity


@dataclass(frozen=True, kw_only=True)
class Tag(Entity):
    value: str
