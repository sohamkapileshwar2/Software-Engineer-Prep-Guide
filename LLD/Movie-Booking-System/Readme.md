# Movie Ticket Booking System (LLD)

In-memory, thread-safe low level design of a BookMyShow-style booking flow: browse shows, hold seats,
pay, confirm, cancel, with seat holds that expire. Python 3, standard library only.

Run the tests (they are all in `main.py`, inside `if __name__ == "__main__":`):

```bash
python3 main.py
```

---

## 1. Problem and scope

**Functional requirements**

1. A theatre has screens; a screen has a fixed seat layout with seat types (BASIC / STANDARD / PREMIUM).
2. A show is one movie on one screen at one time, with a price per seat type.
3. A user lists shows, sees which seats are free, picks one or more seats.
4. Picked seats are **held** for a limited time while the user pays.
5. Payment succeeds -> booking is **confirmed**. Payment fails or hold times out -> seats are freed.
6. A user can cancel; a confirmed cancellation is refunded.

**The one thing the interviewer cares about:** two users must never end up with the same seat, even when
they click at the same instant, and money must never be taken for a seat that is not ours.

**Deliberately out of scope** (say these out loud in the interview, do not build them): city/catalog search,
show-scheduling and screen-overlap checks, separate payment / seat-lock / notification services (observer),
dynamic pricing, max seats per booking, per-user hold limits, cancellation cut-off window, persistence and
repositories, distributed locking.

---

## 2. How to approach it in an interview

1. **Clarify** (2 min): hold duration? multi-seat booking? cancellation / refund? single machine or distributed?
2. **Find the contended resource.** It is the *seat for a specific show*, not the seat in the screen.
   That gives the key modelling split:
   - `Seat` = physical seat, belongs to a `Screen`, immutable, shared by every show.
   - `ShowSeat` = that seat's **state for one show** (AVAILABLE / HELD / BOOKED), price, owner. This is what we lock.
3. **Decide the lifecycle.** Seat: `AVAILABLE -> HELD -> BOOKED`. Booking: `PENDING -> CONFIRMED / CANCELLED / EXPIRED`.
4. **Pick the lock granularity** and justify it (section 6).
5. **Walk the flow** hold -> pay -> confirm, and ask "what if it fails / expires / races here?" at each step (section 7, 8).
6. **Mention what you left out** and how production would differ (section 11).

---

## 3. Entities and class diagram

```
Theatre 1 ──* Screen 1 ──* Seat (immutable)
                  │
                  │ (screen layout copied into per-show inventory)
Movie 1 ──* Show *── 1 Screen
              │ 1
              │
              * ShowSeat (status, price, booking_id, held_until)   <- the thing we lock

User 1 ──* Booking *── 1 Show
              │  seat_ids (list of ShowSeat ids), total_amount, expires_at, status
              │  payment_strategy (kept for refund)
              ▼
        PaymentStrategy  <|── UPIPayment, CardPayment        (Strategy pattern)

BookingService  ── facade / orchestrator: create / confirm / cancel / expire
```

| File | Class | Responsibility |
|---|---|---|
| `movie.py`, `user.py`, `seat.py` | `Movie`, `User`, `Seat`, `SeatType` | Immutable value objects (`@dataclass(frozen=True)`). |
| `theatre.py`, `screen.py` | `Theatre`, `Screen` | Holds screens / the seat layout. |
| `show_seat.py` | `ShowSeat`, `ShowSeatStatus` | Per-show seat state. Plain data + tiny `hold/confirm/release`. **Not thread-safe by itself**; only `Show` touches it, under its lock. |
| `show.py` | `Show` | Owns seat inventory **and the lock**. Atomic `hold_seats / confirm_seats / release_seats`. |
| `booking.py` | `Booking`, `BookingStatus` | Booking data, state machine, per-booking lock. |
| `payment_strategy.py` | `PaymentStrategy`, `UPIPayment`, `CardPayment` | Strategy pattern. Simulated gateways with `succeed` / `delay` knobs for tests. |
| `booking_service.py` | `BookingService` | Orchestrates the flow, validation, payment, compensation, expiry job. |
| `exceptions.py` | `SeatUnavailable`, `HoldExpired`, `InvalidStateTransition`, `PaymentFailed` | Domain errors. Bad input raises `ValueError`. |

