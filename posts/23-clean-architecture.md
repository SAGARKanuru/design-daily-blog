---
title: "Clean Architecture: Launching a WhatsApp Bot Without Copying Flask Views"
summary: FoodDash wants to take orders over WhatsApp, but all the order logic lives inside web controllers. Clean Architecture puts business rules at the centre, so any channel can use them.
topic: Clean Architecture
---

<p class="hook">"Can we take orders on WhatsApp by next month?" The honest answer was "only by copying 600 lines out of our Flask views". That's when the team realised their business logic belonged to the web framework, not to them.</p>

## 📘 The theory

> **"Source code dependencies must point only inward, toward higher-level policies."** — Robert C. Martin, *The Dependency Rule* (Clean Architecture, 2012)

**In plain words:** arrange the code in rings. Business rules sit in the middle, and frameworks, databases and user interfaces sit on the outside. Inner rings never import anything from outer rings, so you can replace the outside (Flask → FastAPI, MySQL → Postgres, web → WhatsApp) without touching the core.

### The four rings

```text
  ┌───────────────────────────────────────────────────────────────┐
  │ 4. Frameworks & Drivers   Flask, FastAPI, Postgres, WhatsApp API│
  │  ┌─────────────────────────────────────────────────────────┐  │
  │  │ 3. Interface Adapters   controllers, presenters, repos  │  │
  │  │  ┌───────────────────────────────────────────────────┐  │  │
  │  │  │ 2. Use Cases        PlaceOrder, CancelOrder         │  │  │
  │  │  │  ┌─────────────────────────────────────────────┐  │  │  │
  │  │  │  │ 1. Entities     Order, OrderLine, rules     │  │  │  │
  │  │  │  └─────────────────────────────────────────────┘  │  │  │
  │  │  └───────────────────────────────────────────────────┘  │  │
  │  └─────────────────────────────────────────────────────────┘  │
  └───────────────────────────────────────────────────────────────┘
          all source-code dependencies point INWARD  ──►  ●
```

| Ring | Contains | Knows about | FoodDash example |
|---|---|---|---|
| **1. Entities** | Core business rules that would exist even without software | Nothing else | "Minimum order is ₹99" |
| **2. Use cases** | Application-specific workflows, plus the **ports** (interfaces) they need | Entities | `PlaceOrder`: price items, validate, save |
| **3. Interface adapters** | Translate between the outside world and use cases | Use cases, entities | HTTP controller, WhatsApp parser, SQL repository |
| **4. Frameworks & drivers** | The tools themselves, and the wiring | Everything | Flask app, database driver, `main.py` |

### Key ideas

- **The Dependency Rule** is the whole architecture. Everything else is a consequence of it.
- **Crossing boundaries:** when a use case needs the database (an outer ring), it defines an interface it owns, and the outer ring implements it. That's Day 6's **Dependency Inversion**, applied to the whole application.
- **Plain data crosses boundaries:** use cases take and return simple data objects (`PlaceOrderInput`, `PlaceOrderOutput`), never HTTP requests or ORM rows.
- **"The database is a detail. The web is a detail."** They're delivery mechanisms, not the application.
- **Screaming architecture:** the top-level folders should "scream" what the system *does* (`ordering/`, `payouts/`), not which framework it uses (`views/`, `models/`).

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| New channels (WhatsApp, CLI, Alexa) reuse the same use cases | More layers, files and mapping code |
| Business rules testable in milliseconds, no DB or server | Data-mapping boilerplate between layers |
| Frameworks can be upgraded or replaced | Real overhead for small CRUD apps |

## 🍛 Real-time example: FoodDash

### The situation

Here's FoodDash's ordering endpoint, simplified. Notice where the business rules live:

```python
def flask_place_order_view(request_json, db):
    items = request_json["items"]
    total = sum(db["menu"][dish] * qty for dish, qty in items.items())
    if total < 99:                                            # business rule...
        return {"error": "Minimum order is ₹99"}, 422          # ...tangled with HTTP
    db["orders"].append({"customer": request_json["customer"], "total": total})
    return {"orderId": 1000 + len(db["orders"]), "total": total}, 201
```

The minimum-order rule, the pricing and the saving are all mixed in with HTTP status codes and request parsing. A WhatsApp bot can't call this without faking an HTTP request. So people copy it, and now the ₹99 rule lives in two places (Day 7, DRY).

### Applying the theory

We split the same logic into the four rings. Read it from the inside out:

```python
from dataclasses import dataclass
from typing import Protocol


# ═══ Ring 1 · Entities: pure business rules, import nothing ═══
@dataclass
class OrderLine:
    dish: str
    price: int
    qty: int


@dataclass
class Order:
    customer_id: str
    lines: list[OrderLine]
    id: int | None = None
    MIN_TOTAL = 99

    def total(self) -> int:
        return sum(line.price * line.qty for line in self.lines)

    def validate(self) -> None:
        if not self.lines:
            raise ValueError("Order has no items")
        if self.total() < self.MIN_TOTAL:
            raise ValueError(f"Minimum order is ₹{self.MIN_TOTAL}")


# ═══ Ring 2 · Use cases + the ports they own ═══
@dataclass(frozen=True)
class PlaceOrderInput:
    customer_id: str
    items: dict[str, int]


@dataclass(frozen=True)
class PlaceOrderOutput:
    order_id: int
    total: int


class OrderStore(Protocol):
    def add(self, order: Order) -> int: ...


class Menu(Protocol):
    def price_of(self, dish: str) -> int: ...


class PlaceOrder:
    def __init__(self, orders: OrderStore, menu: Menu):
        self.orders, self.menu = orders, menu

    def execute(self, data: PlaceOrderInput) -> PlaceOrderOutput:
        lines = [OrderLine(dish, self.menu.price_of(dish), qty) for dish, qty in data.items.items()]
        order = Order(data.customer_id, lines)
        order.validate()
        order_id = self.orders.add(order)
        return PlaceOrderOutput(order_id, order.total())
```

