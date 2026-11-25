---
title: "Hexagonal Architecture: The Restaurant Tablet, the POS and the Test, All Driving One Core"
summary: Restaurants accept orders from FoodDash's tablet app or straight from their own POS system. Ports and Adapters lets both drive the same core, which reaches the outside world only through ports.
topic: Hexagonal Architecture
---

<p class="hook">Big restaurant chains refused to use FoodDash's tablet. "Our kitchen runs on our own POS system. Send orders there." Supporting a second way to accept orders took one adapter, because the core didn't know the tablet existed.</p>

## 📘 The theory

> **"Allow an application to equally be driven by users, programs, automated test or batch scripts, and to be developed and tested in isolation from its eventual run-time devices and databases."** — Alistair Cockburn, *Hexagonal Architecture* (2005)

**In plain words:** put the application in the middle. Everything that talks to it, or that it talks to, connects through a **port** (an interface the application defines), using an **adapter** (a translator for one particular technology).

### Key ideas

- **The application core:** business logic, with no knowledge of the technologies around it.
- **Ports:** the application's own interfaces, in its own language. There are two kinds:
  - **Driving (primary) ports:** how the outside world *uses* the app. For example, `accept_order(order_id, prep_minutes)`.
  - **Driven (secondary) ports:** what the app *needs* from the outside world. For example, `OrderRepository`, `RiderDispatch`, `CustomerNotifier`.
- **Adapters:** one per technology, on the outside.
  - **Driving adapters** call the core: a REST controller, a message-queue consumer, a CLI, **a test**.
  - **Driven adapters** are called by the core: Postgres, an SMS gateway, a rider-dispatch API, **an in-memory fake**.
- **Why a hexagon?** No reason except that it leaves room to draw several ports. The number six doesn't mean anything. Cockburn's later name for it, **"Ports and Adapters"**, describes it better.
- **Symmetry:** there's no "top" (UI) or "bottom" (database). Everything outside is just *something that plugs into a port*. This is the key insight: a **test is just another driving adapter**.

### Structure

```text
        DRIVING SIDE (they call us)                    DRIVEN SIDE (we call them)

   Tablet REST API ──┐                              ┌──► OrderRepository ◄── Postgres / InMemory
                     │      ┌──────────────────┐    │
   POS queue consumer┼────► │  ⬡ APPLICATION   │ ───┼──► RiderDispatch   ◄── Dispatch API / Fake
                     │ port │  accept_order()  │port│
   Automated test ───┘      └──────────────────┘    └──► CustomerNotifier ◄── SMS / WhatsApp / Fake
```

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| Any number of entry points (UI, API, queue, cron, tests) | Port interfaces to design and maintain |
| The whole app runs in tests with fakes on every port | Adapter code for every technology |
| Technology choices can be delayed or changed | Can feel heavy for simple apps |

## 🍛 Real-time example: FoodDash

### The situation

When a restaurant accepts an order, three things must happen: the order is marked `ACCEPTED` with a ready time, a rider is booked to arrive when the food is ready, and the customer gets an ETA. Today that logic lives inside the tablet app's API handler. The POS integration needs exactly the same behaviour.

### Applying the theory

**The core and its ports.** Notice there's no HTTP, JSON or SQL anywhere in this block:

```python
from dataclasses import dataclass
from typing import Protocol


@dataclass
class KitchenOrder:
    id: int
    customer_phone: str
    status: str = "PLACED"
    ready_in_min: int | None = None


# ── Driven ports: what the core needs from the outside world ──
class OrderRepository(Protocol):
    def get(self, order_id: int) -> KitchenOrder: ...
    def save(self, order: KitchenOrder) -> None: ...


class RiderDispatch(Protocol):
    def book_pickup(self, order_id: int, in_minutes: int) -> str: ...


class CustomerNotifier(Protocol):
    def notify(self, phone: str, message: str) -> None: ...


# ── The application core, exposing a driving port ──
class RestaurantOrders:
    RIDER_TRAVEL_MIN = 5

    def __init__(self, repo: OrderRepository, dispatch: RiderDispatch, notifier: CustomerNotifier):
        self.repo, self.dispatch, self.notifier = repo, dispatch, notifier

    def accept_order(self, order_id: int, prep_minutes: int) -> str:     # ← driving port
        order = self.repo.get(order_id)
        if order.status != "PLACED":
            raise ValueError(f"Order {order_id} is already {order.status}")
        if not 5 <= prep_minutes <= 90:
            raise ValueError("Prep time must be between 5 and 90 minutes")

        order.status, order.ready_in_min = "ACCEPTED", prep_minutes
        self.repo.save(order)
        rider = self.dispatch.book_pickup(order_id, in_minutes=prep_minutes)
        eta = prep_minutes + self.RIDER_TRAVEL_MIN + 15
        self.notifier.notify(order.customer_phone, f"Accepted! Arriving in about {eta} min")
        return rider
```

