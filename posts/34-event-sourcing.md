---
title: "Event Sourcing: “My Wallet Should Have ₹320!” Proving What Really Happened"
summary: A customer disputes their wallet balance, and all the database has is one number. Event Sourcing stores every change as an event, so you can explain, audit and replay any balance at any moment.
topic: CQRS & Event Sourcing
---

<p class="hook">"My FoodDash wallet shows ₹120. It should be ₹320!" Support opened the database and found <code>balance = 120</code>. That's it. No history, no explanation, no way to prove who's right. The team refunded ₹200 just to make the problem go away. It happened 900 times that month.</p>

## 📘 The theory

> **"Event Sourcing ensures that all changes to application state are stored as a sequence of events. Not just can we query these events, we can also use the event log to reconstruct past states."** — Martin Fowler

**In plain words:** instead of storing the **current state** and overwriting it, store **every change** as an event, and never edit or delete those events. The current state is just the result of replaying them all from the start. A bank statement works exactly this way.

### Key ideas

- **Events are the source of truth.** The `wallet_events` log *is* the database. The balance is derived from it.
- **Append-only:** events are never updated or deleted. A mistake is fixed with a new, correcting event (like a bank's reversal entry).
- **Rehydration:** to load an aggregate, read its events and **replay** (fold) them: `state = apply(apply(apply(empty, e1), e2), e3)`.
- **Optimistic concurrency:** append with an **expected version** ("I read 3 events, so append as event 4"). If someone else appended first, retry. This is the same idea as Day 29.
- **Projections:** read models built by replaying events. This is why ES pairs so naturally with CQRS (yesterday's post). And you can **build new projections retroactively** over all of history.
- **Snapshots:** after thousands of events, save a snapshot of the state every N events and replay only the events after it.
- **Temporal queries:** "what was the balance on 1 November at 9 PM?" is just a replay that stops early.

### Structure

```text
  wallet C42 event stream (append-only)
  ┌───┬────────────────────────────┬─────────┐
  │ v │ event                      │ balance │ ← derived by replaying, never stored as truth
  ├───┼────────────────────────────┼─────────┤
  │ 1 │ ToppedUp ₹500 (UPI)        │   500   │
  │ 2 │ PaidForOrder ₹380 (#1001)  │   120   │
  │ 3 │ RefundCredited ₹200 (#998) │   320   │
  │ 4 │ ...                        │         │
  └───┴────────────────────────────┴─────────┘
        │ replay           │ replay            │ replay
        ▼                  ▼                   ▼
    Wallet aggregate   Statement view     Cashback analytics
     (rules)           (projection)       (a NEW projection, built from all history)
```

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| A complete, tamper-evident **audit trail** | A big shift in thinking for the team |
| **Time travel**: state at any moment | **Event schema evolution**: old events live forever (versioning, "upcasting") |
| New read models built from all of history | **Privacy**: "delete my data" is hard with immutable logs (crypto-shredding) |
| Debugging: replay exactly what happened | Usually requires CQRS for queries, which means eventual consistency |
| Natural fit for event-driven systems | Replays get slow without snapshots |

## 🍛 Real-time example: FoodDash

### The situation

```python
wallets = {"C42": 500}


def pay(customer, amount):
    wallets[customer] -= amount          # the old value is gone forever


def refund(customer, amount):
    wallets[customer] += amount


pay("C42", 380)
# A refund of ₹200 for order #998 was "issued"... or did the refund job crash? Nobody knows.
print("Balance:", wallets["C42"], "| history: none. Who's right, the customer or us?")
```

```output
Balance: 120 | history: none. Who's right, the customer or us?
```

### Applying the theory

**The events:** past-tense facts about a wallet:

```python
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class ToppedUp:
    amount: int
    via: str
    at: datetime


@dataclass(frozen=True)
class PaidForOrder:
    amount: int
    order_id: int
    at: datetime


@dataclass(frozen=True)
class RefundCredited:
    amount: int
    order_id: int
    at: datetime


@dataclass(frozen=True)
class CashbackCredited:
    amount: int
    campaign: str
    at: datetime
```

**An append-only event store** with optimistic concurrency:

```python
class ConcurrencyError(Exception):
    pass


class EventStore:
    def __init__(self):
        self._streams: dict[str, list] = {}

    def read(self, stream_id: str) -> list:
        return list(self._streams.get(stream_id, []))

    def append(self, stream_id: str, events: list, expected_version: int) -> None:
        stream = self._streams.setdefault(stream_id, [])
        if len(stream) != expected_version:
            raise ConcurrencyError(f"{stream_id}: expected v{expected_version}, found v{len(stream)}")
        stream.extend(events)                    # append only: never update, never delete
```

**The aggregate:** its state comes *only* from replaying events, and its rules produce new events:

```python
class Wallet:
    def __init__(self, customer_id: str, history: list):
        self.customer_id, self.balance, self.version = customer_id, 0, 0
        self.pending: list = []
        for event in history:                    # rehydrate by replaying
            self._apply(event)
            self.version += 1

    def _apply(self, e) -> None:
        if isinstance(e, (ToppedUp, RefundCredited, CashbackCredited)):
            self.balance += e.amount
        elif isinstance(e, PaidForOrder):
            self.balance -= e.amount

    def _raise(self, e) -> None:
        self._apply(e)
        self.pending.append(e)

    # commands → validate → raise events
    def top_up(self, amount: int, via: str, at: datetime) -> None:
        if not 10 <= amount <= 10_000:
            raise ValueError("Top-ups must be between ₹10 and ₹10,000")
        self._raise(ToppedUp(amount, via, at))

    def pay(self, amount: int, order_id: int, at: datetime) -> None:
        if amount > self.balance:
            raise ValueError(f"Insufficient balance: ₹{self.balance} < ₹{amount}")
        self._raise(PaidForOrder(amount, order_id, at))

    def credit_refund(self, amount: int, order_id: int, at: datetime) -> None:
        self._raise(RefundCredited(amount, order_id, at))


def load(store: EventStore, customer_id: str) -> Wallet:
    return Wallet(customer_id, store.read(f"wallet-{customer_id}"))


def save(store: EventStore, wallet: Wallet) -> None:
    store.append(f"wallet-{wallet.customer_id}", wallet.pending, expected_version=wallet.version)
```

**A month of Asha's wallet**, then the support call:

```python
store = EventStore()
t = lambda day, hour: datetime(2026, 11, day, hour)

w = load(store, "C42")
w.top_up(500, "UPI", t(1, 12))
w.pay(380, 1001, t(3, 20))
save(store, w)

w = load(store, "C42")
w.credit_refund(200, 998, t(5, 10))
save(store, w)

store.append("wallet-C42", [CashbackCredited(30, "DIWALI30", t(9, 21))], expected_version=3)

# ── Support opens the dispute ──
print(f"Current balance: ₹{load(store, 'C42').balance}")
print("Statement:")
running = 0
for e in store.read("wallet-C42"):
    sign = -1 if isinstance(e, PaidForOrder) else 1
    running += sign * e.amount
    print(f"  {e.at:%d %b %H:%M}  {type(e).__name__:<17}{sign * e.amount:+5}   = ₹{running}")
```

```output
Current balance: ₹350
Statement:
  01 Nov 12:00  ToppedUp          +500   = ₹500
  03 Nov 20:00  PaidForOrder      -380   = ₹120
  05 Nov 10:00  RefundCredited    +200   = ₹320
  09 Nov 21:00  CashbackCredited   +30   = ₹350
```

Support can now say: *"You saw ₹120 on 3 November after order #1001. The ₹200 refund for #998 arrived on 5 November, so the balance became ₹320, and Diwali cashback took it to ₹350."* That's a dispute settled with evidence, not a refund given just to make it go away.

**Time travel** is just a replay that stops early:

```python
def balance_as_of(store: EventStore, customer_id: str, moment: datetime) -> int:
    return Wallet(customer_id, [e for e in store.read(f"wallet-{customer_id}") if e.at <= moment]).balance


print("Balance on 4 Nov:", balance_as_of(store, "C42", t(4, 23)))
```

```output
Balance on 4 Nov: 120
```

**A brand-new projection over all of history:** finance asks *"How much did the Diwali cashback campaign cost?"* Nobody planned for this report, but the events already contain the answer:

```python
def campaign_cost(store: EventStore, stream_ids: list[str], campaign: str) -> int:
    return sum(e.amount for sid in stream_ids for e in store.read(sid)
               if isinstance(e, CashbackCredited) and e.campaign == campaign)


print("DIWALI30 cost so far: ₹", campaign_cost(store, ["wallet-C42"], "DIWALI30"), sep="")

stale = Wallet("C42", store.read("wallet-C42")[:2])       # someone holding an old copy
stale.pay(50, 1010, t(10, 13))
try:
    save(store, stale)
except ConcurrencyError as e:
    print("Rejected stale write:", e)
```

```output
DIWALI30 cost so far: ₹30
Rejected stale write: wallet-C42: expected v2, found v4
```

## 🌍 Where you've seen it

- **Your bank statement:** banks have kept ledgers this way for centuries. The balance is derived, and the entries are the truth.
- **Git:** commits are events, the working tree is a projection, and `git checkout <old-commit>` is time travel.
- **Accounting ledgers**, where corrections are new entries, never erasures.
- **EventStoreDB, Axon, Marten**, and Kafka used as an event log.

## ⚠️ When NOT to use it

Event Sourcing is one of the most **expensive** patterns to adopt and to back out of. Don't use it for CRUD data where history doesn't matter (restaurant menus, user preferences), or if your team is new to event-driven thinking. Use it where **history is the business**: money, wallets, ledgers, compliance, anything people dispute. More tomorrow.

## 🧠 Quick check

A refund event was recorded with the wrong amount (₹2,000 instead of ₹200). Can you just edit the event?

<details><summary>Show answer</summary>
No. Events are immutable facts about what the system did, and the wrong refund <em>did</em> happen. Append a correcting event, such as <code>RefundReversed(1800, reason="data entry error")</code>. The history now shows the mistake <em>and</em> the fix, which is exactly what auditors want to see.
</details>

## 🏋️ Try it yourself

Add **snapshots**: every 100 events, store `(version, balance)`. Make `load()` start from the latest snapshot and replay only the newer events. Then add a v2 of `ToppedUp` that includes `fee`, and write an "upcaster" that converts old v1 events into v2 (with `fee=0`) when they're read.

> **Today's takeaway:** Store what happened, not just where you ended up. With an append-only log of events, any balance can be explained, any past moment can be replayed, and new questions can be answered from the full history.
