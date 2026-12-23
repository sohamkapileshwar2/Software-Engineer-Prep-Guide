import threading
import time
import traceback

from service.splitwise_service import SplitwiseService
from core.split_strategy import EqualSplit, ExactSplit, PercentageSplit

PASS, FAIL = 0, 0
_expense_id = 0


def next_expense_id():
    global _expense_id
    _expense_id += 1
    return _expense_id


def section(title):
    print(f"\n===== {title} =====")


def check(label, actual, expected):
    global PASS, FAIL
    if actual == expected:
        PASS += 1
        print(f"  [PASS] {label} -> {actual}")
    else:
        FAIL += 1
        print(f"  [FAIL] {label}: expected {expected}, got {actual}")


def balances(svc, user_id, group_id):
    """Non-zero balances of user. +ve => other owes user, -ve => user owes other."""
    b = svc.get_balances(user_id, group_id) or {}
    return {k: round(v, 2) for k, v in b.items() if round(v, 2) != 0}


def show(svc, group_id, user_ids, title="Balances now"):
    """Print who owes whom, once per pair."""
    print(f"  {title}:")
    seen, lines = set(), []
    for u in user_ids:
        for other, amt in balances(svc, u, group_id).items():
            if (other, u) in seen:
                continue
            seen.add((u, other))
            debtor, creditor = (other, u) if amt > 0 else (u, other)
            lines.append(f"    user {debtor} owes user {creditor}: {abs(amt)}")
    print("\n".join(lines) if lines else "    (everyone settled)")


def expense(svc, desc, strategy, group_id, payer_id):
    """add_expense wrapper that prints and reports failure."""
    eid = next_expense_id()
    e = svc.add_expense(eid, desc, strategy, group_id, payer_id)
    kind = type(strategy).__name__
    print(f"  + Expense #{eid} '{desc}': user {payer_id} paid {strategy.getAmount()} [{kind}]")
    print(f"      split (who owes payer): {strategy.getSplit()}  -> {'ok' if e else 'REJECTED'}")
    return e


def setup(svc, group_id, user_ids):
    svc.create_group(group_id, f"group-{group_id}")
    for u in user_ids:
        svc.create_user(u, f"user{u}", f"user{u}@mail.com")
        svc.add_user_to_group(u, group_id)
    print(f"  Group {group_id} created with users {user_ids}")


def settle(svc, sid, amount, payer, receiver, group_id):
    s = svc.add_settlement(sid, amount, f"{payer} pays {receiver}", payer, receiver, group_id)
    print(f"  + Settlement #{sid}: user {payer} pays user {receiver} {amount} -> {'ok' if s else 'REJECTED'}")


def undo_settle(svc, sid, group_id):
    ok = svc.remove_settlement(sid, group_id)
    print(f"  - Settlement #{sid} reverted -> {'ok' if ok else 'REJECTED'}")


def add_user(svc, user_id, group_id):
    svc.create_user(user_id, f"user{user_id}", f"user{user_id}@mail.com")
    ok = svc.add_user_to_group(user_id, group_id)
    print(f"  + Add user {user_id} to group {group_id} -> {'ok' if ok else 'REJECTED'}")
    return ok


def remove_user(svc, user_id, group_id):
    ok = svc.remove_user_from_group(user_id, group_id)
    print(f"  - Remove user {user_id} from group {group_id} -> {'ok' if ok else 'REJECTED'}")
    return ok


# ---------------------------------------------------------------- 1
def test_two_users_default_group():
    section("1. Two users, default group")
    svc = SplitwiseService()
    setup(svc, 1, [1, 2])

    # user1 pays 100, split equally => user2 owes user1 50
    expense(svc, "dinner", EqualSplit(100, [1, 2], 1), 1, 1)
    show(svc, 1, [1, 2])
    check("user1 balances (+ve = owed to user1)", balances(svc, 1, 1), {2: 50})
    check("user2 balances (-ve = user2 owes)", balances(svc, 2, 1), {1: -50})

    # user2 pays 60, split equally => user1 owes user2 30, net user2 owes user1 20
    expense(svc, "cab", EqualSplit(60, [1, 2], 2), 1, 2)
    show(svc, 1, [1, 2])
    check("user1 balances", balances(svc, 1, 1), {2: 20})
    check("user2 balances", balances(svc, 2, 1), {1: -20})


