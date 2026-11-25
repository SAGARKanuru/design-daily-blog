---
title: "Chain of Responsibility: Who Handles This Support Ticket?"
summary: A ₹80 late-delivery refund and a ₹2,400 food-safety complaint went to the same overloaded queue. A chain of handlers routes each ticket to the first one that can deal with it. Plus: the GoF patterns cheat sheet.
topic: Design Patterns
---

<p class="hook">Average wait for a ₹80 "my order was late" refund: 47 minutes. Average wait for a food-safety complaint: also 47 minutes. Every ticket went into one queue, handled by whoever was free.</p>

## 📘 The theory

> **"Avoid coupling the sender of a request to its receiver by giving more than one object a chance to handle the request. Chain the receiving objects and pass the request along the chain until an object handles it."** — GoF

**In plain words:** line up several handlers. Each one either deals with the request or passes it to the next. The sender doesn't need to know who will end up handling it.

### Key ideas

- **Handler:** has a `handle()` method and a link to the next handler.
- **Concrete handlers:** each decides *"can I handle this?"*. If yes, it handles it and stops. If no, it forwards the request.
- **The sender** only knows the first link in the chain.
- **Order matters:** put the most specific or most urgent handlers first (fraud before refunds), and a catch-all last.
- **Two flavours you'll meet:**
  1. **Classic GoF:** the *first* handler that can handle the request does so, and the chain stops (ticket routing).
  2. **Pipeline / middleware:** *every* handler runs in turn and any of them can stop the request (validation checks, web middleware).

### Structure

```text
  ticket ──► FraudTeam ──no──► RefundBot ──no──► Agent ──no──► Supervisor
                │ yes             │ yes             │ yes          │ always
                ▼                 ▼                 ▼              ▼
             fraud review     instant refund    agent queue    supervisor
```

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| The sender is decoupled from receivers | No guarantee anything handles the request (add a catch-all) |
| Reorder, add or remove handlers without touching others | Harder to see at a glance who handled what (log it) |
| Each rule lives in its own small class | Long chains can be slow to debug |

## 🍛 Real-time example: FoodDash

### The situation

Support routing was one big function that kept growing:

```python
def route(ticket):
    if ticket["flagged"]:
        return "fraud"
    if ticket["issue"] in ("late", "missing_item") and ticket["amount"] <= 200:
        return "bot"
    if ticket["amount"] <= 1000:
        return "agent"
    return "supervisor"
```

It looks fine, until operations wants to try "bot handles up to ₹300 on weekends", "send Gold members straight to senior agents", and "food-safety tickets always go to the quality team", each switched on and off independently. The function turns into a maze.

### Applying the theory

```python
from dataclasses import dataclass


@dataclass
class Ticket:
    id: int
    issue: str
    amount: int
    customer_flagged: bool = False


class Handler:
    def __init__(self, next_handler: "Handler | None" = None):
        self.next = next_handler

    def handle(self, t: Ticket) -> str:
        if self.can_handle(t):
            return self.resolve(t)
        if self.next:
            return self.next.handle(t)
        return f"#{t.id}: nobody could handle this!"

    def can_handle(self, t: Ticket) -> bool:
        return False

    def resolve(self, t: Ticket) -> str:
        raise NotImplementedError


class FraudTeam(Handler):
    def can_handle(self, t): return t.customer_flagged
    def resolve(self, t):    return f"#{t.id}: sent to fraud review"


class RefundBot(Handler):
    def can_handle(self, t): return t.issue in {"late", "missing_item"} and t.amount <= 200
    def resolve(self, t):    return f"#{t.id}: bot refunded ₹{t.amount} instantly"


class Agent(Handler):
    def can_handle(self, t): return t.amount <= 1000
    def resolve(self, t):    return f"#{t.id}: agent handled ₹{t.amount} {t.issue}"


class Supervisor(Handler):
    def can_handle(self, t): return True              # catch-all at the end
    def resolve(self, t):    return f"#{t.id}: supervisor approved ₹{t.amount}"


chain = FraudTeam(RefundBot(Agent(Supervisor())))

for t in [
    Ticket(1, "late", 80),
    Ticket(2, "wrong_order", 450),
    Ticket(3, "missing_item", 150, customer_flagged=True),
    Ticket(4, "food_safety", 2400),
]:
    print(chain.handle(t))
```

