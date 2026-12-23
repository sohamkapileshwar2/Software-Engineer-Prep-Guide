import threading
from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import List, Optional

from exceptions import InvalidStateTransition
from payment_strategy import PaymentStrategy
from show import Show
from user import User


class BookingStatus(Enum):
    PENDING = "PENDING"
    CONFIRMED = "CONFIRMED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"


_ALLOWED = {
    BookingStatus.PENDING: {BookingStatus.CONFIRMED, BookingStatus.CANCELLED, BookingStatus.EXPIRED},
    BookingStatus.CONFIRMED: {BookingStatus.CANCELLED},
    BookingStatus.CANCELLED: set(),
    BookingStatus.EXPIRED: set(),
}


class Booking:
    """State + state machine. `lock` serialises confirm/cancel on one booking. Lock order is always
    booking.lock -> show._lock (Show never takes a booking lock), so no deadlock."""

    def __init__(self, id: str, user: User, show: Show, seat_ids: List[str], amount: Decimal,
                 expires_at: datetime) -> None:
        self.id = id
        self.user = user
        self.show = show
        self.seat_ids = seat_ids
        self.total_amount = amount          # price snapshot taken at hold time
        self.expires_at = expires_at
        self.status = BookingStatus.PENDING
        self.payment_strategy: Optional[PaymentStrategy] = None   # kept for refunds
        self.lock = threading.RLock()

    def transition(self, new_status: BookingStatus) -> None:
        if new_status not in _ALLOWED[self.status]:
            raise InvalidStateTransition(f"{self.status.value} -> {new_status.value} not allowed")
        self.status = new_status
