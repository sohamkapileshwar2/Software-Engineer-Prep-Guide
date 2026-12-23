class BookingError(Exception):
    pass


class SeatUnavailable(BookingError):
    pass


class HoldExpired(BookingError):
    pass


class InvalidStateTransition(BookingError):
    pass


class PaymentFailed(BookingError):
    pass

# Bad input (unknown show/seat/booking, empty or duplicate seats, show already started) raises ValueError.