Design choices worth stating:

- **Show builds its own inventory** from `screen.seats` + `pricing_map` (a `Dict[SeatType, Decimal]`), so
  pricing per seat type per show needs no extra class.
- **Callers pass ids, not objects.** `create_booking(user, show_id, seat_ids)`; the service resolves seats
  server side, so a caller cannot sneak in a `ShowSeat` from another show.
- **Money is `Decimal`**, never `float`.
- **Price is snapshotted** into `Booking.total_amount` at hold time, so a later price change cannot alter an
  in-flight booking.
- **`BookingService` is not a singleton.** Global state is hard to test and the classic `__new__` singleton is
  racy. Create one and inject it.

---

## 4. Seat model

```python
class ShowSeatStatus(Enum):
    AVAILABLE = "AVAILABLE"
    HELD = "HELD"
    BOOKED = "BOOKED"

class ShowSeat:
    def __init__(self, seat, price):
        self.id = seat.id
        self.price = price
        self.status = ShowSeatStatus.AVAILABLE
        self.booking_id = None      # WHO owns the hold / booking
        self.held_until = None

    def is_available(self, now):
        # Lazy expiry: an expired hold counts as available, no background job needed for correctness.
        return self.status == ShowSeatStatus.AVAILABLE or (
            self.status == ShowSeatStatus.HELD and self.held_until <= now)
```

Two ideas carry most of the design:

1. **A hold is owned by a `booking_id`.** Confirm and release only act on seats whose `booking_id` matches.
   Without this, user A's stale booking could confirm or free user B's seat after A's hold expired and B took it.
2. **Expiry is lazy.** `is_available` treats an expired hold as free, so the system is correct even if the
   background job is late or never runs. The job (section 8) only tidies up status.

---

## 5. Core flow

```
create_booking(user, show_id, seat_ids)
   validate ─► show.hold_seats(all-or-nothing, owner = new booking id, expires_at = now + ttl)
            ─► Booking(PENDING, total_amount = Σ seat prices)

confirm_booking(booking_id, payment_strategy)
   [booking.lock]
   already CONFIRMED? ─► return (idempotent, never charge twice)
   not PENDING?       ─► InvalidStateTransition
   hold expired?      ─► release seats, EXPIRED, raise HoldExpired
   payment_strategy.pay(amount)         # OUTSIDE the show lock
       fails ─► release seats now, CANCELLED, raise PaymentFailed
   show.confirm_seats(...)              # HELD -> BOOKED, only if we still own every seat
       lost seats during payment ─► refund, EXPIRED, raise HoldExpired
   CONFIRMED

cancel_booking(booking_id)
   [booking.lock]
   CANCELLED? ─► return (idempotent)
   CONFIRMED? ─► refund
   release seats, CANCELLED            # EXPIRED -> CANCELLED is illegal, raises
```

The central snippet, atomic multi-seat hold on `Show`:

```python
def hold_seats(self, seat_ids, booking_id, now, held_until):
    """All-or-nothing: either every seat is held for booking_id or none is."""
    with self._lock:
        seats = self._resolve(seat_ids)                       # ValueError if unknown seat
        unavailable = [s.id for s in seats if not s.is_available(now)]
        if unavailable:
            raise SeatUnavailable(f"Seats not available: {unavailable}")
        for s in seats:
            s.hold(booking_id, held_until)
        return seats
```

**Check everything first, then mutate everything**, all inside one lock. That gives atomicity: a request for
`[A3, A2]` where `A2` is taken leaves `A3` untouched.

`confirm_seats` follows the same shape (validate all, then mutate all) and checks
`status == HELD and booking_id == mine`. `release_seats` only frees seats the booking still owns.

---

## 6. Locking and concurrency

| Lock | Where | Protects | Why this granularity |
|---|---|---|---|
| `Show._lock` | one per show | seat inventory of that show | multi-seat hold = check-all-then-mutate-all must be atomic. Different shows never contend. |
| `Booking.lock` (`RLock`) | one per booking | confirm / cancel / expire on that booking | stops "confirm and cancel at the same time", and double-charging on repeated confirm. |

