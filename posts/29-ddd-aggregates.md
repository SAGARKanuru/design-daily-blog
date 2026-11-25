---
title: "DDD: Aggregates, or How a ₹5,000 Group Order Limit Became ₹5,500"
summary: Two colleagues added items to the same office group order at the same moment, and the cart blew past its limit. Aggregates protect business rules, and optimistic locking protects them when people act at the same time.
topic: Domain-Driven Design
---

<p class="hook">The office group order had a ₹5,000 cap for cash payments. At 12:58 PM, Asha and Ravi both added their thalis. Each saw room for their own items. Neither saw the other's. The rider arrived expecting ₹5,000 in cash and was handed ₹5,500 worth of food.</p>

## 📘 The theory

> **"An Aggregate is a cluster of associated objects that we treat as a unit for the purpose of data changes. Each Aggregate has a root and a boundary."** — Eric Evans

**In plain words:** group together the objects that must stay consistent with each other. Put one object (the **root**) in charge, and make every change go through it, so it can enforce the rules every time.

### Key ideas

- **Invariant:** a business rule that must *always* be true, such as "a group cart's total is at most ₹5,000" or "you can't add items after the host has placed the order".
- **Aggregate:** the set of objects an invariant spans (the cart **and** its lines).
- **Aggregate root:** the single entry point (`GroupCart`). Outside code never touches the lines directly. It calls `cart.add_item(...)`, and the root checks the rules.
- **Vaughn Vernon's four rules of thumb:**
  1. **Protect true invariants** inside the boundary.
  2. **Keep aggregates small.** Big aggregates mean more locking and more conflicts.
  3. **Reference other aggregates by id** (`restaurant_id`), not by holding the object.
  4. **One aggregate per transaction.** Changes that span aggregates become *eventually consistent*, usually through domain events (tomorrow's post).
- **Concurrency:** the aggregate is also the unit of locking. **Optimistic concurrency** gives each aggregate a `version` number. Saving fails if someone else saved a newer version since you loaded it, and then you reload and retry, re-checking every rule.

### Structure

```text
            ┌──────────── GroupCart aggregate (boundary) ────────────┐
  outside   │  GroupCart (ROOT)                                      │
  code ───► │   ├─ add_item()  ── checks: not locked, ≤ 25 items,    │
  only via  │   ├─ lock()                  ≤ ₹5,000, only host locks │
  the root  │   ├─ version: 7   ← optimistic concurrency             │
            │   └─ _lines: [CartLine, CartLine, ...]  (private)      │
            └────────────────────────────────────────────────────────┘
               restaurant_id: "R7"  ← another aggregate, referenced by id only
```

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| Business rules can't be bypassed | You need to think carefully about where boundaries go |
| A clear unit for transactions and locking | Rules spanning aggregates become eventually consistent |
| Smaller models that are easier to reason about | Retries on concurrency conflicts |

## 🍛 Real-time example: FoodDash

### The situation

The group cart was a plain dict, and every API endpoint edited its `lines` list directly:

```python
cart = {"id": "G1", "host": "asha", "locked": False, "lines": []}


def add_item_endpoint(cart, member, dish, qty, price):
    total = sum(l["qty"] * l["price"] for l in cart["lines"])
    if total + qty * price > 5000:
        raise ValueError("Over limit")
    cart["lines"].append({"member": member, "dish": dish, "qty": qty, "price": price})


# ...meanwhile, the "quick reorder" endpoint skipped the check entirely:
cart["lines"].append({"member": "ravi", "dish": "Thali", "qty": 30, "price": 250})
print("Total:", sum(l["qty"] * l["price"] for l in cart["lines"]))
```

```output
Total: 7500
```

Two problems: **any code could bypass the rule**, and even code that checked it was wrong when two people acted **at the same time**.

### Applying the theory

**Step 1: the aggregate root owns the rules.**

```python
import copy
from dataclasses import dataclass


@dataclass(frozen=True)
class CartLine:                         # value object inside the aggregate
    member: str
    dish: str
    qty: int
    price: int


class GroupCart:                        # aggregate root
    MAX_ITEMS, MAX_TOTAL = 25, 5000

    def __init__(self, cart_id: str, host: str, restaurant_id: str):
        self.id, self.host, self.restaurant_id = cart_id, host, restaurant_id
        self._lines: list[CartLine] = []
        self.locked = False
        self.version = 0

    @property
    def lines(self) -> tuple[CartLine, ...]:
        return tuple(self._lines)       # read-only view: you can't append to a tuple

    def total(self) -> int:
        return sum(l.qty * l.price for l in self._lines)

    def add_item(self, member: str, dish: str, qty: int, price: int) -> None:
        if self.locked:
            raise ValueError("Cart is locked: the host has already placed the order")
        if sum(l.qty for l in self._lines) + qty > self.MAX_ITEMS:
            raise ValueError(f"Group orders are limited to {self.MAX_ITEMS} items")
        if self.total() + qty * price > self.MAX_TOTAL:
            raise ValueError(f"Group orders are capped at ₹{self.MAX_TOTAL:,} "
                             f"(currently ₹{self.total():,})")
        self._lines.append(CartLine(member, dish, qty, price))

    def lock(self, by: str) -> None:
        if by != self.host:
            raise PermissionError("Only the host can place the group order")
        self.locked = True
```

**Step 2: the repository saves whole aggregates, with optimistic concurrency.**

```python
class ConcurrencyError(Exception):
    pass


class GroupCartRepository:
    def __init__(self):
        self._store: dict[str, GroupCart] = {}

    def get(self, cart_id: str) -> GroupCart:
        return copy.deepcopy(self._store[cart_id])        # each caller gets its own copy

    def save(self, cart: GroupCart) -> None:
        stored = self._store.get(cart.id)
        if stored and stored.version != cart.version:
            raise ConcurrencyError(f"cart {cart.id} changed since you loaded it")
        cart.version += 1
        self._store[cart.id] = copy.deepcopy(cart)
```

**Step 3: replay 12:58 PM.**

```python
repo = GroupCartRepository()
repo.save(GroupCart("G1", host="asha", restaurant_id="R7"))

asha_view = repo.get("G1")                 # both open the cart at the same moment
ravi_view = repo.get("G1")

asha_view.add_item("asha", "Thali", 10, 250)       # ₹2,500
repo.save(asha_view)
print("Asha saved. Total ₹", repo.get("G1").total(), sep="")

ravi_view.add_item("ravi", "Thali", 12, 250)       # his stale copy thinks the cart is empty
try:
    repo.save(ravi_view)
except ConcurrencyError as e:
    print("Ravi's save rejected:", e)
    ravi_view = repo.get("G1")                     # reload the latest version and retry
    try:
        ravi_view.add_item("ravi", "Thali", 12, 250)
    except ValueError as rule:
        print("Retry blocked by the invariant:", rule)

try:
    ravi_view.lock(by="ravi")
except PermissionError as e:
    print("Blocked:", e)
```

```output
Asha saved. Total ₹2500
Ravi's save rejected: cart G1 changed since you loaded it
Retry blocked by the invariant: Group orders are capped at ₹5,000 (currently ₹2,500)
Blocked: Only the host can place the group order
```

The app shows Ravi: *"The cart changed. Only ₹2,500 of room is left."* He adds 10 thalis instead of 12, and the cash-on-delivery limit holds. No code path can bypass the rule, because **the only way to add a line is through the root**.

## 🌍 Where you've seen it

- **Bank accounts:** "balance never goes below the overdraft limit" is enforced by the account, not by every ATM.
- **Wikipedia and Google Docs edit conflicts:** "someone else changed this page since you started editing" is optimistic concurrency.
- **Django:** `select_for_update()` (pessimistic) or a `version` field checked in `UPDATE ... WHERE version = ?` (optimistic).

## ⚠️ When NOT to use it

Don't wrap simple, rule-free data in aggregate ceremony. A user's "favourite restaurants" list has no invariants worth protecting. And resist **giant aggregates** ("the Restaurant aggregate contains all its menus, orders and reviews"): every change would lock everything. If a rule spans two aggregates, accept eventual consistency and use events.

## 🧠 Quick check

Should `GroupCart` hold full `Restaurant` objects, so it can check whether the restaurant is open?

<details><summary>Show answer</summary>
No. Reference other aggregates <strong>by id</strong> (<code>restaurant_id</code>). If the cart held a full <code>Restaurant</code>, saving a cart would mean loading and possibly locking the restaurant, and its menu, and so on. "Is the restaurant open?" can be checked by the application service before calling <code>add_item</code>, or passed in as a value.
</details>

## 🏋️ Try it yourself

Add a rule: *"each member can add at most 3 lines"*. Then add `remove_item(member, dish)` where members can only remove their **own** items, but the host can remove anyone's. Check that the version still protects against concurrent edits.

> **Today's takeaway:** Group the objects that must stay consistent, put a root in charge of every change, and version the whole aggregate. Then rules can't be bypassed, not even by two people tapping at the same moment.
