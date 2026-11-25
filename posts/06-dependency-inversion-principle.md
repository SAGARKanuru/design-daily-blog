---
title: D is for Dependency Inversion: Swap SMS for WhatsApp in One Line
summary: The order service created its own database and SMS client, so we couldn't test it or change vendors. Inverting the dependencies fixed both.
topic: SOLID
---

<p class="hook">QA's test suite sent ₹4,000 worth of real SMS messages last month. Growth wants to switch to WhatsApp. Both problems have the same cause, and one principle fixes both.</p>

## 📘 The theory

> **"A. High-level modules should not depend on low-level modules. Both should depend on abstractions.<br>B. Abstractions should not depend on details. Details should depend on abstractions."** — Robert C. Martin

**In plain words:** your business rules shouldn't know which database, SMS vendor or payment gateway you use. They should talk to an interface **they** define, and the vendor-specific code should implement that interface.

### Key ideas

- **High-level module:** business policy, such as "placing an order saves it and notifies the customer".
- **Low-level module:** a mechanism, such as MySQL, Twilio, an HTTP client or the file system.
- **The inversion:** normally, source-code dependencies follow the flow of control (business → database). DIP flips the *source-code* arrow: the database code depends on an interface owned by the business layer.
- **Ownership matters:** the interface lives *with the business code* and is phrased in business terms (`Notifier.send`), not vendor terms (`TwilioClient.messages.create`).
- **Composition root:** the one place, usually at startup, where concrete classes are chosen and plugged in.

### What it looks like

```text
  BEFORE (control and dependency point the same way)
     OrderService ──────────► TwilioSms
     OrderService ──────────► MySqlOrders

  AFTER (dependency inverted)
     OrderService ──► «Notifier»        ◄── TwilioSms, WhatsAppNotifier, FakeNotifier
     OrderService ──► «OrderRepository» ◄── MySqlOrders, InMemoryOrders
        (business layer owns both interfaces)
```

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| Fast, free tests using fakes | One more interface per dependency |
| Swap vendors with a one-line change | Wiring code in a composition root |
| Business logic outlives frameworks | Indirection when reading code ("which Notifier is this?") |

This principle is the foundation of Clean and Hexagonal Architecture later in the series, so let's get it right.

## 🍛 Real-time example: FoodDash

### The situation

Two requests land on the same day:

1. **Growth:** "WhatsApp messages get 3× the open rate of SMS. Switch for users who opted in."
2. **QA:** "Every test run of `OrderService` sends a real SMS. We got a bill for ₹4,000 last month."

Here's why both are hard:

```python
class MySqlOrders:
    def save(self, order):
        print("Connecting to MySQL at 10.0.3.7 ...")
        return 1001


class TwilioSms:
    def send(self, phone, message):
        print(f"Real SMS sent to {phone} (₹0.25 charged)")


class OrderService:
    def __init__(self):
        self.repo = MySqlOrders()        # hard-wired
        self.sms = TwilioSms()           # hard-wired

    def place(self, phone, total):
        order_id = self.repo.save({"phone": phone, "total": total})
        self.sms.send(phone, f"Order {order_id} placed")
        return order_id
```

`OrderService` holds the core business rules, and it depends directly on MySQL and Twilio. To test it you need both. To change vendor you have to edit it.

### Applying the theory

"Inversion" refers to the direction of the arrow. Before: `OrderService → TwilioSms`. After: `OrderService → Notifier ← TwilioSms`. The business layer **owns** the interface, and the infrastructure plugs into it.

### The fix

```python
from typing import Protocol


class Notifier(Protocol):                 # owned by the business layer
    def send(self, phone: str, message: str) -> None: ...


class OrderRepository(Protocol):          # owned by the business layer
    def save(self, order: dict) -> int: ...


class OrderService:
    def __init__(self, repo: OrderRepository, notifier: Notifier):
        self.repo = repo                  # handed in, not created here
        self.notifier = notifier

    def place(self, phone: str, total: float) -> int:
        order_id = self.repo.save({"phone": phone, "total": total})
        self.notifier.send(phone, f"Order {order_id} placed. Total ₹{total}")
        return order_id
```