**Deadlock freedom.** Only one lock is ever taken inside `Show`, and the lock order is always
`booking.lock -> show._lock`. `Show` never takes a booking lock, so no cycle is possible. This is why two
users requesting `[A1, A2]` and `[A2, A1]` cannot deadlock (test 5).

**Why not a lock per seat?** Higher throughput on a very hot show, but you must acquire locks in sorted
seat-id order to avoid deadlock, and it is more code. A per-show lock is the standard LLD answer; mention
per-seat locks as the scale-up option.

**Payment is deliberately outside the show lock.** A slow gateway must not block every other user on the show.
The price is that the hold can expire while paying, which section 7 handles.

**Production / multi-machine.** An in-process lock only protects one process. Real systems use DB row locks
(`SELECT ... FOR UPDATE`) or Redis `SET key NX EX ttl` per `(show_id, seat_id)`, with a unique
`(show_id, seat_id)` constraint on confirmed bookings as the last line of defence. Optimistic locking
(a `version` column and compare-and-set) is the alternative; it is cheaper when contention is low.

---

## 7. Edge cases and how each is handled

| Case | Behaviour |
|---|---|
| Two users, same seat, same instant | exactly one wins, the rest get `SeatUnavailable` (test 5: 20 threads). |
| Partially overlapping seat sets | all-or-nothing; free seats in a failed request are not held (test 4). |
| Empty / duplicate / unknown seat, unknown show or booking | `ValueError`, no hold leaks (test 2). |
| Show already started | `ValueError` on `create_booking` (test 3). |
| Hold expires, another user takes the seat | old booking's `confirm` raises `HoldExpired`; it cannot touch the new owner's seat (test 6). |
| Payment declined | seats freed **immediately** (not at TTL), booking `CANCELLED`, `PaymentFailed` (test 7). |
| Confirm called repeatedly / concurrently | charged once (test 8). |
| Cancel twice | idempotent. Confirm after cancel -> `InvalidStateTransition` (test 9). |
| Cancel a confirmed booking | refund + seats freed (test 9). |
| Hold expires **during** payment and seat is re-held by someone else | refund (compensation), booking `EXPIRED`, `HoldExpired`, new owner unaffected (test 10). |
| Hold expires during payment but nobody took the seat | confirm still succeeds ("grace"): the seat is still ours, so we honour the payment. |
| Confirm and cancel race | per-booking lock serialises; end state is consistent, never "charged without refund" (test 11). |

---

## 8. Hold expiry: lazy + background job

Two layers, on purpose:

1. **Lazy (correctness).** `ShowSeat.is_available` treats an expired hold as free, checked under the show
   lock on every hold and every availability read. Nothing else is needed for correct behaviour.
2. **Background job (tidiness).** Flips stale `PENDING` bookings to `EXPIRED` and resets the seat state, so
   booking status and seat status do not stay stale forever.

```python
def expire_stale_bookings(self) -> int:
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

def start_expiry_job(self, interval_seconds=30):
    self._stop_job.clear()
    self._job = threading.Thread(target=self._run_expiry_job, args=(interval_seconds,), daemon=True)
    self._job.start()

def _run_expiry_job(self, interval_seconds):
    while not self._stop_job.wait(interval_seconds):      # Event.wait doubles as an interruptible sleep
        self.expire_stale_bookings()
```

Why the **non-blocking** lock acquire: a booking in the middle of a slow payment holds its lock. The sweeper
skips it instead of waiting, so one slow gateway cannot stall the whole sweep, and a booking being paid is never
expired out from under it (test 14). It will be picked up on the next sweep if still pending.

In production this thread is replaced by a scheduler, or the Redis key TTL does the work for free.

---

## 9. Payment (Strategy pattern)

```python
class PaymentStrategy(ABC):
    @abstractmethod
    def pay(self, amount: Decimal) -> bool: ...
    @abstractmethod
    def refund(self, amount: Decimal) -> None: ...
```

`UPIPayment` and `CardPayment` are simulated gateways (`succeed=False` forces a decline, `delay=` simulates a
slow gateway). `Booking` keeps the strategy that was used so a later cancel refunds through the same one.

A real gateway also needs an **idempotency key** (retries must not double charge) and a **transaction id**
for refunds. Here the idempotency is provided at the booking level: a `CONFIRMED` booking returns immediately.

