---
title: "CQRS: The Restaurant Dashboard That Slowed Down Checkout"
summary: Restaurant owners refreshing their live dashboard ran 6-table joins on the same database that checkout writes to. At peak hours, checkout crawled. CQRS gives reads and writes separate models.
topic: CQRS & Event Sourcing
---

<p class="hook">Every 10 seconds, 8,000 restaurant tablets refreshed a "live dashboard": today's orders, revenue, top dishes, average prep time. Each refresh was a 6-table join on the database checkout writes to. At 8 PM, placing an order took 9 seconds.</p>

## 📘 The theory

> **"CQRS stands for Command Query Responsibility Segregation. It's a pattern... that you can use a different model to update information than the model you use to read information."** — Martin Fowler, building on Greg Young's work

It grows out of a simpler, older principle:

> **Command–Query Separation (CQS):** a method should either *change state* (a command) or *return data* (a query), but not both. — Bertrand Meyer

CQRS applies CQS at the level of **whole models**, not just single methods.

**In plain words:** the shape of data that's good for **enforcing rules on writes** (normalised, inside aggregates) is rarely the shape that's good for **fast, varied reads** (denormalised, pre-computed for each screen). So build two models: one for each job.

### Key ideas

- **Command side (write model):** handles commands such as `PlaceOrder` and `MarkReady`. Uses the aggregates and invariants from the DDD posts, and is optimised for **correctness**.
- **Query side (read model):** one or more **projections**, pre-built views shaped exactly like the screens that use them ("restaurant dashboard", "customer order history"). Optimised for **speed**. No business rules live here.
- **Synchronisation:** the write side publishes **events**, and **projectors** update the read models. They can be updated in the same transaction (simple), or asynchronously through events (scalable, but **eventually consistent**).
- **Read and write sides scale independently:** reads often outnumber writes 100 to 1. Read models can live in a different store (Redis, Elasticsearch, a read replica).
- **CQRS doesn't require Event Sourcing**, and Event Sourcing doesn't require CQRS. They're often used together (tomorrow's post), but they're separate decisions.

### Structure

```text
                    ┌──────────── WRITE SIDE ─────────────┐
   PlaceOrder ────► │ command handler → Order aggregate    │──events──┐
   MarkReady  ────► │ (rules, invariants, normalised data) │          │
                    └──────────────────────────────────────┘          ▼
                                                               ┌─────────────┐
                    ┌──────────── READ SIDE ──────────────┐    │ projector   │
   GetDashboard ──► │ dashboard["R7"] → instant lookup     │◄───│ updates the │
   GetHistory   ──► │ history["C42"]  → instant lookup     │◄───│ read models │
                    └──────────────────────────────────────┘    └─────────────┘
```

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| Fast reads: each screen gets a pre-built answer | Two models to build and keep in sync |
| Reads and writes scale independently | **Eventual consistency**: a read may lag the write by a moment |
| The write model stays focused on rules | Projections must be rebuilt when you change their shape |
| Many read models for many screens | Real complexity, so it's wrong for simple CRUD |

## 🍛 Real-time example: FoodDash

### The situation

The dashboard query recomputed everything from raw orders, on every refresh, from every tablet:

```python
orders_table = [
    {"id": 1, "restaurant": "R7", "dish": "Chicken Biryani", "qty": 2, "price": 320, "prep": 18},
    {"id": 2, "restaurant": "R7", "dish": "Raita", "qty": 1, "price": 40, "prep": 18},
    # ...imagine 2 million rows, joined with 5 more tables
]


def dashboard_query(restaurant_id):
    rows = [r for r in orders_table if r["restaurant"] == restaurant_id]   # full scan
    return {"revenue": sum(r["qty"] * r["price"] for r in rows), "orders": len({r["id"] for r in rows})}


print(dashboard_query("R7"))
```

```output
{'revenue': 680, 'orders': 2}
```

It gives the right answer, but it's computed from scratch 800 times a second, on the same database checkout needs.

### Applying the theory

**Write side:** commands, an aggregate with rules, and events:

```python
from collections import Counter
from dataclasses import dataclass, field


@dataclass(frozen=True)
class OrderPlaced:
    order_id: int
    restaurant_id: str
    lines: tuple            # ((dish, qty, price), ...)


@dataclass(frozen=True)
class OrderReady:
    order_id: int
    restaurant_id: str
    prep_minutes: int


class Order:                                            # write model: rules live here
    def __init__(self, order_id, restaurant_id, lines):
        if not lines:
            raise ValueError("Order must have at least one item")
        self.id, self.restaurant_id, self.lines, self.status = order_id, restaurant_id, lines, "PLACED"

    def mark_ready(self, prep_minutes: int) -> OrderReady:
        if self.status != "PLACED":
            raise ValueError(f"Order {self.id} is already {self.status}")
        self.status = "READY"
        return OrderReady(self.id, self.restaurant_id, prep_minutes)


class CommandHandlers:
    def __init__(self, publish):
        self.orders: dict[int, Order] = {}
        self.publish = publish

    def place_order(self, order_id: int, restaurant_id: str, lines: tuple) -> None:
        self.orders[order_id] = Order(order_id, restaurant_id, lines)
        self.publish(OrderPlaced(order_id, restaurant_id, lines))

    def mark_ready(self, order_id: int, prep_minutes: int) -> None:
        self.publish(self.orders[order_id].mark_ready(prep_minutes))
```

