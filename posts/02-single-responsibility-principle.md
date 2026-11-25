---
title: S is for Single Responsibility: One Reason to Change
summary: The finance team changed the GST rule and the SMS broke. Here's why, and how splitting by "who asks for changes" fixes it.
topic: SOLID
---

<p class="hook">Finance changed one tax rule on Monday. On Tuesday, card payments went down for two hours. The tax code and the payment code had nothing in common, except that they lived in the same function.</p>

## 📘 The theory

> **"A module should have one, and only one, reason to change."** — Robert C. Martin, *Clean Architecture*

**In plain words:** keep things together if they change for the same reason, and keep them apart if they change for different reasons.

### Key ideas

- **"Reason to change" means "actor".** Martin later clarified that a *reason to change* is a **person or group** who asks for changes: Finance, the payments team, Marketing. A module should answer to one of them.
- **It is not "do one thing".** That rule is for *functions*. A class can have many methods and still have one responsibility, as long as one actor owns all of them.
- **Cohesion and coupling.** SRP raises *cohesion* (everything in a module belongs together) and lowers *coupling* (a change in one module doesn't ripple into another).
- **The danger it prevents** is *accidental breakage*: a change requested by actor A breaks behaviour that actor B relies on.

### What it looks like

```text
  BEFORE: one module, four actors          AFTER: one module per actor
  ┌──────────────────────────┐          ┌──────────────┐  ← Finance
  │ place_order()            │          │ Pricing      │
  │  pricing     ← Finance   │          ├──────────────┤
  │  payments    ← Payments  │   ──►    │ Payments     │  ← Payments team
  │  storage     ← Platform  │          ├──────────────┤
  │  messages    ← Growth    │          │ Repository   │  ← Platform team
  └──────────────────────────┘          ├──────────────┤
                                        │ Notifier     │  ← Growth team
                                        └──────────────┘
                                        + a thin coordinator that calls them in order
```

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| Changes stay local, so reviews are small | More files and classes to navigate |
| Each part can be tested in isolation | You need a coordinator to tie the parts together |
| Teams stop stepping on each other's code | Over-splitting makes simple flows hard to follow |

Now let's watch it save FoodDash.

## 🍛 Real-time example: FoodDash

### The situation

On Monday the finance team asked for one thing: *"GST on restaurant food is calculated per line item now, not on the subtotal."*

A developer edited `place_order` from Day 1. The PR also touched the payment branch (it shared a variable), and the reviewer missed it. On Tuesday, card payments failed for two hours.

The pricing change had **nothing** to do with payments. They broke together only because they lived together.

### Applying the theory

"Reason to change" doesn't mean "does one thing". It means **one actor**: one person or team who asks for changes. Look at who asks for changes to `place_order`:

| Part of `place_order` | Who asks for changes |
|---|---|
| Pricing, GST, delivery fee | Finance |
| UPI, card, COD | Payments team |
| Saving the order | Platform / DBA |
| SMS, restaurant alerts | Growth / Ops |

That's four actors in one function. Each one's change can break the others' code.

### The fix: one class per actor

```python
from dataclasses import dataclass


@dataclass
class LineItem:
    name: str
    price: float
    qty: int


class PriceCalculator:                      # changes when Finance asks
    FREE_DELIVERY_ABOVE = 500
    DELIVERY_FEE = 40
    GST_RATE = 0.05

    def total(self, items: list[LineItem]) -> float:
        subtotal = sum(i.price * i.qty for i in items)
        delivery = 0 if subtotal >= self.FREE_DELIVERY_ABOVE else self.DELIVERY_FEE
        gst = round(subtotal * self.GST_RATE, 2)
        return subtotal + delivery + gst


class PaymentProcessor:                     # changes when Payments asks
    def charge(self, method: str, amount: float) -> None:
        print(f"Charged ₹{amount} via {method.upper()}")


class OrderRepository:                      # changes when the database changes
    def __init__(self):
        self._rows: dict[int, dict] = {}
        self._next_id = 1001

    def save(self, customer_name: str, total: float) -> dict:
        order = {"id": self._next_id, "customer": customer_name, "total": total, "status": "PLACED"}
        self._rows[order["id"]] = order
        self._next_id += 1
        return order


class Notifier:                             # changes when Growth asks
    def order_placed(self, phone: str, order_id: int) -> None:
        print(f"SMS to {phone}: Order {order_id} placed!")
```

Then one small class *coordinates* them. Its only job is the order of the steps:

```python
class OrderService:
    def __init__(self, pricing, payments, repo, notifier):
        self.pricing, self.payments, self.repo, self.notifier = pricing, payments, repo, notifier

    def place_order(self, customer: dict, items: list[LineItem], method: str) -> dict:
        if not items:
            raise ValueError("Cart is empty")
        total = self.pricing.total(items)
        self.payments.charge(method, total)
        order = self.repo.save(customer["name"], total)
        self.notifier.order_placed(customer["phone"], order["id"])
        return order


service = OrderService(PriceCalculator(), PaymentProcessor(), OrderRepository(), Notifier())
service.place_order({"name": "Asha", "phone": "98450-00000"}, [LineItem("Chicken Biryani", 320, 2)], "upi")
```

```output
Charged ₹672.0 via UPI
SMS to 98450-00000: Order 1001 placed!
```

### The payoff you can feel right away

Finance's GST rule can now be tested **without** charging anyone or sending an SMS:

```python
calc = PriceCalculator()
assert calc.total([LineItem("Masala Dosa", 90, 2)]) == 229.0   # 180 + 40 delivery + 9 GST
assert calc.total([LineItem("Thali", 250, 2)]) == 525.0        # free delivery above ₹500
print("pricing tests passed")
```

```output
pricing tests passed
```

Next time Finance changes GST, the PR touches `PriceCalculator` and nothing else. The payments team doesn't even need to review it.

## 🌍 Where you've seen it

- A restaurant kitchen has a chef, a cashier and a delivery person. If the cashier changes how they take UPI, the chef's recipes don't change.
- In Django, a **model** (data), a **form** (validation), a **view** (HTTP) and a **template** (HTML) are split along the same lines.

## ⚠️ When NOT to use it

SRP is about **actors**, not about lines of code. Don't split a 15-line function into five one-method classes "because SRP". If the same person always changes all the parts, and they always change together, keep them together. Splitting code that changes together just means every change now edits five files.

## 🧠 Quick check

A `Report` class has `calculate_monthly_revenue()` (asked for by Finance) and `export_to_pdf()` (asked for by the Ops team, who want a new layout every quarter). Does it follow SRP?

<details><summary>Show answer</summary>
No. Two different actors ask for changes to it. A PDF layout change could accidentally break the revenue maths, which Finance relies on. Split it into a <code>RevenueCalculator</code> and a <code>PdfReportExporter</code> that takes the calculated numbers as input.
</details>

## 🏋️ Try it yourself

Take this series' `OrderService` and add a requirement: *"Gold members get free delivery."* Which class changes? If your answer is anything other than "only `PriceCalculator`", look again at where the rule belongs.

> **Today's takeaway:** Group code by *who asks for changes*. Code that changes for different reasons should live in different places, so one change can't break another.
