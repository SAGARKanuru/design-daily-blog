---
title: "Clean Architecture in Practice: Swapping the Database and Testing in Milliseconds"
summary: We move FoodDash from in-memory storage to a real SQL database without touching a single business rule, and add presenters so the web and mobile apps each get the format they want.
topic: Clean Architecture
---

<p class="hook">The test suite took 11 minutes because every test started a database. After this refactor, the business-rule tests run in 40 milliseconds, and the real database still works.</p>

## 📘 The theory

Yesterday we drew the rings. Today is about the three places where teams usually get Clean Architecture wrong in real projects: **boundaries**, **presenters** and **tests**.

### 1. Boundaries are crossed with plain data

> **"Typically the data that crosses the boundaries consists of simple data structures... We don't want to cheat and pass Entity objects or database rows."** — Robert C. Martin

- **Input DTO** (data transfer object): what a use case needs (`PlaceOrderInput`).
- **Output DTO:** what it produces (`PlaceOrderOutput`).
- **Never pass** framework objects inward (a Flask `request`, a Django `QuerySet`, an ORM row). Once they cross the boundary, the inner ring depends on the framework.

### 2. Presenters format output for each channel

The use case returns **business facts** (`total = 230`). A **presenter** in the adapter ring turns those facts into what one particular client needs: `"₹230"` for the web, `23000` paise for the mobile app, a sentence for WhatsApp. The formatting rules live at the edge, one per channel.

### 3. Tests follow the rings

```text
   Few, slow       ▲   End-to-end      real HTTP + real DB           (minutes)
                   │   Adapter tests   does SqlOrderStore really save? (seconds)
   Many, fast      │   Use-case tests  PlaceOrder with in-memory fakes (milliseconds)
                   │   Entity tests    Order.validate()                (microseconds)
```

Most of your tests should be at the bottom of this pyramid: business rules tested with fakes, no I/O. Only a few tests need to check that the real adapters work.

### Common mistakes

| Mistake | Why it hurts |
|---|---|
| Entities inherit from the ORM's `Model` class | Ring 1 now depends on the database library |
| Use cases return `JsonResponse` | Ring 2 now depends on the web framework |
| One giant `services.py` that does everything | The rings exist on paper but not in code |
| Mapping every field through 4 identical DTOs | Ceremony with no benefit; reuse a DTO when the shapes really are the same |

## 🍛 Real-time example: FoodDash

### The situation

The platform team says: *"Time to move orders out of memory and into a real SQL database."* In the old codebase that would have meant editing every view. Here, it's one new adapter.

### Applying the theory

The inner rings (entities and use case) from yesterday, unchanged:

```python
from dataclasses import dataclass
from typing import Protocol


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
        if self.total() < self.MIN_TOTAL:
            raise ValueError(f"Minimum order is ₹{self.MIN_TOTAL}")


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
        lines = [OrderLine(d, self.menu.price_of(d), q) for d, q in data.items.items()]
        order = Order(data.customer_id, lines)
        order.validate()
        return PlaceOrderOutput(self.orders.add(order), order.total())
```

### Step 1: a real SQL adapter (Ring 3)

Python ships with `sqlite3`, so this is a real database. The adapter is the **only** code that knows about SQL:

```python
import sqlite3


class SqlOrderStore:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY, customer_id TEXT NOT NULL, total INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS order_lines (
                order_id INTEGER, dish TEXT, price INTEGER, qty INTEGER);
        """)

    def add(self, order: Order) -> int:
        with self.conn:                                   # one transaction
            cur = self.conn.execute(
                "INSERT INTO orders (id, customer_id, total) "
                "VALUES ((SELECT COALESCE(MAX(id), 1000) + 1 FROM orders), ?, ?)",
                (order.customer_id, order.total()))
            order.id = cur.lastrowid
            self.conn.executemany(
                "INSERT INTO order_lines VALUES (?, ?, ?, ?)",
                [(order.id, l.dish, l.price, l.qty) for l in order.lines])
        return order.id


class DictMenu:
    def __init__(self, prices):
        self.prices = prices

    def price_of(self, dish):
        return self.prices[dish]
```

