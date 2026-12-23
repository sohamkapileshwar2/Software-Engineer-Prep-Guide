import threading
from datetime import datetime
from decimal import Decimal
from typing import Dict, List

from exceptions import SeatUnavailable
from movie import Movie
from screen import Screen
from seat import SeatType
from show_seat import ShowSeat, ShowSeatStatus


class Show:
    """One movie on one screen at one time. Owns its seat inventory and the lock guarding it.

    Locking: one lock per show. Multi-seat hold is check-all-then-mutate-all inside it, so it is
    atomic and deadlock-free (only one lock). Different shows never contend. Alternatives: per-seat
    locks taken in sorted order (more throughput), or in production DB row locks / Redis SET NX EX
    with a unique (show_id, seat_id) constraint as the final safety net."""

    def __init__(self, id: str, movie: Movie, screen: Screen, start_time: datetime,
                 end_time: datetime, pricing_map: Dict[SeatType, Decimal]) -> None:
        self.id = id
        self.movie = movie
        self.screen = screen
        self.start_time = start_time
        self.end_time = end_time
        self._lock = threading.Lock()
        self._show_seats: Dict[str, ShowSeat] = {
            seat.id: ShowSeat(seat, pricing_map[seat.seat_type]) for seat in screen.seats
        }

    def _resolve(self, seat_ids: List[str]) -> List[ShowSeat]:
        for sid in seat_ids:
            if sid not in self._show_seats:
                raise ValueError(f"Seat {sid} not in show {self.id}")
        return [self._show_seats[sid] for sid in seat_ids]

    def get_available_seats(self, now: datetime) -> List[ShowSeat]:
        with self._lock:
            return [s for s in self._show_seats.values() if s.is_available(now)]

    def hold_seats(self, seat_ids: List[str], booking_id: str, now: datetime,
                   held_until: datetime) -> List[ShowSeat]:
        """All-or-nothing: either every seat is held for booking_id or none is."""
        with self._lock:
            seats = self._resolve(seat_ids)
            unavailable = [s.id for s in seats if not s.is_available(now)]
            if unavailable:
                raise SeatUnavailable(f"Seats not available: {unavailable}")
            for s in seats:
                s.hold(booking_id, held_until)
            return seats

    def confirm_seats(self, seat_ids: List[str], booking_id: str) -> None:
        """All-or-nothing: validate every seat first, then mutate."""
        with self._lock:
            seats = self._resolve(seat_ids)
            if any(s.status != ShowSeatStatus.HELD or s.booking_id != booking_id for s in seats):
                raise SeatUnavailable(f"Booking {booking_id} no longer holds all its seats")
            for s in seats:
                s.confirm()

    def release_seats(self, seat_ids: List[str], booking_id: str) -> None:
        """Only frees seats this booking still owns; seats re-held by someone else are untouched."""
        with self._lock:
            for s in self._resolve(seat_ids):
                if s.booking_id == booking_id:
                    s.release()
