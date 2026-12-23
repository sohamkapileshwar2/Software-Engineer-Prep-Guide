# Splitwise: Low Level Design

An in-memory expense-sharing system. Users create groups, add shared expenses, and the system tracks who owes whom. Users can later settle up.

This document walks from the big picture down to the important code. If you have never designed Splitwise, read it top to bottom.

---

## 1. What problem are we solving?

Friends share costs. One person pays, and the cost is split among several people. We need to:

1. Record **expenses** (who paid, how much, how it is split).
2. Always know **who owes whom, and how much**.
3. Let people **settle** their debts (a payment between two users).
4. Support **groups** (trips, flatmates) and users joining or leaving them.

### Requirements covered

| # | Requirement | Where it lives |
|---|---|---|
| 1 | Create users and groups | `SplitwiseService.create_user / create_group` |
| 2 | Add / remove users in a group (removal blocked if they have unsettled balances) | `add_user_to_group`, `remove_user_from_group` |
| 3 | Add expense with Equal / Exact / Percentage split | `SplitStrategy` classes + `add_expense` |
| 4 | Remove an expense (reverses its effect) | `remove_expense` |
| 5 | Settle between two users (and undo) | `add_settlement`, `remove_settlement` |
| 6 | View a user's balances in a group | `get_balances` |
| 7 | Handle money rounding (2 decimals) | split strategies, `ExpenseFactory`, `BalanceSheet` |
| 8 | Safe under concurrent expense additions | lock inside `BalanceSheet` |

---

## 2. The big idea: everything is a group

From an end user's view, two friends can split a bill without creating any "group". Internally we keep the model simple and uniform: **every expense belongs to a group**. A "default group" for two users is just a group with two participants. So there is only one code path for 1-to-1 and many-to-many expenses.

The second key idea is that **we do not store a list of debts**. We keep a running **balance sheet** per group and update it on every expense or settlement. To know who owes whom, we only read the balance sheet. We never replay history.

---

## 3. Project structure

```
Splitwise/
├── core/                  # domain model and business rules (no storage details)
│   ├── user.py            # User
│   ├── group.py           # Group (participants, expense ids, settlement ids, BalanceSheet)
│   ├── expense.py         # Expense + ExpenseFactory (validation)
│   ├── settlement.py      # Settlement
│   ├── split_strategy.py  # SplitStrategy, EqualSplit, ExactSplit, PercentageSplit
│   └── balance_sheet.py   # Txn + BalanceSheet (the heart of the system)
├── repository/            # in-memory storage, one per entity
│   ├── user.py / group.py / expense.py / settlement.py
├── service/
│   └── splitwise_service.py   # SplitwiseService: the public API / orchestration
└── main.py                # test scenarios (see section 10)
```

Layering:

```
main.py  ->  SplitwiseService  ->  Repositories (find / save entities)
                    |
                    +->  core objects (Group, BalanceSheet, strategies, factory)
```

- **Service** orchestrates: it looks things up in repositories and coordinates the core objects.
- **Core** holds the rules. It does not know how things are stored.
- **Repositories** are plain dictionaries behind a small interface (`addX`, `getXById`). Swapping to a database later only touches this layer.

---

## 4. The domain model

| Class | Purpose | Key fields |
|---|---|---|
| `User` | A person | `id`, `name`, `email` |
| `Group` | A set of users sharing expenses | `participants`, `expenses` (ids), `settlements` (ids), `balance_sheet` |
| `Expense` | One shared cost | `id`, `amount`, `payer_id`, `payee_map` (user to share) |
| `Settlement` | A payment from one user to another | `id`, `amount`, `payer_id`, `receiver_id` |
| `BalanceSheet` | Net amounts between every pair of users in a group | `netBalance`, `users` |
| `Txn` | One "user1 is owed amount by user2" movement | `user1`, `user2`, `amount` |

A `Group` owns exactly one `BalanceSheet`, created together with the group.

---

## 5. How the balance sheet works (the core)

`BalanceSheet.netBalance` is a dictionary of dictionaries:

```python
# userB owes userA 100, userA owes userC 50
netBalance = {
    A: { B: +100, C: -50 },
    B: { A: -100 },
    C: { A: +50 },
}
```

**Sign convention** for `netBalance[a][b]`:
- **positive**: `b` owes `a`
- **negative**: `a` owes `b`

The sheet is **symmetric**: `netBalance[a][b] == -netBalance[b][a]` always. That is why every update touches two cells:

```python
# BalanceSheet.update_balance (inside the lock)
self.netBalance[a][b] = round(self.netBalance[a][b] + txn.amount, 2)
self.netBalance[b][a] = round(self.netBalance[b][a] - txn.amount, 2)
```

