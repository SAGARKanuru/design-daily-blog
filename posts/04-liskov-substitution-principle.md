---
title: L is for Liskov Substitution: The 2 AM Refund Job That Crashed
summary: A restaurant closed early, the bulk-refund job crashed halfway, and 40 customers never got their money back. The cause was a subclass that broke its parent's promise.
topic: SOLID
---

<p class="hook">A restaurant ran out of gas at 9:40 PM. The refund job crashed on order #21 of 60, and 40 customers waited all weekend for their money. The cause was one subclass that broke a promise.</p>

## 📘 The theory

> **"If S is a subtype of T, then objects of type T may be replaced with objects of type S without altering any of the desirable properties of the program."** — Barbara Liskov & Jeannette Wing, 1994

**In plain words:** anywhere your code uses a parent type, any child type must work too, with no surprises and no special cases.

### Key ideas

Inheritance is a **contract**, not just code reuse. A subtype must honour the parent's contract:

| Rule | Meaning | Example of breaking it |
|---|---|---|
| **Preconditions can't be strengthened** | A child can't demand more from inputs | Parent accepts any amount; child rejects amounts over ₹500 |
| **Postconditions can't be weakened** | A child can't promise less in its output | Parent returns a receipt; child returns `None` |
| **Invariants must be preserved** | Whatever is always true for the parent stays true | Setting a rectangle's width changes a square's height |
| **No new exceptions** | A child can't throw errors callers weren't told about | `raise NotImplementedError` in an override |

- **"Is-a" in real life doesn't guarantee "is substitutable" in code.** A square *is a* rectangle in maths, but a `Square` class can't replace a `Rectangle` class whose width and height change independently.
- **Symptom:** callers fill up with `if isinstance(x, SomeSubclass):` checks.

### What it looks like

```text
  refund_all(methods: list[PaymentMethod])     ← written against the contract
          │
          ├── Upi.refund()       ✅ keeps the promise
          ├── Card.refund()      ✅ keeps the promise
          └── COD.refund()       💥 raises: breaks the promise, so the loop dies
```

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| Polymorphism you can trust: loops over subtypes just work | You must think carefully about what the base class promises |
| No `isinstance` special cases in callers | Sometimes you have to redesign the hierarchy instead of adding a quick subclass |

Here's the incident, and the fix.

## 🍛 Real-time example: FoodDash

### The situation

Friday, 9:40 PM. A restaurant's gas cylinder runs out, and it cancels all 60 pending orders. FoodDash runs a job that refunds every one of them.

The job crashed on order #21. Orders #22 to #60 were never refunded. Support spent Saturday answering angry calls.

Here's the code:

```python
class PaymentMethod:
    def charge(self, amount): ...
    def refund(self, amount): ...


class Upi(PaymentMethod):
    def charge(self, amount):
        return f"UPI charged ₹{amount}"

    def refund(self, amount):
        return f"UPI refund of ₹{amount} initiated"


class CashOnDelivery(PaymentMethod):
    def charge(self, amount):
        return f"Collect ₹{amount} at the door"

    def refund(self, amount):
        raise NotImplementedError("Cannot refund cash")


def refund_all(orders):
    for order_id, method, amount in orders:
        print(order_id, method.refund(amount))


orders = [(1001, Upi(), 672.0), (1002, CashOnDelivery(), 229.0), (1003, Upi(), 410.0)]
try:
    refund_all(orders)
except NotImplementedError as e:
    print("Job crashed:", e)
```

```output
1001 UPI refund of ₹672.0 initiated
Job crashed: Cannot refund cash
```

Order 1003 never got its refund.

### Applying the theory

`refund_all` was written against `PaymentMethod`, whose promise is "you can refund me". `CashOnDelivery` *inherits* that promise and then breaks it. It looks like a `PaymentMethod`, but it doesn't **behave** like one.

A subtype breaks LSP when it:

- **raises new exceptions** the caller wasn't told about (what happened here)
- **demands more** from its inputs than the parent does (e.g. "only amounts under ₹500")
- **delivers less** than the parent promised (e.g. returns `None` where the parent returns a receipt)

The tell-tale sign is callers starting to write `if isinstance(method, CashOnDelivery): skip`. Every one of those checks is a bug waiting to happen when the next subtype arrives.

### The fix: make the promise something every subtype can keep

The real business goal of a cancellation isn't "refund". It's **"the customer ends up owing nothing and is owed nothing."** Every payment method can keep that promise:

```python
from abc import ABC, abstractmethod


class PaymentMethod(ABC):
    @abstractmethod
    def charge(self, amount: float) -> str: ...

    @abstractmethod
    def settle_cancellation(self, amount: float) -> str:
        """Leave the customer owing nothing and owed nothing. Never raises."""


class Upi(PaymentMethod):
    def charge(self, amount):
        return f"UPI charged ₹{amount}"

    def settle_cancellation(self, amount):
        return f"UPI refund of ₹{amount} initiated"


class CashOnDelivery(PaymentMethod):
    def charge(self, amount):
        return f"Collect ₹{amount} at the door"

    def settle_cancellation(self, amount):
        return f"Rider told not to collect ₹{amount}"


def cancel_all(orders):
    for order_id, method, amount in orders:
        print(order_id, method.settle_cancellation(amount))


cancel_all([(1001, Upi(), 672.0), (1002, CashOnDelivery(), 229.0), (1003, Upi(), 410.0)])
```

```output
1001 UPI refund of ₹672.0 initiated
1002 Rider told not to collect ₹229.0
1003 UPI refund of ₹410.0 initiated
```

Any subtype can now stand in for `PaymentMethod`, and `cancel_all` has no special cases.

The other valid fix is to **not promise refunds at all** in the base class, and to put `refund()` on a separate `Refundable` interface that only some methods implement. That's tomorrow's principle.

### The famous example

You may have seen "is a `Square` a `Rectangle`?". Maths says yes. Code says no: `rect.set_width(5)` shouldn't change the height, but on a square it has to. **"Is-a" in English doesn't mean "is substitutable" in code.** Check the behaviour, not the name.

## ⚠️ When NOT to use it

LSP matters most for types other people extend or call in bulk: plugin bases, payment methods, storage backends. For a private helper class with one caller, don't add ceremony. Just don't call it a subtype if it can't keep the parent's promise.

## 🧠 Quick check

`DeliveryPartner.max_load_kg()` returns at least 5 for every partner. A new `WalkingCourier` subclass returns 2. Is that an LSP violation?

<details><summary>Show answer</summary>
Yes, if "at least 5 kg" is part of the contract callers rely on, for example a dispatcher that assigns any 4 kg order to any partner. The subclass weakens a guarantee (a postcondition). Either change the contract so callers always check <code>max_load_kg()</code>, or don't make walking couriers a <code>DeliveryPartner</code> subtype.
</details>

## 🏋️ Try it yourself

Search a codebase you work on for `raise NotImplementedError` inside a subclass method that overrides a parent method. For each one, ask: "Would a caller that only knows the parent type be surprised?" Each "yes" is an LSP bug waiting for its 2 AM moment.

> **Today's takeaway:** A subclass must keep every promise its parent makes. If you're writing `raise NotImplementedError` in a subclass, or `isinstance` checks in a caller, the abstraction is wrong.