**Driven adapters** (in-memory stand-ins here, real ones in production):

```python
class InMemoryOrders:
    def __init__(self, *orders: KitchenOrder):
        self.rows = {o.id: o for o in orders}

    def get(self, order_id):
        return self.rows[order_id]

    def save(self, order):
        self.rows[order.id] = order


class FakeDispatch:
    def book_pickup(self, order_id, in_minutes):
        return f"rider Imran booked to arrive in {in_minutes} min"


class ConsoleSms:
    def notify(self, phone, message):
        print(f"  [SMS {phone}] {message}")
```

**Driving adapters.** Two completely different technologies drive the same port:

```python
import json


def tablet_api(request: dict, app: RestaurantOrders) -> tuple[int, dict]:
    """REST: POST /orders/{id}/accept  {"prepMinutes": 20}"""
    try:
        rider = app.accept_order(request["path_id"], request["body"]["prepMinutes"])
        return 200, {"ok": True, "rider": rider}
    except ValueError as e:
        return 409, {"ok": False, "error": str(e)}


def pos_queue_consumer(raw_messages: list[str], app: RestaurantOrders) -> None:
    """Chain restaurants' POS publishes {"type": "KOT_ACK", "ref": 1002, "eta": "00:25"}."""
    for raw in raw_messages:
        msg = json.loads(raw)
        if msg["type"] != "KOT_ACK":
            continue
        hours, minutes = map(int, msg["eta"].split(":"))
        try:
            print("  POS:", app.accept_order(msg["ref"], hours * 60 + minutes))
        except ValueError as e:
            print("  POS message rejected:", e)
```

Wire it once, and drive it from both sides:

```python
app = RestaurantOrders(
    InMemoryOrders(KitchenOrder(1001, "98450-00000"), KitchenOrder(1002, "90000-11111")),
    FakeDispatch(),
    ConsoleSms(),
)

print("Tablet:")
print(" ", tablet_api({"path_id": 1001, "body": {"prepMinutes": 20}}, app))
print(" ", tablet_api({"path_id": 1001, "body": {"prepMinutes": 20}}, app))    # double tap

print("POS:")
pos_queue_consumer([
    '{"type": "KOT_ACK", "ref": 1002, "eta": "00:25"}',
    '{"type": "HEARTBEAT"}',
], app)
```

```output
Tablet:
  [SMS 98450-00000] Accepted! Arriving in about 40 min
  (200, {'ok': True, 'rider': 'rider Imran booked to arrive in 20 min'})
  (409, {'ok': False, 'error': 'Order 1001 is already ACCEPTED'})
POS:
  [SMS 90000-11111] Accepted! Arriving in about 45 min
  POS: rider Imran booked to arrive in 25 min
```

The "already accepted" rule protected both the tablet's double tap and any duplicate POS message, because **it lives in the core**, not in either adapter.

## 🌍 Where you've seen it

- **Your laptop:** the USB-C port is defined by the laptop. The charger, monitor and keyboard are adapters made by other companies.
- **Microservices** that accept both REST calls and Kafka messages for the same operation.
- **Netflix, Spotify and many fintechs** have written publicly about using Ports and Adapters in their services.

## ⚠️ When NOT to use it

If an app has one entry point and one database and no complex rules (an internal admin form, say), ports for everything are pure overhead. Use it when you have **several ways in or out** or **valuable business logic** you want to test in isolation.

## 🧠 Quick check

Is a **pytest test** a driving adapter or a driven adapter?

<details><summary>Show answer</summary>
A <strong>driving</strong> adapter: it calls the application through its driving port (<code>accept_order</code>), exactly like the tablet API does. The <em>fakes</em> it plugs in (<code>InMemoryOrders</code>, <code>FakeDispatch</code>) are <strong>driven</strong> adapters. That's Cockburn's point: tests aren't special, they're just another thing plugged into the ports.
</details>

## 🏋️ Try it yourself

Add a third driving adapter: an **IVR phone call** where the restaurant presses digits ("1" + "2" + "0" = accept with 20 minutes prep). Then add a driven adapter `WhatsAppNotifier` and switch the core to use it, without changing `RestaurantOrders`.

> **Today's takeaway:** Put the application in the middle and connect everything through ports it owns: driving ports for whoever calls in, driven ports for whatever it calls out to. Your tests become just another adapter.