The concrete "plugs" live at the edge of the system:

```python
class InMemoryOrders:
    def __init__(self):
        self.rows = []

    def save(self, order):
        self.rows.append(order)
        return 1000 + len(self.rows)


class SmsNotifier:
    def send(self, phone, message):
        print(f"[SMS → {phone}] {message}")


class WhatsAppNotifier:
    def send(self, phone, message):
        print(f"[WhatsApp → {phone}] {message}")
```

One place in the app, often called the **composition root**, decides which plug goes where. Switching vendors is a one-line change there:

```python
def build_order_service(user_prefers_whatsapp: bool) -> OrderService:
    notifier = WhatsAppNotifier() if user_prefers_whatsapp else SmsNotifier()
    return OrderService(InMemoryOrders(), notifier)


build_order_service(False).place("98450-00000", 672.0)
build_order_service(True).place("98450-00000", 229.0)
```

```output
[SMS → 98450-00000] Order 1001 placed. Total ₹672.0
[WhatsApp → 98450-00000] Order 1001 placed. Total ₹229.0
```

### And QA's bill drops to ₹0

```python
class FakeNotifier:
    def __init__(self):
        self.sent = []

    def send(self, phone, message):
        self.sent.append((phone, message))


fake = FakeNotifier()
OrderService(InMemoryOrders(), fake).place("90000-11111", 150.0)
assert fake.sent == [("90000-11111", "Order 1001 placed. Total ₹150.0")]
print("test passed, no SMS sent")
```

```output
test passed, no SMS sent
```

### Three terms people mix up

| Term | What it means |
|---|---|
| **Dependency Inversion** (principle) | Business code depends on interfaces it owns, not on concrete infrastructure |
| **Dependency Injection** (technique) | Pass dependencies in, usually through `__init__`, instead of creating them inside |
| **DI container** (tool) | A library that wires everything for you. Optional. In Python, a plain function like `build_order_service` is usually enough. |

## ⚠️ When NOT to use it

Not every dependency needs an interface. Depending directly on `datetime`, `json` or `dataclasses` is fine: they're stable and don't talk to the outside world. Invert the dependencies that are **volatile** or **slow**: databases, HTTP APIs, message queues, payment gateways, the clock in time-sensitive logic.

## SOLID, wrapped up

| Letter | One-line version | FoodDash pain it fixed |
|---|---|---|
| S | One reason to change | GST change broke payments |
| O | Extend, don't edit | Adding Wallet meant editing checkout |
| L | Subtypes keep parent's promises | Refund job crashed on COD |
| I | Small, client-shaped interfaces | Cloud kitchens stubbing `book_table` |
| D | Depend on abstractions you own | Can't test without sending real SMS |

## 🧠 Quick check

Someone puts the `Notifier` protocol inside `twilio_adapter.py`, and `OrderService` imports it from there. Is the dependency inverted?

<details><summary>Show answer</summary>
Not really. <code>OrderService</code> still imports from a Twilio module, so the arrow still points from business code to vendor code. Move <code>Notifier</code> next to <code>OrderService</code> (in the business package), and have <code>twilio_adapter.py</code> import <em>it</em>.
</details>

## 🏋️ Try it yourself

FoodDash's `is_restaurant_open()` calls `datetime.now()` directly, which makes "closes at 11 PM" impossible to test at 3 PM. Invert that dependency: introduce a `Clock` protocol, a real clock and a fake clock, and write a test for 10:59 PM vs 11:01 PM.

> **Today's takeaway:** Your business logic should define the interfaces it needs, and infrastructure should plug into them. That one move makes the code testable, swappable, and the foundation of Clean and Hexagonal Architecture later in this series.
