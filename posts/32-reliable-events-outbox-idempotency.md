---
title: "Reliable Events: Outbox, Idempotency and Sagas, or Why Asha Got Double Points"
summary: A crash between saving an order and publishing its event lost the event. A retry delivered another one twice. Here's the toolkit that makes event-driven systems trustworthy.
topic: Event-Driven Architecture
---

<p class="hook">Two bugs in one week. Order #1001 was saved, but its <code>order.placed</code> event never left: the app crashed in between, and the kitchen never heard about it. Order #1002's event was delivered twice, and the customer got loyalty points twice. Welcome to distributed systems.</p>

## 📘 The theory

### Problem 1: the dual-write problem

Saving to the database and publishing to the broker are **two separate systems**. There's no single transaction across both, so a crash between them leaves you inconsistent:

```text
   save order to DB   ✅
   ─── 💥 crash ───
   publish event      ❌ never happens → the kitchen never cooks
```

Publishing *first* doesn't help either: then the event goes out for an order that might fail to save.

### Solution: the transactional outbox

> **Write the event into an `outbox` table in the same database transaction as the business change. A separate relay process reads the outbox and publishes to the broker.**

- One local transaction: **both rows or neither**. A crash can't leave an order without its event.
- The relay keeps retrying until the broker confirms, then marks the row as published.
- **Change Data Capture (CDC)** tools such as Debezium do the relay's job by reading the database log.

### Problem 2: at-least-once delivery means duplicates

Brokers and relays **retry** when they're unsure whether something was delivered. In practice, **exactly-once delivery doesn't exist** between independent systems. You get **at-least-once**, which means consumers *will* sometimes see the same event twice.

### Solution: idempotent consumers

> **An operation is idempotent if doing it twice has the same effect as doing it once.**

- Give every event a unique **`event_id`**.
- The consumer records the ids it has processed (ideally in the **same transaction** as its own change) and skips any it has already seen.
- Some operations are naturally idempotent ("set status to DELIVERED"). Others need the check ("add 67 points").

### Problem 3: a business process spans several services

"Charge payment → kitchen accepts → assign rider." If the kitchen rejects the order after the payment went through, there's no distributed `ROLLBACK`.

### Solution: sagas

> **A saga is a sequence of local transactions. Each step has a compensating action that semantically undoes it if a later step fails.**

| Step | Action | Compensation if a later step fails |
|---|---|---|
| 1 | Charge ₹672 | Refund ₹672 |
| 2 | Kitchen accepts | Kitchen cancels the ticket |
| 3 | Assign rider | Release the rider |

