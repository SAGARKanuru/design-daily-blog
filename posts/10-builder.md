---
title: "Builder: Orders With Tips, Coupons, Notes and Schedules"
summary: An order now has nine fields and several rules about how they combine. The Builder pattern assembles it step by step and refuses invalid combinations.
topic: Design Patterns
---

<p class="hook"><code>OrderRequest("C42", "R7", items, "cod", None, 30, "", "13:00", True)</code>. Quick: what does the <code>True</code> mean? And why did this order break two business rules without anyone noticing?</p>

## 📘 The theory

> **"Separate the construction of a complex object from its representation so that the same construction process can create different representations."** — GoF

**In plain words:** when an object has lots of optional parts and rules about how they fit together, build it step by step through readable method calls, then validate everything once in a final `build()`.

### Key ideas

- **Builder:** an object that collects the parts (`add_item`, `with_tip`, `deliver_at`, ...).
- **Product:** the finished object. It's often **immutable**, so it can never be half-built or edited into an invalid state.
- **`build()`:** the single checkpoint where cross-field rules are enforced ("scheduled orders must be prepaid").
- **Fluent interface:** each step returns `self`, so calls can be chained and read like a sentence.
- **Director** (optional in GoF): an object that knows a standard sequence of steps, e.g. "build a reorder of last Friday's dinner".
- **The problem it solves** is called the *telescoping constructor*: a constructor with so many positional parameters that call sites become unreadable and mistakes slip through.

### Structure

```text
  client ──► OrderBuilder ──add_item()──► collects parts
                          ──pay_with()──►
                          ──with_tip()──►
                          ──build()────► validate all rules ──► Order (frozen) ✅
                                                          └──► ValueError ❌
```

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| Readable, self-documenting creation code | An extra class that mirrors the product's fields |
| Invalid objects can't exist | Overkill when keyword arguments would do (they often do in Python) |
| Immutability without giant constructors | |

Let's build an order.

## 🍛 Real-time example: FoodDash

### The situation

An order request used to be "customer, restaurant, items, payment". Now the app also supports a coupon, a rider tip, delivery instructions, scheduled delivery and contactless drop-off. Some of these clash with each other:

- Scheduled orders must be **prepaid** (no COD), because restaurants were cooking for no-shows.
- Contactless delivery needs **online payment**, because the rider can't collect cash without contact.

Here's how the mobile API team was creating orders:

```python
class OrderRequest:
    def __init__(self, customer_id, restaurant_id, items, payment,
                 coupon=None, tip=0, instructions="", scheduled_for=None, contactless=False):
        self.__dict__.update(locals())


req = OrderRequest("C42", "R7", [("Thali", 1)], "cod", None, 30, "", "13:00", True)
print(req.payment, req.scheduled_for, req.contactless)
```

```output
cod 13:00 True
```

Quick: what's the `None` in the middle? What's the `True` at the end? And this "valid" object is a scheduled, contactless, **cash** order, which breaks both rules. Nothing stopped it.

### Applying the theory

```python
from dataclasses import dataclass
from datetime import time


@dataclass(frozen=True)          # immutable once built
class Order:
    customer_id: str
    restaurant_id: str
    items: tuple
    payment: str
    coupon: str | None = None
    tip: int = 0
    instructions: str = ""
    scheduled_for: time | None = None
    contactless: bool = False


class OrderBuilder:
    def __init__(self, customer_id: str, restaurant_id: str):
        self._d = {"customer_id": customer_id, "restaurant_id": restaurant_id, "items": []}

    def add_item(self, name: str, qty: int = 1) -> "OrderBuilder":
        self._d["items"].append((name, qty))
        return self

    def pay_with(self, method: str) -> "OrderBuilder":
        self._d["payment"] = method
        return self

    def with_coupon(self, code: str) -> "OrderBuilder":
        self._d["coupon"] = code.upper()
        return self

    def with_tip(self, rupees: int) -> "OrderBuilder":
        self._d["tip"] = rupees
        return self

    def note(self, text: str) -> "OrderBuilder":
        self._d["instructions"] = text.strip()
        return self

    def deliver_at(self, when: time) -> "OrderBuilder":
        self._d["scheduled_for"] = when
        return self

    def contactless(self) -> "OrderBuilder":
        self._d["contactless"] = True
        return self

    def build(self) -> Order:
        d, errors = self._d, []
        if not d["items"]:
            errors.append("add at least one item")
        if "payment" not in d:
            errors.append("choose a payment method")
        if d.get("scheduled_for") and d.get("payment") == "cod":
            errors.append("scheduled orders must be prepaid")
        if d.get("contactless") and d.get("payment") == "cod":
            errors.append("contactless delivery needs online payment")
        if errors:
            raise ValueError("; ".join(errors))
        return Order(**{**d, "items": tuple(d["items"])})
```

Each line of calling code now says what it does:

```python
order = (
    OrderBuilder("C42", "R7")
    .add_item("Ghee Roast Dosa", 2)
    .add_item("Filter Coffee")
    .pay_with("upi")
    .with_tip(30)
    .contactless()
    .note("  Leave at the security desk ")
    .build()
)
print(order.items)
print(order.tip, order.contactless, repr(order.instructions))

try:
    (OrderBuilder("C42", "R7").add_item("Thali")
        .pay_with("cod").deliver_at(time(13, 0)).contactless().build())
except ValueError as e:
    print("Rejected:", e)
```

```output
(('Ghee Roast Dosa', 2), ('Filter Coffee', 1))
30 True 'Leave at the security desk'
Rejected: scheduled orders must be prepaid; contactless delivery needs online payment
```

The invalid order can't be created, and the error lists **every** problem at once, which the app can show to the user directly.

### Do you even need a Builder in Python?

Often you don't. Python's **keyword arguments** plus a `@dataclass` already fix the readability problem:

```python
o = Order("C42", "R7", (("Thali", 1),), payment="upi", tip=30, contactless=True)
print(o.tip)
```

```output
30
```

Reach for a Builder when at least one of these is true:

1. **Cross-field rules** must be checked before the object exists (like the ones above).
2. The object is **assembled over time**, for example as a user moves through checkout screens.
3. You want the finished object to be **immutable**, but building it takes many steps.

## 🌍 Where you've seen it

- **SQLAlchemy:** `select(Order).where(Order.total > 500).order_by(Order.created_at).limit(10)`
- **Django QuerySets:** `.filter().exclude().order_by()` builds a query and runs it only at the end.
- `argparse.ArgumentParser`: add arguments one by one, then `parse_args()` "builds" the result.

## 🧠 Quick check

Why does `build()` collect **all** errors before raising, instead of raising on the first one?

<details><summary>Show answer</summary>
Because the errors go straight to a human in the checkout screen. "Scheduled orders must be prepaid; contactless delivery needs online payment" lets the customer fix everything in one go, instead of finding the problems one at a time.
</details>

## 🏋️ Try it yourself

Add a **Director**: a `reorder(previous_order)` function that uses `OrderBuilder` to repeat a past order, keeping the items and payment but dropping the coupon (coupons are one-time) and the scheduled time.

> **Today's takeaway:** When an object has many optional parts *and* rules about how they combine, build it step by step and validate everything once in `build()`. For simple cases, keyword arguments are your builder.