# ---------------------------------------------------------------- 2
def test_multi_user_group():
    section("2. Multi user group")
    svc = SplitwiseService()
    setup(svc, 1, [1, 2, 3, 4])
    users = [1, 2, 3, 4]

    expense(svc, "trip", EqualSplit(400, users, 1), 1, 1)
    show(svc, 1, users)
    expense(svc, "snacks", ExactSplit(90, {1: 10, 2: 30, 3: 50}), 1, 2)
    show(svc, 1, users)
    expense(svc, "movie", PercentageSplit(200, {1: 50, 2: 30, 3: 20}, 3), 1, 3)
    show(svc, 1, users)

    # Manual math (pair net, +ve = second owes first):
    #  1-2: +100 (trip) -10 (snacks, 1 owes 2) = 90 ; movie: 2 owes 3, not 1
    #  1-3: +100 (trip) -100 (movie, 1 owes 3 50% of 200) = 0
    #  1-4: +100 (trip)
    #  2-3: +50 (snacks, 3 owes 2) -60 (movie, 2 owes 3 30%) = -10
    print("  Expected: 2 owes 1 90, 4 owes 1 100, 2 owes 3 10")
    check("user1 balances", balances(svc, 1, 1), {2: 90, 4: 100})
    check("user2 balances", balances(svc, 2, 1), {1: -90, 3: -10})
    check("user3 balances", balances(svc, 3, 1), {2: 10})
    check("user4 balances", balances(svc, 4, 1), {1: -100})


# ---------------------------------------------------------------- 3
def test_add_remove_users():
    section("3. Add / remove users in between")
    svc = SplitwiseService()
    setup(svc, 1, [1, 2, 3])

    expense(svc, "lunch", EqualSplit(300, [1, 2, 3], 1), 1, 1)
    show(svc, 1, [1, 2, 3])

    print("  -- try removing user 2 who still owes 100")
    check("remove user2 (unsettled) rejected", remove_user(svc, 2, 1), False)
    show(svc, 1, [1, 2, 3], "Balances unchanged")

    print("  -- add new user 4 mid-way")
    check("add user4", add_user(svc, 4, 1), True)
    check("user4 starts with no balances", balances(svc, 4, 1), {})

    expense(svc, "dinner", EqualSplit(400, [1, 2, 3, 4], 4), 1, 4)
    show(svc, 1, [1, 2, 3, 4])
    check("user4 balances (all owe user4 100)", balances(svc, 4, 1), {1: 100, 2: 100, 3: 100})
    check("user1 balances (owed 100 by 2,3; owes 4 100)", balances(svc, 1, 1), {2: 100, 3: 100, 4: -100})

    print("  -- user 5 joins then leaves with zero balance")
    add_user(svc, 5, 1)
    check("remove user5 (no balance) allowed", remove_user(svc, 5, 1), True)

    print("  -- unknown user")
    check("remove unknown user99 rejected", remove_user(svc, 99, 1), False)


# ---------------------------------------------------------------- 4
def test_settlements():
    section("4. Settlements")
    svc = SplitwiseService()
    setup(svc, 1, [1, 2, 3])

    expense(svc, "rent", EqualSplit(300, [1, 2, 3], 1), 1, 1)
    show(svc, 1, [1, 2, 3])
    check("before settle user1", balances(svc, 1, 1), {2: 100, 3: 100})

    settle(svc, 1, 100, 2, 1, 1)
    show(svc, 1, [1, 2, 3])
    check("user1 after user2 settles", balances(svc, 1, 1), {3: 100})
    check("user2 fully settled", balances(svc, 2, 1), {})

    check("remove user2 (settled) allowed", remove_user(svc, 2, 1), True)

    settle(svc, 2, 40, 3, 1, 1)
    show(svc, 1, [1, 3])
    check("user1 after user3 partial settle", balances(svc, 1, 1), {3: 60})
    check("remove user3 (60 pending) rejected", remove_user(svc, 3, 1), False)

    undo_settle(svc, 2, 1)
    show(svc, 1, [1, 3])
    check("user1 after settlement undone", balances(svc, 1, 1), {3: 100})