```output
#1: bot refunded ₹80 instantly
#2: agent handled ₹450 wrong_order
#3: sent to fraud review
#4: supervisor approved ₹2400
```

The ₹80 refund now takes **seconds**, and human agents only see the tickets that need them. To add a quality team for food safety, write a `QualityTeam` handler and put it at the front of the chain. No other handler changes.

### The pipeline flavour: checkout guards

At checkout *every* check must pass, and the first failure stops the order. In Python, a list of functions is all you need:

```python
def not_blocked(order):
    return "account blocked" if order["customer"] in {"C13"} else None


def serviceable(order):
    return None if order["pincode"].startswith("560") else "we don't deliver there yet"


def cod_limit(order):
    return "COD limit is ₹2000" if order["payment"] == "cod" and order["total"] > 2000 else None


CHECKS = [not_blocked, serviceable, cod_limit]       # reorder or extend freely


def validate(order) -> str:
    for check in CHECKS:
        if error := check(order):
            return f"Rejected by {check.__name__}: {error}"
    return "OK"


print(validate({"customer": "C42", "pincode": "560034", "payment": "upi", "total": 672}))
print(validate({"customer": "C42", "pincode": "400001", "payment": "upi", "total": 672}))
print(validate({"customer": "C42", "pincode": "560034", "payment": "cod", "total": 2600}))
```

```output
OK
Rejected by serviceable: we don't deliver there yet
Rejected by cod_limit: COD limit is ₹2000
```

## 🌍 Where you've seen it

- **Web middleware** in Django, Express and ASGI: each layer can respond (e.g. "401 Unauthorized") or pass the request on.
- **Python's exception handling:** an exception travels up the call stack until some `except` handles it.
- **Python's `logging`:** a record is passed up the logger hierarchy to the parent loggers' handlers.
- **A call-centre IVR:** "Press 1 for orders...", and each level either answers or escalates.

## ⚠️ When NOT to use it

If routing is a fixed three-line `if`, keep the `if`. A chain is worth it when the handlers are **independently changing** policies, when the **order is configurable**, or when different deployments need different chains.

## 🎓 The GoF patterns cheat sheet

That's the last design pattern in this series. Here's every one we covered, indexed by the **pain** that should make you reach for it:

| When you feel this pain... | Reach for | Day |
|---|---|---|
| The "which class to create?" logic is copied around | **Factory Method** | 9 |
| A constructor with 9 parameters and rules between them | **Builder** | 10 |
| Need exactly one shared object (create it and pass it in!) | **Singleton** (carefully) | 11 |
| A third-party API doesn't match your interface | **Adapter** | 12 |
| Want to add retries, logging or caching without editing the class | **Decorator** | 13 |
| Callers must run 5 subsystems in the right order | **Facade** | 14 |
| Things nest inside things of the same kind | **Composite** | 15 |
| An expensive or sensitive object needs controlled access | **Proxy** | 16 |
| One decision has many interchangeable algorithms | **Strategy** | 17 |
| Many parts must react when something changes | **Observer** | 18 |
| Actions need undo, audit, queueing or approval | **Command** | 19 |
| An object's allowed actions depend on its stage | **State** | 20 |
| Same recipe, different ingredients | **Template Method** | 21 |
| A request should go to whoever can handle it | **Chain of Responsibility** | 22 |

## 🧠 Quick check

In the ticket chain, what happens if you put `Supervisor` **first**?

<details><summary>Show answer</summary>
Every ticket goes to the supervisor, because its <code>can_handle()</code> always returns <code>True</code>. The bot, agents and fraud team never see anything. Catch-all handlers must go <strong>last</strong>, and the most specific or urgent ones (fraud) go first. With Chain of Responsibility, the order of the chain <em>is</em> the policy.
</details>

## 🏋️ Try it yourself

Add a `GoldMemberDesk` handler that takes **any** ticket from a Gold member, but only after the fraud check. Where does it go in the chain? Then build the chain from a config list like `["fraud", "gold", "bot", "agent", "supervisor"]`, so operations can reorder it without a deploy.

> **Today's takeaway:** When a request could be handled by one of several handlers, line them up and let each one handle it or pass it on. The order of the chain is your policy, and changing it is a one-line edit.

Next week we zoom out from classes to **whole applications**, starting with Clean Architecture.
