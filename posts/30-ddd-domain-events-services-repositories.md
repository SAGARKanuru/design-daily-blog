---
title: "DDD: Domain Events, Domain Services and Repositories: The Late-Delivery Credit"
summary: When an order is delivered late, the customer gets a credit, the rider gets paid, and loyalty points are added. Domain events announce what happened, and a domain service decides the fair compensation.
topic: Domain-Driven Design
---

<p class="hook">"Delivered 38 minutes late. No apology, no credit." The compensation rules existed, in a spreadsheet the support team used manually. 12,000 late orders a month were waiting on a human to open it.</p>

## 📘 The theory

Today we finish DDD's tactical toolkit with three building blocks that connect everything we've seen.

### 1. Domain events

> **"Something happened that domain experts care about."** — Vaughn Vernon, *Implementing Domain-Driven Design*

- A **record of a business fact**, named in the **past tense** in the ubiquitous language: `OrderDelivered`, `PaymentFailed`, `RiderAssigned`.
- **Immutable:** what happened, happened. It carries the facts others need (ids, amounts, timings).
- **Raised by aggregates** when their state changes, and **published after the change is saved**.
- **Why they matter:** they let other parts of the system (and other aggregates or contexts) react **without the aggregate knowing about them**. This is how rules that span aggregates become eventually consistent (yesterday's rule 4).

### 2. Domain services

> **"When a significant process or transformation in the domain is not a natural responsibility of an Entity or Value Object, add an operation to the model as a standalone interface declared as a Service."** — Eric Evans

- **Stateless** business logic that doesn't belong to a single entity. "How much credit does a late delivery earn?" depends on the delay, the customer's tier and the order value. It isn't the order's job or the customer's job.
- Named in the ubiquitous language: `LateDeliveryCompensation`, not `CompensationHelper`.
- **Not the same as an application service.** An *application* service (Clean Architecture's use case) orchestrates: load, call the domain, save, publish. A *domain* service holds **business rules**.

### 3. Repositories

> **"A Repository represents all objects of a certain type as a conceptual set... like a collection."** — Eric Evans

- **One repository per aggregate root:** `orders.get(id)`, `orders.save(order)`. There's no repository for `OrderLine`, because lines are reached through their root.
- **Collection-like interface, in domain terms:** `orders.late_since(date)`, not `run_sql(...)`.
- It's a **driven port** (Day 25). The interface lives in the domain, and the SQL lives in an adapter.

### How they fit together

```text
  DeliverOrder (application service)
    1. order = orders.get(id)                       ← Repository
    2. order.mark_delivered(actual_minutes)         ← Aggregate raises OrderDelivered
    3. orders.save(order)
    4. bus.publish(order.pull_events())             ← Domain event goes out
                    │
       ┌────────────┼───────────────────┐
       ▼            ▼                   ▼
   Loyalty     Compensation         Review request
   +points     uses LateDelivery-   "How was your food?"
               Compensation          ← Domain service decides the ₹
```

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| Aggregates stay focused, and side effects are decoupled | The flow is spread across handlers |
| Business rules (like compensation) live in one named place | Events must be designed and versioned like an API |
| Repositories keep persistence out of the domain | In-process events are lost if the app crashes (Day 32 fixes this) |

## 🍛 Real-time example: FoodDash

### The situation

The delivery endpoint did everything inline, and the late-delivery rules lived in a spreadsheet:

```python
def mark_delivered_endpoint(order, actual_minutes):
    order["status"] = "DELIVERED"
    order["points"] = order["total"] // 10
    # TODO: late-delivery credit. Support handles it manually via the spreadsheet
    return order
```

### Applying the theory

**The aggregate raises an event:**

```python
from dataclasses import dataclass
from collections import defaultdict


@dataclass(frozen=True)
class OrderDelivered:                                   # domain event: past tense, immutable
    order_id: int
    customer_id: str
    total: int
    minutes_late: int


class Order:                                            # aggregate root
    def __init__(self, order_id: int, customer_id: str, total: int, promised_minutes: int):
        self.id, self.customer_id, self.total = order_id, customer_id, total
        self.promised_minutes, self.status = promised_minutes, "PICKED_UP"
        self._events: list = []

    def mark_delivered(self, actual_minutes: int) -> None:
        if self.status != "PICKED_UP":
            raise ValueError(f"Can't deliver an order that is {self.status}")
        self.status = "DELIVERED"
        late = max(0, actual_minutes - self.promised_minutes)
        self._events.append(OrderDelivered(self.id, self.customer_id, self.total, late))

    def pull_events(self) -> list:
        events, self._events = self._events, []
        return events
```

**The domain service holds the compensation rules**, which used to live in the spreadsheet:

```python
class LateDeliveryCompensation:
    """Business rules agreed with the customer-experience team."""

    def credit_for(self, minutes_late: int, order_total: int, tier: str) -> int:
        if minutes_late <= 10:
            return 0                                     # within the grace period
        credit = 50 if minutes_late <= 30 else 100
        if tier == "GOLD":
            credit *= 2
        return min(credit, order_total // 2)             # never more than half the order
```

**The repository, a tiny event bus, and the application service:**

```python
class InMemoryOrderRepository:
    def __init__(self, *orders: Order):
        self._orders = {o.id: o for o in orders}

    def get(self, order_id: int) -> Order:
        return self._orders[order_id]

    def save(self, order: Order) -> None:
        self._orders[order.id] = order


class EventBus:
    def __init__(self):
        self._handlers = defaultdict(list)

    def subscribe(self, event_type, handler):
        self._handlers[event_type].append(handler)

    def publish(self, events):
        for event in events:
            for handler in self._handlers[type(event)]:
                handler(event)


class DeliverOrder:                                      # application service (use case)
    def __init__(self, orders, bus):
        self.orders, self.bus = orders, bus

    def execute(self, order_id: int, actual_minutes: int) -> None:
        order = self.orders.get(order_id)
        order.mark_delivered(actual_minutes)
        self.orders.save(order)
        self.bus.publish(order.pull_events())            # only after a successful save
```

**Each reaction is a separate handler.** None of them is known to `Order`:

```python
TIERS = {"C42": "REGULAR", "C77": "GOLD"}
compensation = LateDeliveryCompensation()


def award_loyalty(e: OrderDelivered):
    print(f"  loyalty: +{e.total // 10} points for {e.customer_id}")


def compensate_if_late(e: OrderDelivered):
    credit = compensation.credit_for(e.minutes_late, e.total, TIERS[e.customer_id])
    if credit:
        print(f"  wallet: ₹{credit} credit to {e.customer_id} ({e.minutes_late} min late, sorry!)")


def request_review(e: OrderDelivered):
    print(f"  review: ask {e.customer_id} about order {e.order_id} in 30 min")


bus = EventBus()
for handler in (award_loyalty, compensate_if_late, request_review):
    bus.subscribe(OrderDelivered, handler)

orders = InMemoryOrderRepository(Order(1001, "C42", 672, 35), Order(1002, "C77", 450, 30))
deliver = DeliverOrder(orders, bus)

print("Order 1001 (on time):")
deliver.execute(1001, actual_minutes=33)
print("Order 1002 (Gold, 38 min late):")
deliver.execute(1002, actual_minutes=68)
```

```output
Order 1001 (on time):
  loyalty: +67 points for C42
  review: ask C42 about order 1001 in 30 min
Order 1002 (Gold, 38 min late):
  loyalty: +45 points for C77
  wallet: ₹200 credit to C77 (38 min late, sorry!)
  review: ask C77 about order 1002 in 30 min
```

12,000 manual spreadsheet lookups a month became zero. The rules live in one named class that the customer-experience team can read and sign off. Adding "notify the restaurant about lateness patterns" is one more handler, with no change to `Order`.

### Recap: DDD's tactical building blocks

| Block | One-line definition | FoodDash example |
|---|---|---|
| **Entity** | Identity + lifecycle | `Customer`, `Order` |
| **Value object** | Immutable, defined by its values | `Money`, `PhoneNumber` |
| **Aggregate** | Consistency boundary with a root | `GroupCart` + lines |
| **Domain event** | A past-tense business fact | `OrderDelivered` |
| **Domain service** | Business rule that isn't one entity's job | `LateDeliveryCompensation` |
| **Repository** | Collection-like access to aggregates | `OrderRepository` |

## 🌍 Where you've seen it

- **Django signals** (`post_save`) are a framework-level cousin of domain events, but they fire on *database* changes, not *business* facts. `OrderDelivered` tells you far more than "row updated".
- **Bank statements** are a list of domain events: *Credited*, *Debited*, *Interest added*.
- **Stripe and GitHub webhooks** (`invoice.paid`, `pull_request.merged`) are domain events published to the outside world.

## ⚠️ When NOT to use it

Don't raise events nobody listens to, and don't create domain services for logic that clearly belongs to one entity (that leads to an "anaemic" model where entities are just data bags). And remember, the in-process bus above loses events if the app crashes between the save and the publish. Day 32 shows the fix.

## 🧠 Quick check

Should the event be called `DeliverOrder` or `OrderDelivered`?

<details><summary>Show answer</summary>
<code>OrderDelivered</code>. Events are <strong>facts in the past tense</strong>: they've happened and can't be refused. <code>DeliverOrder</code> is a <strong>command</strong> (Day 19), a request that might be rejected. Mixing the two up leads to confusing designs where "events" get validated and refused.
</details>

## 🏋️ Try it yourself

Add a `RiderPayout` handler for `OrderDelivered`: ₹40 base, plus ₹10 for every km beyond 3. What extra field does the event need? Should the rider be penalised for lateness? (Hint: whose fault was it: kitchen or rider? You may need *two* timings in the event.)

> **Today's takeaway:** Aggregates announce business facts as past-tense events, domain services hold rules that don't belong to one entity, and repositories make storage feel like a collection. Together, they keep the core small while the system around it keeps growing.
