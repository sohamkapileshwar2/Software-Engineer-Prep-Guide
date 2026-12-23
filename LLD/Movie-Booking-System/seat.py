from dataclasses import dataclass
from enum import Enum


class SeatType(Enum):
    BASIC = "BASIC"
    STANDARD = "STANDARD"
    PREMIUM = "PREMIUM"


@dataclass(frozen=True)
class Seat:
    """Physical seat in a screen. Immutable, shared by every show on that screen."""
    id: str
    row: str
    number: int
    seat_type: SeatType
