---
title: I is for Interface Segregation: Cloud Kitchens Have No Tables
summary: FoodDash's restaurant-partner interface forced cloud kitchens to implement table booking. Splitting it into small interfaces fixed onboarding and the bugs.
topic: SOLID
---

<p class="hook">A customer tapped "Book a table" on a delivery-only kitchen, and the app crashed. The kitchen had been forced to implement a method for tables it doesn't have.</p>

## 📘 The theory

> **"Clients should not be forced to depend upon interfaces that they do not use."** — Robert C. Martin

**In plain words:** prefer several small, focused interfaces over one big one. Each caller should see only the methods it actually needs.

### Key ideas

- **Fat interface:** one interface that serves many kinds of clients. Every implementer must provide every method, even the ones that make no sense for it.
- **Role interfaces:** split by the role each client cares about: "takes orders", "has a menu", "books tables". A class implements only the roles it really plays.
- **Why it matters:** a change to one method (say, table booking) forces recompiles, redeploys or stub updates in classes that never cared about it. And stubs that `raise NotImplementedError` turn into LSP bugs (yesterday's post).
- **In Python** this is cheap with `typing.Protocol`: structural typing means a class satisfies a protocol just by having the methods. No inheritance needed.

### What it looks like

```text
  BEFORE                                   AFTER
  «RestaurantPartner»                      «TakesOrders»  «HasMenu»  «BooksTables»
   accept_order()                               ▲    ▲       ▲   ▲        ▲
   update_price()      cloud kitchen            │    │       │   │        │
   book_table()     ◄── must fake these   CloudKitchen ──────────┘        │
   set_dine_in_offer()                         DineInRestaurant ──────────┘ (all three)
```

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| No fake "not supported" methods | More interface types to name and find |
| Changes to one role don't ripple to others | Splitting too finely: an interface for every method |
| Easy test doubles: fake only the small role you need | |

Now let's look at the crash.

## 🍛 Real-time example: FoodDash

### The situation

FoodDash is onboarding **cloud kitchens**: delivery-only kitchens with no dining room. The integration team hands them the partner interface:

```python
from abc import ABC, abstractmethod


class RestaurantPartner(ABC):
    @abstractmethod
    def accept_order(self, order_id: int) -> str: ...
    @abstractmethod
    def update_price(self, item: str, price: int) -> str: ...
    @abstractmethod
    def book_table(self, guests: int, time: str) -> str: ...
    @abstractmethod
    def set_dine_in_offer(self, percent: int) -> str: ...


class BiryaniBox(RestaurantPartner):        # a cloud kitchen
    def accept_order(self, order_id):
        return f"Biryani Box accepted #{order_id}"

    def update_price(self, item, price):
        return f"{item} now ₹{price}"

    def book_table(self, guests, time):
        raise NotImplementedError("We have no tables")

    def set_dine_in_offer(self, percent):
        raise NotImplementedError("We have no dine-in")
```

Half the methods are lies. The "Book a table" button now appears for Biryani Box in the app, and it crashes when tapped. Each time the table-booking team adds a method to `RestaurantPartner`, every cloud kitchen has to ship a new stub.

### The fix: small protocols for each role

Python's `typing.Protocol` is perfect here. A class satisfies a protocol just by having the right methods, with no inheritance needed:

```python
from typing import Protocol


class TakesOrders(Protocol):
    def accept_order(self, order_id: int) -> str: ...


class HasMenu(Protocol):
    def update_price(self, item: str, price: int) -> str: ...


class BooksTables(Protocol):
    def book_table(self, guests: int, time: str) -> str: ...


class UdupiGrand:                     # dine-in restaurant: plays all three roles
    def accept_order(self, order_id):
        return f"Udupi Grand accepted #{order_id}"

    def update_price(self, item, price):
        return f"{item} now ₹{price}"

    def book_table(self, guests, time):
        return f"Table for {guests} at {time} confirmed"


class BiryaniBox:                     # cloud kitchen: only the roles it really plays
    def accept_order(self, order_id):
        return f"Biryani Box accepted #{order_id}"

    def update_price(self, item, price):
        return f"{item} now ₹{price}"
```

Each part of FoodDash asks only for the role it needs:

```python
def dispatch(kitchen: TakesOrders, order_id: int) -> None:      # order service
    print(kitchen.accept_order(order_id))


def reserve(place: BooksTables, guests: int, time: str) -> None:  # dine-in feature
    print(place.book_table(guests, time))


def supports_booking(partner) -> bool:
    return callable(getattr(partner, "book_table", None))


for partner in (UdupiGrand(), BiryaniBox()):
    dispatch(partner, 1001)
    if supports_booking(partner):
        reserve(partner, 4, "8 PM")
```

```output
Udupi Grand accepted #1001
Table for 4 at 8 PM confirmed
Biryani Box accepted #1001
```

Biryani Box never mentions tables. When the dine-in team adds `cancel_booking`, only `UdupiGrand` changes. A type checker like mypy will flag `reserve(BiryaniBox(), ...)` before it ships.

### How it connects to yesterday

Yesterday `CashOnDelivery` was forced to implement `refund()` and broke it. That was an ISP problem showing up as an LSP bug. **Fat interfaces push subclasses into lying, and lying subclasses break substitution.** Small interfaces prevent both.

## 🌍 Where you've seen it

- Python's own `collections.abc` is ISP done well: `Iterable`, `Sized`, `Container` and `Hashable` are separate, so a type can be iterable without being sized.
- A restaurant's menu card for customers and its order sheet for the kitchen are different documents, even though both list the same dishes.

## ⚠️ When NOT to use it

Don't create a one-method interface for every method "just in case". Split when you see **different clients** using **different parts**, or a class stubbing methods out. If every client uses every method, one interface is right.

## 🧠 Quick check

The rider app only needs a restaurant's `name` and `pickup_location()`. Today it receives the full `Restaurant` object, with 40 methods. What's the ISP-friendly fix?

<details><summary>Show answer</summary>
Define a small <code>PickupPoint</code> protocol with only <code>name</code> and <code>pickup_location()</code>, and type the rider-app code against it. Now restaurant changes to menus, payouts or tables can't affect the rider app, and its tests need only a two-field fake.
</details>

## 🏋️ Try it yourself

Design the protocols for FoodDash **delivery partners**. Some ride bikes, some deliver groceries with an insulated bag, and some (in pilot) are drones that can't collect cash. Which roles do you need, and which class plays which?

> **Today's takeaway:** Design interfaces around what each *caller* needs, not around everything an object *can* do. No class should have to implement a method just to say "not supported".
