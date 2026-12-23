import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from decimal import Decimal

from booking import BookingStatus
from booking_service import BookingService
from exceptions import HoldExpired, InvalidStateTransition, PaymentFailed, SeatUnavailable
from movie import Movie
from payment_strategy import CardPayment, UPIPayment
from screen import Screen
from seat import Seat, SeatType
from show import Show
from show_seat import ShowSeatStatus
from theatre import Theatre
from user import User

if __name__ == "__main__":
    # ------------------------------------------------------------------ shared setup
    now = datetime.now()
    tomorrow = now + timedelta(days=1)
    movie = Movie("M1", "Inception", 148)
    pricing = {SeatType.BASIC: Decimal("100"), SeatType.STANDARD: Decimal("200"), SeatType.PREMIUM: Decimal("300")}
    u1 = User("U1", "Asha", "asha@x.com")
    u2 = User("U2", "Ben", "ben@x.com")
    pool = ThreadPoolExecutor(max_workers=25)

    theatre = Theatre("T1", "PVR", "Mumbai")
    screen = Screen("SC1", "Screen 1")
    for row, seat_type, count in [("A", SeatType.BASIC, 5), ("B", SeatType.STANDARD, 3), ("C", SeatType.PREMIUM, 2)]:
        for n in range(1, count + 1):
            screen.add_seat(Seat(f"{row}{n}", row, n, seat_type))      # A1-A5, B1-B3, C1-C2 = 10 seats
    theatre.add_screen(screen)
    # each test below builds a fresh service + show so tests stay independent

    # ------------------------------------------------------------------ 1. happy path
    service = BookingService()
    service.add_theatre(theatre)
    show = Show("S1", movie, screen, tomorrow, tomorrow + timedelta(hours=3), pricing)
    service.add_show(show)
    assert service.get_shows() == [show] and service.get_shows(movie_id="M2") == []
    assert len(service.get_available_seats("S1")) == 10
    booking = service.create_booking(u1, "S1", ["A1", "B1"])
    assert booking.status == BookingStatus.PENDING and booking.total_amount == Decimal("300")
    assert len(service.get_available_seats("S1")) == 8
    pay = UPIPayment()
    service.confirm_booking(booking.id, pay)
    assert booking.status == BookingStatus.CONFIRMED and len(pay.charges) == 1
    assert show._show_seats["A1"].status == ShowSeatStatus.BOOKED
    print("PASS 1: happy path (create -> pay -> confirm, price, seats booked)")

    # ------------------------------------------------------------------ 2. unknown ids / bad input
    for method, args in [(service.confirm_booking, ("nope", UPIPayment())),
                         (service.cancel_booking, ("nope",)),
                         (service.create_booking, (u1, "NOPE", ["A1"])),
                         (service.create_booking, (u1, "S1", [])),
                         (service.create_booking, (u1, "S1", ["A2", "A2"])),
                         (service.create_booking, (u1, "S1", ["Z9"]))]:
        try:
            method(*args)
            raise AssertionError("expected ValueError")
        except ValueError:
            pass
    assert len(service.get_available_seats("S1")) == 8        # failed requests leaked no holds
    print("PASS 2: unknown booking/show/seat, empty and duplicate seats rejected")

    # ------------------------------------------------------------------ 3. started show
    service = BookingService()
    service.add_show(Show("S3", movie, screen, now - timedelta(hours=1), now + timedelta(hours=2), pricing))
    try:
        service.create_booking(u1, "S3", ["A1"])
        raise AssertionError("expected ValueError")
    except ValueError:
        pass
    print("PASS 3: cannot book a show that already started")

    # ------------------------------------------------------------------ 4. double booking is all-or-nothing
    service = BookingService()
    show = Show("S4", movie, screen, tomorrow, tomorrow + timedelta(hours=3), pricing)
    service.add_show(show)
    service.create_booking(u1, "S4", ["A1", "A2"])
    try:
        service.create_booking(u2, "S4", ["A3", "A2"])        # A3 free, A2 taken
        raise AssertionError("expected SeatUnavailable")
    except SeatUnavailable:
        pass
    assert show._show_seats["A3"].status == ShowSeatStatus.AVAILABLE
    print("PASS 4: held seat rejected; free seats in the same request left untouched")

    # ------------------------------------------------------------------ 5. concurrent same seat
    service = BookingService()
    show = Show("S5", movie, screen, tomorrow, tomorrow + timedelta(hours=3), pricing)
    service.add_show(show)
    racers = [User(f"R{i}", f"r{i}", f"r{i}@x.com") for i in range(20)]
    futures = [pool.submit(service.create_booking, racers[i], "S5", [["A1", "A2"], ["A2", "A1"]][i % 2]) for i in range(20)]
    winners = [f for f in futures if f.exception(timeout=10) is None]
    assert len(winners) == 1                                  # overlapping sets, opposite order, no deadlock
    assert all(isinstance(f.exception(), SeatUnavailable) for f in futures if f not in winners)
    print("PASS 5: 20 threads race for overlapping seats -> exactly 1 winner, no deadlock")

    # ------------------------------------------------------------------ 6. hold expiry
    service = BookingService(hold_ttl=timedelta(seconds=0.2))
    show = Show("S6", movie, screen, tomorrow, tomorrow + timedelta(hours=3), pricing)
    service.add_show(show)
    b1 = service.create_booking(u1, "S6", ["A1"])
    time.sleep(0.3)
    assert len(service.get_available_seats("S6")) == 10       # expired hold is available again
    b2 = service.create_booking(u2, "S6", ["A1"])             # another user takes it
    try:
        service.confirm_booking(b1.id, UPIPayment())
        raise AssertionError("expected HoldExpired")
    except HoldExpired:
        pass
    seat = show._show_seats["A1"]
    assert b1.status == BookingStatus.EXPIRED
    assert seat.status == ShowSeatStatus.HELD and seat.booking_id == b2.id    # stale booking can't touch it
    print("PASS 6: expired hold re-bookable; stale confirm fails without stealing the new owner's seat")

    # ------------------------------------------------------------------ 7. payment failure
    service = BookingService()
    show = Show("S7", movie, screen, tomorrow, tomorrow + timedelta(hours=3), pricing)
    service.add_show(show)
    b = service.create_booking(u1, "S7", ["A1", "A2"])
    try:
        service.confirm_booking(b.id, CardPayment(succeed=False))
        raise AssertionError("expected PaymentFailed")
    except PaymentFailed:
        pass
    assert b.status == BookingStatus.CANCELLED and len(service.get_available_seats("S7")) == 10
    print("PASS 7: payment failure frees seats immediately and cancels the booking")

    # ------------------------------------------------------------------ 8. idempotent confirm
    service = BookingService()
    show = Show("S8", movie, screen, tomorrow, tomorrow + timedelta(hours=3), pricing)
    service.add_show(show)
    b = service.create_booking(u1, "S8", ["C1"])
    pay = CardPayment()
    futures = [pool.submit(service.confirm_booking, b.id, pay) for _ in range(5)]
    assert all(f.exception(timeout=10) is None for f in futures)
    assert b.status == BookingStatus.CONFIRMED and len(pay.charges) == 1
    print("PASS 8: repeated / concurrent confirm charges only once")

    # ------------------------------------------------------------------ 9. cancel
    service = BookingService()
    show = Show("S9", movie, screen, tomorrow, tomorrow + timedelta(hours=3), pricing)
    service.add_show(show)
    b = service.create_booking(u1, "S9", ["A1"])
    service.cancel_booking(b.id)
    service.cancel_booking(b.id)                              # idempotent
    assert b.status == BookingStatus.CANCELLED and len(service.get_available_seats("S9")) == 10
    try:
        service.confirm_booking(b.id, UPIPayment())
        raise AssertionError("expected InvalidStateTransition")
    except InvalidStateTransition:
        pass
    b = service.create_booking(u1, "S9", ["A1", "B1"])
    pay = UPIPayment()
    service.confirm_booking(b.id, pay)
    service.cancel_booking(b.id)                              # CONFIRMED -> refund + free seats
    assert b.status == BookingStatus.CANCELLED and pay.refunds == pay.charges == [Decimal("300")]
    assert len(service.get_available_seats("S9")) == 10
    print("PASS 9: cancel PENDING / CONFIRMED (refund) frees seats; idempotent; confirm after cancel rejected")

    # ------------------------------------------------------------------ 10. hold lost during payment -> refund
    service = BookingService(hold_ttl=timedelta(seconds=0.2))
    show = Show("S10", movie, screen, tomorrow, tomorrow + timedelta(hours=3), pricing)
    service.add_show(show)
    b1 = service.create_booking(u1, "S10", ["A1"])
    slow_pay = UPIPayment(delay=0.6)
    fut = pool.submit(service.confirm_booking, b1.id, slow_pay)
    time.sleep(0.35)                                          # hold expires while gateway is slow
    b2 = service.create_booking(u2, "S10", ["A1"])            # u2 grabs the seat
    assert isinstance(fut.exception(timeout=10), HoldExpired)
    assert b1.status == BookingStatus.EXPIRED and slow_pay.refunds == slow_pay.charges and len(slow_pay.refunds) == 1
    assert show._show_seats["A1"].booking_id == b2.id
    print("PASS 10: hold lost during payment -> refunded, booking EXPIRED, new owner unaffected")

    # ------------------------------------------------------------------ 11. confirm vs cancel race
    service = BookingService()
    show = Show("S11", movie, screen, tomorrow, tomorrow + timedelta(hours=3), pricing)
    service.add_show(show)
    b = service.create_booking(u1, "S11", ["A1"])
    pay = UPIPayment(delay=0.1)
    f_confirm = pool.submit(service.confirm_booking, b.id, pay)
    f_cancel = pool.submit(service.cancel_booking, b.id)
    f_confirm.exception(timeout=10)
    f_cancel.exception(timeout=10)
    assert b.status == BookingStatus.CANCELLED and len(service.get_available_seats("S11")) == 10
    assert len(pay.charges) == len(pay.refunds)               # never charged without refund
    print("PASS 11: concurrent confirm + cancel end consistent (no leaked seat or charge)")

    # ------------------------------------------------------------------ 12. expiry sweep (single pass)
    service = BookingService(hold_ttl=timedelta(seconds=0.2))
    show = Show("S12", movie, screen, tomorrow, tomorrow + timedelta(hours=3), pricing)
    service.add_show(show)
    stale = service.create_booking(u1, "S12", ["A1"])
    paid = service.create_booking(u1, "S12", ["A2"])
    service.confirm_booking(paid.id, UPIPayment())
    time.sleep(0.3)
    fresh = service.create_booking(u2, "S12", ["A3"])
    assert service.expire_stale_bookings() == 1
    assert stale.status == BookingStatus.EXPIRED and show._show_seats["A1"].status == ShowSeatStatus.AVAILABLE
    assert paid.status == BookingStatus.CONFIRMED and show._show_seats["A2"].status == ShowSeatStatus.BOOKED
    assert fresh.status == BookingStatus.PENDING and show._show_seats["A3"].status == ShowSeatStatus.HELD
    assert service.expire_stale_bookings() == 0               # nothing left to expire
    print("PASS 12: sweep expires only stale PENDING bookings, leaves CONFIRMED and fresh holds alone")

    # ------------------------------------------------------------------ 13. background expiry job
    service = BookingService(hold_ttl=timedelta(seconds=0.2))
    show = Show("S13", movie, screen, tomorrow, tomorrow + timedelta(hours=3), pricing)
    service.add_show(show)
    service.start_expiry_job(interval_seconds=0.1)
    b = service.create_booking(u1, "S13", ["A1", "A2"])
    assert b.status == BookingStatus.PENDING
    time.sleep(0.6)                                           # no manual call: job must do it
    assert b.status == BookingStatus.EXPIRED
    assert show._show_seats["A1"].status == ShowSeatStatus.AVAILABLE and show._show_seats["A2"].booking_id is None
    service.stop_expiry_job()
    assert not service._job.is_alive()
    late = service.create_booking(u1, "S13", ["B1"])
    time.sleep(0.4)
    assert late.status == BookingStatus.PENDING               # job stopped -> nothing sweeps any more
    print("PASS 13: background job expires held seats on its own and stops cleanly")

    # ------------------------------------------------------------------ 14. job does not interfere with in-flight payment
    service = BookingService(hold_ttl=timedelta(seconds=0.2))
    show = Show("S14", movie, screen, tomorrow, tomorrow + timedelta(hours=3), pricing)
    service.add_show(show)
    service.start_expiry_job(interval_seconds=0.05)
    b = service.create_booking(u1, "S14", ["A1"])
    slow_pay = UPIPayment(delay=0.5)                          # hold expires mid-payment, job keeps sweeping
    result = pool.submit(service.confirm_booking, b.id, slow_pay).result(timeout=10)
    service.stop_expiry_job()
    assert result.status == BookingStatus.CONFIRMED and len(slow_pay.refunds) == 0
    assert show._show_seats["A1"].status == ShowSeatStatus.BOOKED
    print("PASS 14: job skips a booking that is mid-payment (no refund, no lost seat)")

    pool.shutdown()
    print("\nALL TESTS PASSED")