Sagas can be **choreographed** (each service reacts to the previous step's events) or **orchestrated** (a saga coordinator sends commands and tracks progress). That's the choice from Day 31 again.

### The reliability toolkit

| Problem | Pattern |
|---|---|
| Lost events on crash | **Transactional outbox** (or CDC) |
| Duplicate deliveries | **Idempotent consumers** with event ids |
| A message that always fails | **Retries with backoff**, then a **dead-letter queue** for humans |
| A process across services | **Saga** with compensations |
| Out-of-order events | Sequence numbers or versions; ignore stale updates |

## 🍛 Real-time example: FoodDash

### The situation

```python
def place_order_naive(db, broker, order, crash=False):
    db.append(order)                          # write 1: database
    if crash:
        raise RuntimeError("pod killed during deploy")
    broker.append({"topic": "order.placed", **order})   # write 2: broker


db, broker = [], []
try:
    place_order_naive(db, broker, {"order_id": 1001, "total": 672}, crash=True)
except RuntimeError:
    pass
print("orders in DB:", len(db), "| events published:", len(broker))
```

```output
orders in DB: 1 | events published: 0
```

There's an order the kitchen will never hear about.

### Applying the theory

**Step 1: the outbox.** The order and its event are written in **one** SQLite transaction:

```python
import json
import sqlite3
from collections import defaultdict

db = sqlite3.connect(":memory:")
db.executescript("""
    CREATE TABLE orders (id INTEGER PRIMARY KEY, customer TEXT, total INTEGER);
    CREATE TABLE outbox (
        event_id TEXT PRIMARY KEY, topic TEXT, payload TEXT, published INTEGER DEFAULT 0);
""")


def place_order(order_id: int, customer: str, total: int) -> None:
    with db:                                            # one transaction: both rows or neither
        db.execute("INSERT INTO orders VALUES (?, ?, ?)", (order_id, customer, total))
        db.execute("INSERT INTO outbox (event_id, topic, payload) VALUES (?, ?, ?)",
                   (f"evt-{order_id}", "order.placed",
                    json.dumps({"order_id": order_id, "customer": customer, "total": total})))


place_order(1001, "C42", 672)
try:
    place_order(1001, "C77", 300)                       # duplicate id: the whole transaction fails
except sqlite3.IntegrityError:
    print("duplicate order rejected; outbox untouched")
print("outbox rows:", db.execute("SELECT COUNT(*) FROM outbox").fetchone()[0])
```

```output
duplicate order rejected; outbox untouched
outbox rows: 1
```

**Step 2: the relay.** It publishes unpublished rows and marks them done. If it crashes in between, the row stays unpublished and gets **sent again**, which is exactly why consumers must be idempotent:

```python
broker: list[dict] = []


def relay(crash_after_send: bool = False) -> None:
    rows = db.execute("SELECT event_id, topic, payload FROM outbox "
                      "WHERE published = 0 ORDER BY rowid").fetchall()
    for event_id, topic, payload in rows:
        broker.append({"event_id": event_id, "topic": topic, **json.loads(payload)})
        if crash_after_send:
            print(f"relay crashed after sending {event_id}, before marking it")
            return
        with db:
            db.execute("UPDATE outbox SET published = 1 WHERE event_id = ?", (event_id,))


relay(crash_after_send=True)    # 💥
relay()                         # restarted: sends evt-1001 AGAIN
print("events on the broker:", [e["event_id"] for e in broker])
```

```output
relay crashed after sending evt-1001, before marking it
events on the broker: ['evt-1001', 'evt-1001']
```

**Step 3: an idempotent consumer.** It processes each `event_id` once, however many times the event arrives:

```python
class LoyaltyService:
    def __init__(self):
        self.points = defaultdict(int)
        self.processed: set[str] = set()     # in production: a table, updated in the same transaction

    def handle(self, event: dict) -> None:
        if event["event_id"] in self.processed:
            print(f"loyalty: skipped duplicate {event['event_id']}")
            return
        self.points[event["customer"]] += event["total"] // 10
        self.processed.add(event["event_id"])
        print(f"loyalty: +{event['total'] // 10} points for {event['customer']}")


loyalty = LoyaltyService()
for event in broker:
    loyalty.handle(event)
print("Asha's points:", loyalty.points["C42"])
```

```output
loyalty: +67 points for C42
loyalty: skipped duplicate evt-1001
Asha's points: 67
```

**No lost events** (outbox) plus **no double effects** (idempotency) gives you **effectively-once processing**, which is the best a distributed system can honestly offer.

## 🌍 Where you've seen it

- **Payment APIs** (Stripe, Razorpay) accept an **`Idempotency-Key`** header, so retrying a "charge" request never charges twice.
- **UPI:** a transaction reference ensures a retried payment isn't debited twice.
- **Debezium + Kafka:** the standard open-source outbox and CDC setup.
- **Travel bookings:** "flight booked, hotel failed → cancel flight" is a saga with compensation.

## ⚠️ When NOT to use it

If you're not using a broker at all (one service, one database, plain function calls), you don't need an outbox, because one database transaction already covers you. And not every consumer needs a dedup table: if the operation is naturally idempotent ("set status to X"), skip the bookkeeping.

## 🧠 Quick check

The loyalty service adds points and then records the `event_id`, in **two separate** database transactions. It crashes in between. What happens when the event is redelivered?

<details><summary>Show answer</summary>
The points were added, but the id wasn't recorded, so the redelivered event is processed again: double points. The fix is to update the points and record the processed <code>event_id</code> in the <strong>same local transaction</strong>. It's the outbox idea in reverse, sometimes called an "inbox".
</details>

## 🏋️ Try it yourself

Write a tiny **orchestrated saga** for checkout: `charge → kitchen_accept → assign_rider`, where each step is a function that may raise. On failure, run the compensations for the steps that succeeded, in **reverse** order. Test it with the kitchen rejecting the order.

> **Today's takeaway:** Write events in the same transaction as your data (outbox), expect every event to arrive more than once (idempotent consumers), and undo multi-service steps with compensations (sagas). That's what makes event-driven systems trustworthy.