**Read side:** a projection shaped exactly like the dashboard screen, updated incrementally as each event arrives:

```python
@dataclass
class Dashboard:                                        # read model: no rules, just answers
    orders: int = 0
    revenue: int = 0
    top_dishes: Counter = field(default_factory=Counter)
    prep_total: int = 0
    ready_count: int = 0

    def view(self) -> dict:
        avg = round(self.prep_total / self.ready_count) if self.ready_count else None
        return {"orders": self.orders, "revenue": f"₹{self.revenue:,}",
                "top": [d for d, _ in self.top_dishes.most_common(2)], "avg_prep_min": avg}


class DashboardProjector:
    def __init__(self):
        self.boards: dict[str, Dashboard] = {}

    def apply(self, event) -> None:
        board = self.boards.setdefault(event.restaurant_id, Dashboard())
        if isinstance(event, OrderPlaced):
            board.orders += 1
            for dish, qty, price in event.lines:
                board.revenue += qty * price
                board.top_dishes[dish] += qty
        elif isinstance(event, OrderReady):
            board.prep_total += event.prep_minutes
            board.ready_count += 1


def get_dashboard(projector: DashboardProjector, restaurant_id: str) -> dict:   # the query
    return projector.boards[restaurant_id].view()                                # O(1) lookup
```

Wire them together and run the evening:

```python
projector = DashboardProjector()
commands = CommandHandlers(publish=projector.apply)    # in production: via the broker + outbox

commands.place_order(1, "R7", (("Chicken Biryani", 2, 320), ("Raita", 1, 40)))
commands.place_order(2, "R7", (("Mutton Biryani", 1, 420), ("Chicken Biryani", 1, 320)))
commands.place_order(3, "R7", (("Chicken 65", 1, 280),))
commands.mark_ready(1, prep_minutes=18)
commands.mark_ready(2, prep_minutes=24)

print(get_dashboard(projector, "R7"))

try:
    commands.mark_ready(1, prep_minutes=5)             # the write side still enforces the rules
except ValueError as e:
    print("Command rejected:", e)
```

```output
{'orders': 3, 'revenue': '₹1,700', 'top': ['Chicken Biryani', 'Raita'], 'avg_prep_min': 21}
Command rejected: Order 1 is already READY
```

8,000 tablets now read a **pre-computed** answer, and checkout's database only handles writes. If the restaurant app team wants a "weekly trends" screen tomorrow, they add **another projector** over the same events, without touching the write side.

## 🌍 Where you've seen it

- **Social media feeds:** a post is written once, then "fanned out" into millions of pre-built timelines (read models).
- **E-commerce search:** orders and products live in a relational database, and search reads from an Elasticsearch index built from change events.
- **Read replicas:** the simplest form of read/write separation, with the same model but different databases.
- **Materialised views** in Postgres are a database-native read model.

## ⚠️ When NOT to use it

> *"For most systems CQRS adds risky complexity."* — Martin Fowler

If your reads are simple and fast enough with an index or a cached query, don't build projections. CQRS pays off when **reads and writes have very different shapes or loads**, as with live dashboards, feeds, search and reporting, and **usually only for part of the system**. Day 35 goes through how to decide.

## 🧠 Quick check

A restaurant owner marks an order ready, and their dashboard still shows the old average for half a second. Bug or expected?

<details><summary>Show answer</summary>
Expected, if the read model is updated asynchronously: that's eventual consistency. Handle it in the UX. The tablet can update its own view optimistically after the command succeeds, or show "updating...". If a screen truly can't tolerate any lag, update that projection in the same transaction as the write, or read from the write model for that one screen.
</details>

## 🏋️ Try it yourself

Add a second projection: **customer order history** (`history["C42"]` → a list of `{order_id, restaurant, total, status}`). What field does `OrderPlaced` need that it doesn't have yet? Notice that adding a field to an event is like changing a public API.

> **Today's takeaway:** Use one model to enforce rules on writes, and separate, pre-built models to answer reads fast. Accept a moment of lag in exchange, and only do it where reads and writes really pull in different directions.
