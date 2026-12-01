from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Url:
    short_code: str
    external_id: int
    created_by: int
    created_at: datetime  # Timezone aware, in UTC.
    long_url: str