The important design point is not the strategy pattern itself but the **compensation**: when money is taken
and the seats are then lost, we refund. Pay-then-confirm is a tiny saga.

---

## 10. State machines

### 10.1 What the code does now: a transition table

```python
_ALLOWED = {
    BookingStatus.PENDING:   {CONFIRMED, CANCELLED, EXPIRED},
    BookingStatus.CONFIRMED: {CANCELLED},
    BookingStatus.CANCELLED: set(),
    BookingStatus.EXPIRED:   set(),
}

def transition(self, new_status):
    if new_status not in _ALLOWED[self.status]:
        raise InvalidStateTransition(f"{self.status.value} -> {new_status.value} not allowed")
    self.status = new_status
```

```
            ┌───────────► CONFIRMED ──cancel(refund)──┐
 PENDING ───┤                                          ▼
            ├── pay fails / cancel ─────────────► CANCELLED
            └── hold lost / timeout ────────────► EXPIRED

 ShowSeat:  AVAILABLE ──hold──► HELD ──confirm──► BOOKED
                ▲                │                  │
                └────release / expiry───────────────┘ (cancel)
```

The table is 10 lines and enough for an interview. The *behaviour* (what confirm / cancel do in each state)
still lives in `BookingService` as `if booking.status == ...` branches.

### 10.2 If you do it with the State pattern

Use this when behaviour differs a lot per state, or when you expect to add states (e.g. `REFUND_PENDING`,
`PAYMENT_IN_PROGRESS`). Each state becomes a class that owns the legal actions and the next state; illegal
actions fall through to a default that raises. The `if/elif` ladder in the service disappears.

```python
class BookingState(ABC):
    # Default: every action is illegal. Concrete states override only what they allow.
    def confirm(self, booking, payment_strategy):
        raise InvalidStateTransition(f"cannot confirm a {self.name} booking")
    def cancel(self, booking):
        raise InvalidStateTransition(f"cannot cancel a {self.name} booking")
    def expire(self, booking):
        raise InvalidStateTransition(f"cannot expire a {self.name} booking")

class PendingState(BookingState):
    name = "PENDING"

    def confirm(self, booking, payment_strategy):
        if datetime.now() >= booking.expires_at:
            booking.show.release_seats(booking.seat_ids, booking.id)
            booking.state = ExpiredState()
            raise HoldExpired("Hold expired")
        if not payment_strategy.pay(booking.total_amount):
            booking.show.release_seats(booking.seat_ids, booking.id)
            booking.state = CancelledState()
            raise PaymentFailed("Payment declined")
        try:
            booking.show.confirm_seats(booking.seat_ids, booking.id)
        except SeatUnavailable:
            payment_strategy.refund(booking.total_amount)
            booking.state = ExpiredState()
            raise HoldExpired("Hold expired during payment; refunded")
        booking.payment_strategy = payment_strategy
        booking.state = ConfirmedState()

    def cancel(self, booking):
        booking.show.release_seats(booking.seat_ids, booking.id)
        booking.state = CancelledState()

    def expire(self, booking):
        booking.show.release_seats(booking.seat_ids, booking.id)
        booking.state = ExpiredState()

class ConfirmedState(BookingState):
    name = "CONFIRMED"
    def confirm(self, booking, payment_strategy):
        pass                                   # idempotent: already confirmed, do nothing
    def cancel(self, booking):
        booking.payment_strategy.refund(booking.total_amount)
        booking.show.release_seats(booking.seat_ids, booking.id)
        booking.state = CancelledState()

class CancelledState(BookingState):
    name = "CANCELLED"
    def cancel(self, booking):
        pass                                   # idempotent

class ExpiredState(BookingState):
    name = "EXPIRED"                           # terminal; everything raises via the defaults

class Booking:
    def __init__(self, ...):
        self.state = PendingState()
        self.lock = threading.RLock()
    def confirm(self, payment_strategy):
        with self.lock:
            self.state.confirm(self, payment_strategy)
    def cancel(self):
        with self.lock:
            self.state.cancel(self)
    def expire(self):
        with self.lock:
            self.state.expire(self)
```

`BookingService.confirm_booking` then shrinks to `self._get_booking(id).confirm(payment_strategy)`, and the
expiry job calls `booking.expire()` only on bookings whose state is `PendingState` and whose hold has lapsed.