# ---------------------------------------------------------------- 5
def test_concurrent_expenses():
    section("5. Concurrent expense addition (plain run, no instrumentation)")
    print("  NOTE: can pass by luck - CPython rarely switches threads mid '+='")
    svc = SplitwiseService()
    setup(svc, 1, [1, 2])

    threads_n, per_thread = 20, 50
    errors = []

    def worker(tid):
        try:
            for i in range(per_thread):
                eid = f"t{tid}-{i}"
                svc.add_expense(eid, "c", EqualSplit(100, [1, 2], 1), 1, 1)
        except Exception as e:
            errors.append(repr(e))

    threads = [threading.Thread(target=worker, args=(t,)) for t in range(threads_n)]
    [t.start() for t in threads]
    [t.join() for t in threads]

    total = threads_n * per_thread
    expected = total * 50  # user2 owes user1 50 per expense
    actual = balances(svc, 1, 1).get(2, 0)
    print(f"  {threads_n} threads x {per_thread} expenses, each: user1 pays 100, split [1,2] equally")
    print(f"  expenses attempted: {total}, stored: {len(svc.expenseRepo.expenses)}, thread errors: {len(errors)}")
    print(f"  expected: user2 owes user1 {total} x 50 = {expected}; actual: {actual}")
    check("concurrent balance correct", actual, expected)
    check("expense count", len(svc.expenseRepo.expenses), total)


# ================================================================ float / rounding
def raw_balances(svc, user_id, group_id):
    """Exact (unrounded) non-zero balances, so float drift is visible."""
    b = svc.get_balances(user_id, group_id) or {}
    return {k: v for k, v in b.items() if v != 0}


def show_raw(svc, group_id, user_ids, title="Raw balances"):
    print(f"  {title}:")
    seen, lines = set(), []
    for u in user_ids:
        for other, amt in raw_balances(svc, u, group_id).items():
            if (other, u) in seen:
                continue
            seen.add((u, other))
            debtor, creditor = (other, u) if amt > 0 else (u, other)
            lines.append(f"    user {debtor} owes user {creditor}: {abs(amt)!r}")
    print("\n".join(lines) if lines else "    (everyone settled)")


def edge_expense(svc, desc, strategy, group_id, payer_id):
    """add_expense that also prints split + sum, for rounding checks. Returns expense or None."""
    eid = next_expense_id()
    split = strategy.getSplit()
    print(f"  + Expense #{eid} '{desc}': user {payer_id} paid {strategy.getAmount()!r} [{type(strategy).__name__}]")
    print(f"      split: {split}  sum={sum(split.values())!r}")
    e = svc.add_expense(eid, desc, strategy, group_id, payer_id)
    print(f"      -> {'ok' if e else 'REJECTED'}")
    return e