A `Txn(user1, user2, amount)` means "user1 is owed `amount` by user2". It is the one building block used by expenses, removals and settlements:

| Event | Transactions created |
|---|---|
| Expense paid by P, share S for user X | `Txn(P, X, S)` for each X (X owes P) |
| Remove that expense | `Txn(X, P, S)` for each X (exact reverse) |
| Settlement: `payer` pays `receiver` amount M | `Txn(payer, receiver, M)` |
| Remove that settlement | `Txn(receiver, payer, M)` |

The payer's own share is `Txn(P, P, S)`, which `update_balance` skips (nobody owes themselves).

### Worked example

Users 1, 2, 3. User 1 pays 300 for lunch, split equally (100 each).

1. Transactions: `Txn(1,1,100)` (skipped), `Txn(1,2,100)`, `Txn(1,3,100)`.
2. Sheet: `netBalance[1] = {2: +100, 3: +100}`, so users 2 and 3 each owe user 1 100.
3. User 2 settles 100 with user 1: `Txn(2,1,100)` brings `netBalance[1][2]` back to 0.
4. Now only user 3 owes user 1 100.

---

## 6. Split strategies (Strategy pattern)

How an expense is divided varies, so each way of dividing is its own class behind a common interface:

```python
class SplitStrategy(ABC):
    def getAmount(self): ...
    @abstractmethod
    def getSplit(self) -> Dict[int, float]:   # user_id -> share
```

| Strategy | Input | Behaviour |
|---|---|---|
| `EqualSplit(amount, participants, round_up_user_id)` | list of users | `amount / n` each, rounded to 2 decimals |
| `ExactSplit(amount, shares)` | explicit share per user | shares must add up to the amount, else returns `{}` (rejected) |
| `PercentageSplit(amount, percentages, round_up_user_id)` | percent per user | `amount * pct / 100` each, rounded |

Adding a new way to split (e.g. by shares/weights) means writing one new subclass. Nothing else changes (open/closed principle).

### The "leftover cent" problem

Splitting 100 three ways gives 33.33 + 33.33 + 33.33 = 99.99. One cent is missing. Equal and percentage splits compute the difference and add it to one chosen user (`round_up_user_id`) so the shares always add up to the total:

```python
split_amount = round(self.amount / len(self.participants), 2)         # 33.33
diff = round(self.amount - len(self.participants) * split_amount, 2)  # 0.01
shares[self.round_up_user_id] = round(shares[self.round_up_user_id] + diff, 2)  # 33.34
```

---

## 7. Money and rounding

The system works to **2 decimal places** using Python floats, so we apply `round(x, 2)` after **every** arithmetic step that is stored or compared.

Why every step? Floats cannot store most decimals exactly, and each `+` or `-` can add a tiny error:

```
34.0 + 0.01                      -> 34.01
sum of 14.29 six times + 14.26   -> 99.99999999999997   (not 100.0)
```

Without rounding, `total != amount` would wrongly reject a valid expense, or a balance could show `0.4999999999999999`.

Rounding is applied in:

| Place | What is rounded |
|---|---|
| `EqualSplit` / `PercentageSplit` | each share, the leftover `diff`, and the adjusted share |
| `ExactSplit` | the running total and the comparison with `amount` |
| `ExpenseFactory.create` | the running total and the comparison with `amount` |
| `BalanceSheet.update_balance` | each stored balance after `+` / `-` |
| `BalanceSheet.can_remove_user` | `round(v, 2) != 0` instead of truncating with `int(v)` |

> Production note: for real money, store integer cents (or `Decimal`) so the problem disappears instead of being patched with `round`. Rounding is the simple option used here.

---

## 8. The service API and key flows

`SplitwiseService` is the single entry point. It holds the four repositories.

| Method | What it does |
|---|---|
| `create_user(id, name, email)` | Creates and stores a user. Duplicate id returns `None`. |
| `create_group(id, name)` | Creates and stores a group (with its empty balance sheet). |
| `add_user_to_group(user_id, group_id)` | Adds to `group.participants` and to the balance sheet. |
| `remove_user_from_group(user_id, group_id)` | Allowed only if the user has no unsettled balance with anyone. |
| `add_expense(id, desc, strategy, group_id, payer_id)` | See flow below. |
| `remove_expense(expense_id, group_id)` | Applies the reverse transactions. |
| `add_settlement(id, amount, desc, payer_id, receiver_id, group_id)` | Records a payment and updates balances. |
| `remove_settlement(settlement_id, group_id)` | Reverses a settlement. |
| `get_balances(user_id, group_id)` | Returns `{other_user: amount}` (positive means they owe the user). |

### Flow: add an expense

