from dataclasses import dataclass

from app.domain.entity import Entity


@dataclass(frozen=True, kw_only=True)
class Customer(Entity):
    first_name: str
    last_name: str
    email: str
