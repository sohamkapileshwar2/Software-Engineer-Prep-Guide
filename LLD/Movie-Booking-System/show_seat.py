from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Optional

from seat import Seat


class ShowSeatStatus(Enum):
    AVAILABLE = "AVAILABLE"
    HELD = "HELD"
    BOOKED = "BOOKED"


class ShowSeat:
    """Seat state for ONE show. Plain data holder: only Show mutates it, under Show._lock.
    A hold/booking is owned by a booking_id so nobody else can confirm or release it."""

    def __init__(self, seat: Seat, price: Decimal) -> None:
        self.id = seat.id
        self.price = price
        self.status = ShowSeatStatus.AVAILABLE
        self.booking_id: Optional[str] = None
        self.held_until: Optional[datetime] = None

    def is_available(self, now: datetime) -> bool:
        # Lazy expiry: an expired hold counts as available, no background job needed.
        return self.status == ShowSeatStatus.AVAILABLE or (
            self.status == ShowSeatStatus.HELD and self.held_until <= now)

    def hold(self, booking_id: str, held_until: datetime) -> None:
        self.status = ShowSeatStatus.HELD
        self.booking_id = booking_id
        self.held_until = held_until

    def confirm(self) -> None:
        self.status = ShowSeatStatus.BOOKED
        self.held_until = None

    def release(self) -> None:
        self.status = ShowSeatStatus.AVAILABLE
        self.booking_id = None
        self.held_until = None
