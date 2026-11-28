from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, kw_only=True)
class Entity:
    external_id: str
    created_at: datetime
    last_modified_at: datetime