The same pattern applies to the seat:

```python
class SeatState(ABC):
    def hold(self, seat, booking_id, held_until):  raise SeatUnavailable(...)
    def confirm(self, seat):                       raise SeatUnavailable(...)
    def release(self, seat):                       pass

class AvailableSeatState(SeatState):
    def hold(self, seat, booking_id, held_until):
        seat.booking_id, seat.held_until, seat.state = booking_id, held_until, HeldSeatState()

class HeldSeatState(SeatState):
    def hold(self, seat, booking_id, held_until):
        if seat.held_until > datetime.now():        # still held by someone: reject
            raise SeatUnavailable(...)
        seat.booking_id, seat.held_until = booking_id, held_until   # expired: take over
    def confirm(self, seat):
        seat.state = BookedSeatState()
    def release(self, seat):
        seat.booking_id = seat.held_until = None; seat.state = AvailableSeatState()
```

**Trade-offs to state in the interview**

| | Transition table (current) | State pattern |
|---|---|---|
| Code size | small | ~4 extra classes per entity |
| Where behaviour lives | service `if` branches | inside each state class |
| Adding a state | edit table + branches | add a class |
| Illegal action | table check | default method raises |
| Best when | few states, simple behaviour | rich per-state behaviour, many states |

Whichever you pick, the **locking does not change**: the per-booking lock wraps the action, the per-show
lock wraps the seat mutation, and payment stays outside the show lock. Also keep the *"validate before
mutating"* rule: in the State version, do the legality check (default method raises) before touching seats.

---

## 11. Production notes (what changes at scale)

- Persistence behind repositories; `Booking` and `ShowSeat` rows in a DB.
- Seat locking in Redis (`SET NX EX`) or `SELECT ... FOR UPDATE`; unique `(show_id, seat_id)` constraint on
  confirmed bookings; idempotency keys on payment calls.
- Expiry from key TTL or a scheduler instead of an in-process thread.
- Separate `PaymentService`, `NotificationService` (observer), catalog / search service, show-scheduling
  with overlap checks, `SeatLockManager`.
- Pricing strategy (weekend / premium / discount), per-user hold limits, max seats per booking,
  cancellation cut-off window, time zones, an injectable clock for deterministic tests.

---

## 12. Test map (`main.py`)

All tests run linearly under `if __name__ == "__main__":` (no helper functions).
Each block builds a fresh service and show.

| # | What it proves |
|---|---|
| 1 | Happy path: create -> pay -> confirm, price total, seats BOOKED |
| 2 | Unknown booking / show / seat, empty and duplicate seats rejected, no leaked holds |
| 3 | Started show not bookable |
| 4 | Multi-seat hold is all-or-nothing |
| 5 | 20 threads race for overlapping seat sets (opposite order): exactly one winner, no deadlock |
| 6 | Expired hold is re-bookable; stale confirm cannot steal the new owner's seat |
| 7 | Payment failure frees seats immediately and cancels |
| 8 | Repeated / concurrent confirm charges once |
| 9 | Cancel pending and confirmed (refund), idempotent cancel, confirm after cancel rejected |
| 10 | Hold lost during payment: refund, booking EXPIRED, new owner unaffected |
| 11 | Confirm vs cancel race ends consistent: no leaked seat, no unrefunded charge |
| 12 | One expiry sweep touches only stale PENDING bookings |
| 13 | Background job expires holds by itself and stops cleanly |
| 14 | Background job skips a booking that is mid-payment |

Timing-based tests use short TTLs (0.2s) and real `sleep`s, so the run takes a couple of seconds.

---

## 13. Interview talking points (cheat sheet)

1. Contended resource = `ShowSeat`, not `Seat`. Lock it per show.
2. Hold -> pay -> confirm; hold has an **owner** (`booking_id`) and a **TTL**.
3. Multi-seat = validate all, then mutate all, under one lock: atomic and deadlock free.
4. Payment is outside the lock; handle "hold lost while paying" with a **refund**.
5. Expiry is **lazy** for correctness, **background job** for tidiness.
6. State machine for `Booking` (table or State pattern) so illegal moves raise.
7. Idempotent confirm / cancel; price snapshot; `Decimal` for money.
8. Name what you skipped and how production differs (Redis / DB locks, scheduler, services).