### Step 2: one presenter per channel (Ring 3)

```python
def web_presenter(out: PlaceOrderOutput) -> dict:
    return {"orderId": out.order_id, "total": f"₹{out.total:,}"}


def mobile_presenter(out: PlaceOrderOutput) -> dict:
    return {"order_id": out.order_id, "total_paise": out.total * 100}   # the app wants integers
```

### Step 3: wire it up (Ring 4)

```python
conn = sqlite3.connect(":memory:")       # in production: a file path or Postgres
place_order = PlaceOrder(SqlOrderStore(conn), DictMenu({"Idli": 60, "Thali": 250, "Lassi": 80}))

out = place_order.execute(PlaceOrderInput("C42", {"Thali": 4, "Lassi": 4}))
print(web_presenter(out))
print(mobile_presenter(out))
print(conn.execute("SELECT id, customer_id, total FROM orders").fetchall())
print(conn.execute("SELECT dish, qty FROM order_lines").fetchall())
```

```output
{'orderId': 1001, 'total': '₹1,320'}
{'order_id': 1001, 'total_paise': 132000}
[(1001, 'C42', 1320)]
[('Thali', 4), ('Lassi', 4)]
```

`PlaceOrder` and `Order` didn't change at all, and neither did the ₹99 rule.

### Step 4: the fast tests

Business rules are tested with fakes, so there's no database and no server:

```python
import time


class FakeOrderStore:
    def __init__(self):
        self.saved = []

    def add(self, order):
        self.saved.append(order)
        return len(self.saved)


def test_rejects_orders_below_minimum():
    store = FakeOrderStore()
    use_case = PlaceOrder(store, DictMenu({"Vada": 50}))
    try:
        use_case.execute(PlaceOrderInput("C42", {"Vada": 1}))
        assert False, "should have raised"
    except ValueError as e:
        assert "Minimum order" in str(e)
    assert store.saved == []                               # nothing was saved


def test_totals_every_line():
    out = PlaceOrder(FakeOrderStore(), DictMenu({"Idli": 60, "Vada": 50})).execute(
        PlaceOrderInput("C42", {"Idli": 2, "Vada": 1}))
    assert out.total == 170


start = time.perf_counter()
for _ in range(1000):
    test_rejects_orders_below_minimum()
    test_totals_every_line()
elapsed_ms = (time.perf_counter() - start) * 1000
print("2,000 business-rule tests passed in under a second:", elapsed_ms < 1000)
```

```output
2,000 business-rule tests passed in under a second: True
```

And **one** adapter test (above, in Step 3) proves the SQL adapter really works. That's the pyramid: lots of fast tests at the centre, a few slow ones at the edges.

## 🌍 Where you've seen it

- **Django REST Framework serializers** play the presenter role: the same model rendered differently per API version.
- **The repository pattern** in almost every mature backend codebase is an adapter that sits on a Clean Architecture boundary.
- **Test pyramids** in testing books: the same shape for the same reason.

## ⚠️ When NOT to use it

Don't build separate presenters while there's only one client. Return a dict from the controller. Don't write SQL adapters "in case we change database" if you never will. The point is that the **business rules don't depend on these details**, not that every detail is abstracted away.

## 🧠 Quick check

A teammate's `Order` entity has a method `to_json()`, because "it's convenient". Is that a problem?

<details><summary>Show answer</summary>
Mildly. JSON is a delivery format, which belongs in an outer ring. Today it's harmless. But then the mobile app wants paise and the web app wants "₹1,320", and <code>to_json()</code> grows flags like <code>for_mobile=True</code>. Putting formatting in presenters keeps the entity about business rules only.
</details>

## 🏋️ Try it yourself

Write a `whatsapp_presenter` that returns *"Your order #1001 for ₹1,320 is confirmed 🎉 4 × Thali, 4 × Lassi"*. What extra data does it need, and should the use case's `PlaceOrderOutput` grow to include it?

> **Today's takeaway:** Pass plain data across boundaries, format it in presenters at the edge, and test business rules with fakes. The database becomes a plug-in, and most of your test suite runs in milliseconds.