Nothing above this line mentions HTTP, JSON, WhatsApp, Flask or SQL. Now the outer rings:

```python
# ═══ Ring 3 · Interface adapters ═══
class InMemoryOrderStore:                                 # driven: implements a port
    def __init__(self):
        self.rows: dict[int, Order] = {}

    def add(self, order):
        order.id = 1001 + len(self.rows)
        self.rows[order.id] = order
        return order.id


class DictMenu:
    def __init__(self, prices: dict[str, int]):
        self.prices = prices

    def price_of(self, dish):
        if dish not in self.prices:
            raise ValueError(f"{dish!r} is not on the menu")
        return self.prices[dish]


def http_controller(body: dict, use_case: PlaceOrder) -> tuple[int, dict]:
    try:
        out = use_case.execute(PlaceOrderInput(body["customer"], body["items"]))
        return 201, {"orderId": out.order_id, "total": f"₹{out.total}"}
    except ValueError as e:
        return 422, {"error": str(e)}


def whatsapp_controller(text: str, customer_id: str, use_case: PlaceOrder) -> str:
    items = {}
    for part in text.split(","):                          # e.g. "2 idli, 1 vada"
        qty, dish = part.strip().split(" ", 1)
        items[dish.title()] = int(qty)
    try:
        out = use_case.execute(PlaceOrderInput(customer_id, items))
        return f"✅ Order #{out.order_id} confirmed. Total ₹{out.total}"
    except ValueError as e:
        return f"❌ {e}"


# ═══ Ring 4 · Frameworks & drivers: the wiring (main.py) ═══
place_order = PlaceOrder(InMemoryOrderStore(), DictMenu({"Idli": 60, "Vada": 50, "Masala Dosa": 90}))

print(http_controller({"customer": "C42", "items": {"Masala Dosa": 2, "Vada": 1}}, place_order))
print(http_controller({"customer": "C42", "items": {"Vada": 1}}, place_order))
print(whatsapp_controller("2 idli, 1 vada", "C77", place_order))
print(whatsapp_controller("1 pizza", "C77", place_order))
```

```output
(201, {'orderId': 1001, 'total': '₹230'})
(422, {'error': 'Minimum order is ₹99'})
✅ Order #1002 confirmed. Total ₹170
❌ 'Pizza' is not on the menu
```

Two channels share **one** use case and **one** copy of the ₹99 rule. The WhatsApp bot shipped in a week, as a 15-line adapter.

### How it looks on disk

```text
fooddash/
├── ordering/                    ← "screams" what the system does
│   ├── domain/order.py          ← Ring 1: Order, OrderLine
│   ├── application/
│   │   ├── place_order.py       ← Ring 2: the PlaceOrder use case
│   │   └── ports.py             ← Ring 2: OrderStore, Menu protocols
│   └── adapters/
│       ├── http_api.py          ← Ring 3: controllers
│       ├── whatsapp_bot.py
│       └── postgres_orders.py   ← Ring 3: implements OrderStore
└── main.py                      ← Ring 4: wires it all together
```

A quick rule you can check in code review: **nothing in `domain/` or `application/` may import from `adapters/` or a framework.** Tools like `import-linter` can enforce it automatically in CI.

## 🌍 Where you've seen it

- **Mobile apps** that share one "core" module across iOS, Android and web.
- **Banking systems** whose core rules have outlived three generations of UI technology.
- Any project where you could swap the database for tests: that was the Dependency Rule at work.

## ⚠️ When NOT to use it

A small CRUD admin panel with no real business rules doesn't need four rings. Django or Rails conventions will get you there faster. Clean Architecture pays off when the **business rules are valuable and long-lived**, and you expect **more than one delivery channel** or a framework change during the system's life.

## 🧠 Quick check

The `PlaceOrder` use case raises `ValueError`, and the HTTP controller turns it into a `422`. Why shouldn't the use case return the `422` itself?

<details><summary>Show answer</summary>
Because HTTP status codes belong to the web, an outer ring. If the use case returned <code>422</code>, the WhatsApp bot (which has no status codes) would have to understand HTTP, and the inner ring would depend on the outer one, breaking the Dependency Rule. Each adapter translates the same business error into its own channel's language.
</details>

## 🏋️ Try it yourself

Add a **CLI adapter** for the support team: `python main.py order C42 "Idli=2,Vada=1"`. It should print a receipt. Count how many lines of the use case or entities you had to change. The target is zero.

> **Today's takeaway:** Put business rules in the centre and frameworks on the outside, with every dependency pointing inward. Then a new channel or a new database is just one more adapter.
