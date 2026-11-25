---
title: DDD: When “Order” Means Three Different Things
summary: The kitchen, the riders and the customers all said "order", and all meant something different. One giant Order class tried to serve them all. Ubiquitous language and bounded contexts untangle it.
topic: Domain-Driven Design
---

<p class="hook">A restaurant owner called support, furious: "Why can my kitchen tablet see the customer's phone number and how much they paid?" Because the kitchen, the riders and the app all shared one 40-field <code>Order</code> class, and nobody had ever asked who needs what.</p>

## 📘 The theory

> **"Use the model as the backbone of a language... Explicitly define the context within which a model applies."** — Eric Evans, *Domain-Driven Design* (2003)

**In plain words:** software should speak the same language as the business. And since different parts of the business use the same word to mean different things, split the system into **bounded contexts**, each with its own model and its own precise vocabulary.

### DDD has two halves

| | **Strategic DDD** (today) | **Tactical DDD** (next 3 days) |
|---|---|---|
| Question | *How do we split a big system?* | *How do we model inside one part?* |
| Tools | Ubiquitous language, bounded contexts, subdomains, context maps | Entities, value objects, aggregates, domain events, repositories |

Most teams jump straight to the tactical half. The strategic half is where the big wins are.

### Key ideas

- **Domain:** the business area the software serves (food delivery).
- **Ubiquitous language:** a shared vocabulary that developers *and* business experts use, in conversations, documents **and code**. If ops says "KOT" (kitchen order ticket), the class is `KitchenTicket`, not `OrderPrintJobDTO`.
- **Bounded context:** a boundary inside which a model and its language are consistent. *"Order"* inside the Ordering context means what the customer bought. In the Kitchen context, the same real-world thing is a **ticket**: what to cook, and how fast.
- **Subdomains:** what kind of business area each part is:
  - **Core:** where you compete and win (FoodDash's delivery-time prediction and dispatch). Invest your best people here.
  - **Supporting:** needed and specific to you, but not a differentiator (restaurant onboarding).
  - **Generic:** a solved problem, so buy or reuse it (payments, SMS, auth).
- **Context map:** how contexts relate. Common relationships are *customer/supplier*, *conformist*, *shared kernel*, *published language* and the **anti-corruption layer** (an adapter that translates another context's model into yours, as on Day 12).

### FoodDash's context map

```text
   ┌──────────────┐  OrderPlaced   ┌──────────────┐  ReadyForPickup  ┌──────────────┐
   │   ORDERING   │ ─────────────► │   KITCHEN    │ ───────────────► │   DELIVERY   │
   │ Order, Cart, │                │ Ticket (KOT),│                  │ Trip, Rider, │
   │ Customer     │                │ PrepTime     │                  │ Drop, ETA    │
   └──────┬───────┘                └──────────────┘                  └──────────────┘
          │ uses (via anti-corruption layer)
   ┌──────▼───────┐                ┌──────────────┐
   │   PAYMENTS   │ generic: buy   │   PAYOUTS    │ supporting
   └──────────────┘                └──────────────┘
```

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| Each team owns a small, focused model | Translation code between contexts |
| Conversations with the business map straight to code | Some data is copied between contexts |
| Privacy and security by design (each context sees only what it needs) | Time spent with domain experts, which is worth it but real |

## 🍛 Real-time example: FoodDash

### The situation

The original model: one `Order` used everywhere.

```python
from dataclasses import dataclass, field


@dataclass
class Order:                     # used by the app, the kitchen, the riders, finance...
    id: int
    customer_name: str
    customer_phone: str
    address: str
    restaurant: str
    lines: list                  # (dish, qty, price)
    payment_method: str
    status: str = "NEW"          # NEW? CONFIRMED? COOKING? ASSIGNED? ... whose status?
    rider_id: str | None = None
    prep_minutes: int | None = None
    kitchen_notes: str = ""
    commission_pct: float = 18.0
    # ...30 more fields, each added by a different team
```

Problems the team kept running into:

- **"Cancelled"** meant *customer cancelled* to the app, *stop cooking* to the kitchen, and *trip aborted* to delivery. Each team wrote different `if status == ...` logic for it.
- The kitchen tablet received the whole object, **including the customer's phone number and the price paid**.
- Every change to `Order` needed sign-off from four teams.

### Applying the theory

First, the **ubiquitous language**: a glossary, agreed with each team and used in the code.

| Term | Context | Meaning |
|---|---|---|
| **Order** | Ordering | What a customer bought, from which restaurant, for how much |
| **KOT / Kitchen Ticket** | Kitchen | What to cook and how quickly. No prices, no customer details. |
| **Trip** | Delivery | Moving a package from a pickup point to a drop point |
| **Drop contact** | Delivery | A masked phone number the rider can call through a relay |
| **Cash to collect** | Delivery | Rupees the rider must collect (0 if prepaid) |

Then one **small model per context**, and **translations** at the boundaries:

```python
# ═══ Ordering context: the customer's view ═══
@dataclass
class PlacedOrder:
    id: int
    customer_phone: str
    address: str
    restaurant: str
    lines: list[tuple[str, int, int]]        # (dish, qty, price)
    prepaid: bool

    def total(self) -> int:
        return sum(qty * price for _, qty, price in self.lines)


# ═══ Kitchen context: what to cook ═══
@dataclass
class KitchenTicket:
    kot_number: str
    dishes: list[str]

    def prep_minutes(self) -> int:
        return 10 + 3 * len(self.dishes)


# ═══ Delivery context: a trip from A to B ═══
@dataclass
class Trip:
    trip_id: str
    pickup: str
    drop: str
    drop_contact: str
    cash_to_collect: int


# ═══ Translations at the context boundaries ═══
def kitchen_ticket_from(order: PlacedOrder) -> KitchenTicket:
    return KitchenTicket(f"KOT-{order.id}", [f"{qty} × {dish}" for dish, qty, _ in order.lines])


def trip_from(order: PlacedOrder) -> Trip:
    phone = order.customer_phone
    return Trip(
        trip_id=f"T-{order.id}",
        pickup=order.restaurant,
        drop=order.address,
        drop_contact=f"{phone[:2]}xxx-xxx{phone[-2:]}",          # rider calls via relay
        cash_to_collect=0 if order.prepaid else order.total(),
    )


order = PlacedOrder(1001, "98450-12345", "HSR Layout, Sector 2", "Biryani Junction",
                    [("Chicken Biryani", 2, 320), ("Raita", 1, 40)], prepaid=False)

ticket = kitchen_ticket_from(order)
trip = trip_from(order)
print(ticket)
print("Prep time:", ticket.prep_minutes(), "min")
print(trip)
```

```output
KitchenTicket(kot_number='KOT-1001', dishes=['2 × Chicken Biryani', '1 × Raita'])
Prep time: 16 min
Trip(trip_id='T-1001', pickup='Biryani Junction', drop='HSR Layout, Sector 2', drop_contact='98xxx-xxx45', cash_to_collect=680)
```

The kitchen now **can't** see the phone number or the price, because its model doesn't have those fields. The rider sees only a masked contact and the exact cash to collect. Each team can change its own model without a four-team meeting.

In a real system, each context is usually its own module or service, and the translation is triggered by events such as `OrderPlaced` (coming on Day 30 and Day 31).

## 🌍 Where you've seen it

- **Hospitals:** a "patient" means a bed and a diet to the ward, a bill to accounts, and a set of samples to the lab. These are different systems with different models of the same person.
- **E-commerce:** "product" in the catalogue (photos, description), in the warehouse (dimensions, bin location), and in billing (tax code, price).
- **Microservice boundaries** that work well usually follow bounded contexts. Ones that split by technical layer usually hurt.

## ⚠️ When NOT to use it

A small app with one team and a simple domain doesn't need a context map. Strategic DDD pays off when **several teams** work on a **complex domain**, and the same words are starting to mean different things in different parts of the code.

## 🧠 Quick check

The payouts team wants to add `commission_pct` to the Ordering context's `PlacedOrder`, "since it's about the order". Should they?

<details><summary>Show answer</summary>
No. Commission is part of the <strong>Payouts</strong> context's language (what FoodDash keeps and what the restaurant earns). Customers never see it, and Ordering never uses it. Payouts should receive the facts it needs (order id, restaurant, total) and keep commission in its own model. Otherwise you're slowly rebuilding the 40-field <code>Order</code>.
</details>

## 🏋️ Try it yourself

Draw the **Payouts** context. What's its main concept (hint: a weekly *settlement*, not an order)? Which events or data does it need from Ordering and Delivery? Write the translation function `settlement_line_from(order)`.

> **Today's takeaway:** Speak the business's language in code, and draw boundaries where the meaning of words changes. Give each bounded context its own small model, and translate at the edges.