```
add_expense(id, description, strategy, group_id, payer_id)
 1. reject if expense id already exists
 2. reject if group does not exist
 3. splits = strategy.getSplit()                    # who owes how much
 4. expense = ExpenseFactory.create(...)            # validate (see below); None if invalid
 5. save expense in repository, record id on the group
 6. build one Txn(payer, payee, share) per payee
 7. group.balance_sheet.update_balance(txns)        # the only step that changes balances
```

`ExpenseFactory.create` rejects: amount `<= 0`, missing payer, empty split, or shares that do not add up to the amount (compared after rounding).

### Flow: remove a user

```
remove_user_from_group(user_id, group_id)
 1. look up user and group
 2. balance_sheet.can_remove_user(user_id)   # every balance with every other user must be 0
 3. if not -> return False (the "unsettled amounts" error case)
 4. otherwise remove from group and from the balance sheet
```

A user who is owed money or owes money cannot leave. They must settle first.

---

## 9. Concurrency

The service has no global lock. The **only shared mutable state that concurrent expenses fight over is the balance sheet**, so that is where the lock lives.

The danger is a lost update. `netBalance[a][b] += x` is really read, add, write. Two threads can both read 0, both add 50 and both write 50, losing one update.

```python
class BalanceSheet:
    def __init__(self):
        ...
        self._lock = threading.Lock()

    def update_balance(self, txns):
        # All txns of one expense are validated and applied atomically.
        with self._lock:
            ...validate users...
            ...apply every txn (both cells)...

    def get_balance(self, user_id):
        with self._lock:
            return dict(self.netBalance[user_id])    # a copy, not the live dict
```

Design decisions:

- **Critical section = the whole `update_balance` call**, not each `+=`. An expense has several txns and each txn updates two mirrored cells; all must apply together or readers could see half an expense.
- **The lock sits in `BalanceSheet`** because it owns the data. Every group has its own sheet, so the lock is naturally **per group**, and different groups never block each other.
- Remove expense, add settlement and remove settlement all go through `update_balance`, so they are covered too.
- **Split calculation and validation stay outside the lock.** They only work on local data.
- `get_balance` returns a **copy** under the lock so a caller cannot see a half-applied update or mutate internal state.
- A plain `Lock` is enough because no locked method calls another locked method.
- The repositories are assumed to handle their own thread safety.

### Known limitations

The lock deliberately covers only balances. These are not protected:

- **Check-then-act on ids**: two threads adding the same expense id can both pass the "already exists" check.
- **Removing a user while an expense is being added**: `can_remove_user` and the actual removal are not atomic with `update_balance`.
- `BalanceSheet.remove_user` removes the user from `netBalance` but not from `self.users`.
- `add_expense` ignores the boolean returned by `update_balance` (e.g. when a payer or payee is not in the group the expense is stored but balances do not change).

---

## 10. Testing: `main.py`

`main.py` is a runnable script that exercises the service end to end and prints readable results. Run it from this directory:

```
python3 main.py
```

Each scenario prints the expenses it adds, who owes whom after each step, and `[PASS]` / `[FAIL]` lines (expected vs actual).

| Scenario | What it checks |
|---|---|
| 1. Two users, default group | Equal splits both ways, balances net out |
| 2. Multi-user group | Equal, exact and percentage splits in one group, with hand-calculated expected balances |
| 3. Add / remove users | Removing a user with unsettled balance is rejected; new users start at zero; zero-balance users can leave |
| 4. Settlements | Full and partial settle, removal after settling, undoing a settlement |
| 5. Concurrent expenses (plain) | 20 threads x 50 expenses. Passes even without a lock sometimes, because CPython rarely switches threads mid `+=` |
| 6. Rounding | 100/3, 10/3, 33/33/34% of 100.01, ten 0.10 expenses, 100 split 7 ways (exact comparison, raw values printed) |
| 7. Forced race | Two different expenses added concurrently, with a small sleep injected into the test (not the service) to make the race reliable. Fails without the balance lock, passes with it |

---

## 11. Design summary

- **Group-centric model**: one code path for 1-to-1 and group expenses.
- **Balance sheet, not debt list**: a symmetric net-balance matrix updated incrementally.
- **Txn as the single primitive**: expenses, settlements and their reversals are all `Txn`s.
- **Strategy pattern** for splits and **Factory** for validated expenses.
- **Repository layer** hides storage; the **service** is the only API.
- **Lock around the balance update** (per group) to prevent lost updates.

### Possible extensions

- Store money as integer cents / `Decimal`.
- Validate that payer and payees are group members; reject zero/negative settlements and self-settlements.
- Make remove-expense idempotent (do not reverse balances twice).
- Atomic add-if-absent in repositories; a service-level lock for user removal vs expense.
- Simplify debts (minimise the number of payments needed to settle a group).
- Persist to a database with transactions.
