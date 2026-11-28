from dataclasses import dataclass

from app.domain.entity import Entity


@dataclass(frozen=True, kw_only=True)
class Note(Entity):
    customer_id: str
    author_id: int
    note: str
    version: int = 1
    idempotency_key: str | None = None