# ---------------------------------------------------------------- 6
def test_rounding():
    section("6. Rounding (exact comparison, raw values shown)")

    print("\n  -- 100 / 3, extra 0.01 goes to user 2")
    svc = SplitwiseService(); setup(svc, 1, [1, 2, 3])
    edge_expense(svc, "split100", EqualSplit(100, [1, 2, 3], 2), 1, 1)
    show_raw(svc, 1, [1, 2, 3])
    print("  Expected: user 2 owes 33.34, user 3 owes 33.33")
    check("user1 balances", raw_balances(svc, 1, 1), {2: 33.34, 3: 33.33})
    owed = sum(raw_balances(svc, 1, 1).values())
    check("total owed to user1 == 66.67 (100 - user1's own 33.33)", owed, 66.67)

    print("\n  -- 10 / 3, extra 0.01 goes to user 2")
    svc = SplitwiseService(); setup(svc, 1, [1, 2, 3])
    edge_expense(svc, "split10", EqualSplit(10, [1, 2, 3], 2), 1, 1)
    show_raw(svc, 1, [1, 2, 3])
    print("  Expected: user 2 owes 3.34, user 3 owes 3.33")
    check("user1 balances", raw_balances(svc, 1, 1), {2: 3.34, 3: 3.33})

    print("\n  -- 100.01 with 33/33/34 percent, extra goes to user 3")
    svc = SplitwiseService(); setup(svc, 1, [1, 2, 3])
    edge_expense(svc, "pct", PercentageSplit(100.01, {1: 33, 2: 33, 3: 34}, 3), 1, 1)
    show_raw(svc, 1, [1, 2, 3])
    print("  Expected: user 2 owes 33.0, user 3 owes 34.01")
    check("user1 balances", raw_balances(svc, 1, 1), {2: 33.0, 3: 34.01})

    print("\n  -- 10 expenses of 0.10 split equally (float accumulation)")
    svc = SplitwiseService(); setup(svc, 1, [1, 2])
    for _ in range(10):
        svc.add_expense(next_expense_id(), "tiny", EqualSplit(0.10, [1, 2], 1), 1, 1)
    show_raw(svc, 1, [1, 2])
    print("  Expected: user 2 owes 0.5 (10 x 0.05)")
    check("user1 balances", raw_balances(svc, 1, 1), {2: 0.5})

    print("\n  -- equal split of 100 among 7 users, payer 1, extra goes to user 7")
    svc = SplitwiseService(); setup(svc, 1, list(range(1, 8)))
    s = EqualSplit(100, list(range(1, 8)), 7)
    e = edge_expense(svc, "split7", s, 1, 1)
    show_raw(svc, 1, list(range(1, 8)))
    check("expense accepted", e is not None, True)
    check("shares sum to exactly 100", sum(s.getSplit().values()), 100)


# ================================================================ forced concurrency
# The service has no locks. A plain threaded run rarely fails because CPython only
# switches threads at certain points. These tests widen the race window with a small
# sleep (instrumentation only, service code is untouched) so the races show up reliably.

class SlowDict(dict):
    """dict whose reads yield the GIL, so `d[k] += x` (read, add, write) can interleave."""

    def __getitem__(self, key):
        val = super().__getitem__(key)
        time.sleep(0.0005)
        return val


def run_threads(fns):
    errors = []

    def wrap(fn):
        def inner():
            try:
                fn()
            except Exception as e:
                errors.append(f"{type(e).__name__}: {e}")
        return inner

    threads = [threading.Thread(target=wrap(f)) for f in fns]
    [t.start() for t in threads]
    [t.join() for t in threads]
    return errors


# ---------------------------------------------------------------- 7a
def test_race_lost_update():
    section("7. Forced race: two different expenses added concurrently")
    svc = SplitwiseService()
    setup(svc, 1, [1, 2])
    sheet = svc.groupRepo.getGroupById(1).balance_sheet
    for u in list(sheet.netBalance):
        sheet.netBalance[u] = SlowDict(sheet.netBalance[u])

    n_threads, per_thread = 10, 5
    total = n_threads * per_thread
    print(f"  {n_threads} threads x {per_thread} expenses: user1 pays 100, split [1,2] equally")

    def worker(tid):
        for i in range(per_thread):
            svc.add_expense(f"r{tid}-{i}", "c", EqualSplit(100, [1, 2], 1), 1, 1)

    errors = run_threads([lambda t=t: worker(t) for t in range(n_threads)])
    expected = total * 50
    actual = raw_balances(svc, 1, 1).get(2, 0)
    print(f"  expenses stored: {len(svc.expenseRepo.expenses)}, thread errors: {len(errors)}")
    print(f"  expected: user2 owes user1 {total} x 50 = {expected}; actual: {actual}")
    check("no lost updates", actual, expected)
    u1, u2 = raw_balances(svc, 1, 1).get(2, 0), raw_balances(svc, 2, 1).get(1, 0)
    check("user1 and user2 views are mirror images", u1, -u2)


def run(test):
    try:
        test()
    except Exception:
        global FAIL
        FAIL += 1
        print("  [ERROR] test crashed:")
        print("   ", traceback.format_exc().strip().splitlines()[-1])
        print("    at", traceback.format_exc().strip().splitlines()[-3].strip())


if __name__ == "__main__":
    for t in [test_two_users_default_group, test_multi_user_group, test_add_remove_users,
              test_settlements, test_concurrent_expenses, test_rounding,
              test_race_lost_update]:
        run(t)
    print(f"\nSUMMARY: {PASS} passed, {FAIL} failed")
