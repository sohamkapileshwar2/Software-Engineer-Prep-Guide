import threading
import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Dict, List, Optional

from booking import Booking, BookingStatus
from exceptions import HoldExpired, InvalidStateTransition, PaymentFailed, SeatUnavailable
from payment_strategy import PaymentStrategy
from show import Show
from show_seat import ShowSeat
from theatre import Theatre
from user import User


class BookingService:
    """Facade / orchestrator. Not a singleton (global state, hard to test); create one and inject it.

    Deliberately left out (mention in interview, don't build): catalog search by city, show scheduling /
    overlap checks, separate payment & seat-lock services, notifications (observer), dynamic pricing
    strategy, max seats / per-user hold limits, cancellation cut-off window, repositories / DB,
    distributed locks (prod: Redis key TTL or a scheduler instead of this in-process thread)."""

    def __init__(self, hold_ttl: timedelta = timedelta(minutes=5)) -> None:
        self.hold_ttl = hold_ttl
        self.theatres: List[Theatre] = []
        self.shows: Dict[str, Show] = {}
        self.bookings: Dict[str, Booking] = {}
        self._stop_job = threading.Event()
        self._job: Optional[threading.Thread] = None

    def add_theatre(self, theatre: Theatre) -> None:
        self.theatres.append(theatre)

    def add_show(self, show: Show) -> None:
        self.shows[show.id] = show

    def get_shows(self, movie_id: Optional[str] = None) -> List[Show]:
        return [s for s in self.shows.values() if movie_id is None or s.movie.id == movie_id]

    def get_available_seats(self, show_id: str) -> List[ShowSeat]:
        return self._get_show(show_id).get_available_seats(datetime.now())

    def create_booking(self, user: User, show_id: str, seat_ids: List[str]) -> Booking:
        """Validate -> atomically hold seats (owned by the new booking id) -> PENDING booking."""
        if not seat_ids or len(set(seat_ids)) != len(seat_ids):
            raise ValueError("Select at least one seat, no duplicates")
        show = self._get_show(show_id)      # seats are resolved server-side from ids
        now = datetime.now()
        if now >= show.start_time:
            raise ValueError(f"Show {show_id} has already started")

        booking_id = uuid.uuid4().hex
        expires_at = now + self.hold_ttl
        held = show.hold_seats(seat_ids, booking_id, now, expires_at)
        amount = sum((s.price for s in held), Decimal(0))

        booking = Booking(booking_id, user, show, seat_ids, amount, expires_at)
        self.bookings[booking_id] = booking
        return booking

    def confirm_booking(self, booking_id: str, payment_strategy: PaymentStrategy) -> Booking:
        booking = self._get_booking(booking_id)
        with booking.lock:                  # serialises confirm/cancel on this booking
            if booking.status == BookingStatus.CONFIRMED:
                return booking              # idempotent: never charge twice
            if booking.status != BookingStatus.PENDING:
                raise InvalidStateTransition(f"Booking is {booking.status.value}")
            if datetime.now() >= booking.expires_at:
                self._release(booking, BookingStatus.EXPIRED)
                raise HoldExpired("Hold expired")

            # Payment runs OUTSIDE the show lock: a slow gateway must not block other users.
            if not payment_strategy.pay(booking.total_amount):
                self._release(booking, BookingStatus.CANCELLED)     # free seats now, not at TTL
                raise PaymentFailed("Payment declined")

            # Hold may have expired during payment and the seat been re-held by someone else.
            try:
                booking.show.confirm_seats(booking.seat_ids, booking.id)
            except SeatUnavailable:
                payment_strategy.refund(booking.total_amount)       # compensate
                booking.transition(BookingStatus.EXPIRED)
                raise HoldExpired("Hold expired during payment; refunded")

            booking.payment_strategy = payment_strategy
            booking.transition(BookingStatus.CONFIRMED)
            return booking

    def cancel_booking(self, booking_id: str) -> Booking:
        booking = self._get_booking(booking_id)
        with booking.lock:
            if booking.status == BookingStatus.CANCELLED:
                return booking              # idempotent
            if booking.status == BookingStatus.CONFIRMED:
                booking.payment_strategy.refund(booking.total_amount)
            self._release(booking, BookingStatus.CANCELLED)     # EXPIRED -> CANCELLED raises
            return booking

    def expire_stale_bookings(self) -> int:
        """One sweep: PENDING bookings past their hold become EXPIRED and their seats are freed.
        Seats are already treated as available lazily; this fixes booking status and seat state."""
        count = 0
        for booking in list(self.bookings.values()):
            if not booking.lock.acquire(blocking=False):
                continue                    # being confirmed/cancelled right now (maybe mid-payment): skip
            try:
                if booking.status == BookingStatus.PENDING and datetime.now() >= booking.expires_at:
                    self._release(booking, BookingStatus.EXPIRED)
                    count += 1
            finally:
                booking.lock.release()
        return count

    def start_expiry_job(self, interval_seconds: float = 30) -> None:
        """Background daemon thread running expire_stale_bookings every interval."""
        self._stop_job.clear()
        self._job = threading.Thread(target=self._run_expiry_job, args=(interval_seconds,), daemon=True)
        self._job.start()

    def stop_expiry_job(self) -> None:
        self._stop_job.set()
        if self._job:
            self._job.join()

    def _run_expiry_job(self, interval_seconds: float) -> None:
        while not self._stop_job.wait(interval_seconds):
            self.expire_stale_bookings()

    def _release(self, booking: Booking, new_status: BookingStatus) -> None:
        booking.transition(new_status)      # validate first, then free seats (caller holds booking.lock)
        booking.show.release_seats(booking.seat_ids, booking.id)

    def _get_show(self, show_id: str) -> Show:
        if show_id not in self.shows:
            raise ValueError(f"Show {show_id} not found")
        return self.shows[show_id]

    def _get_booking(self, booking_id: str) -> Booking:
        if booking_id not in self.bookings:
            raise ValueError(f"Booking {booking_id} not found")
        return self.bookings[booking_id]
