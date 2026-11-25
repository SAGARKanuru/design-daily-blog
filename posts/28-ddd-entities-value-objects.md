---
title: "DDD: Entities and Value Objects, and the ₹67,200 Refund"
summary: One function passed rupees, another expected paise, and a ₹672 refund became ₹67,200. Value Objects make that bug impossible. Entities explain why a customer stays the same customer when their phone number changes.
topic: Domain-Driven Design
---

<p class="hook">A customer asked for a ₹672 refund and received ₹67,200. One service sent <code>672</code> (rupees). The other read it as paise and multiplied by 100. Both functions just said <code>amount: int</code>.</p>

## 📘 The theory

> **"Many objects are not fundamentally defined by their attributes, but rather by a thread of continuity and identity."** — Eric Evans, on Entities
>
> **"When you care only about the attributes of an element of the model, classify it as a Value Object."** — Eric Evans

**In plain words:** some things are tracked by **who** they are (a customer is the same customer even after changing their phone number). Other things are defined only by **what** they are (₹500 is ₹500, and any ₹500 note is as good as another).

### Entities vs. value objects

| | **Entity** | **Value object** |
|---|---|---|
| Defined by | A unique **identity** (`customer_id`) | Its **attributes** (amount + currency) |
| Equality | Same id → same thing, even if every field differs | Same values → equal and interchangeable |
| Changes over time? | Yes: it has a lifecycle | No: **immutable**. "Changing" one means replacing it |
| FoodDash examples | Customer, Order, Restaurant, Rider | Money, PhoneNumber, Address, GeoPoint, TimeSlot |

### Key ideas about value objects

- **Self-validating:** a value object checks itself on creation, so an invalid one can't exist. You can't create a negative `Money` or a 9-digit `PhoneNumber`.
- **Immutable:** safe to share and safe to use as dictionary keys. No one can change it behind your back.
- **Behaviour lives with the data:** `Money` knows how to add, take a percentage and format itself, so that logic isn't copied around (DRY).
- **They cure "primitive obsession":** a code smell where business ideas are passed around as raw `int`, `float` and `str` values. `amount: int` doesn't say *rupees or paise*. `amount: Money` does.
- **Prefer value objects.** Most concepts in a domain are values. Make something an entity only when you really need to track it over time.

### Structure

```text
   Customer (ENTITY)                      equality: by id only
   ├── id: "C42"            ← identity, never changes
   ├── name: "Asha"
   └── phone: PhoneNumber   ← VALUE OBJECT: replaced, never mutated
          └── "9845012345"     validated, normalised, can be masked

   Money (VALUE OBJECT)   Money(67200) == Money.rupees("672")  → True
```

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| Whole classes of bugs (units, formats, negatives) become impossible | Small classes to write |
| Validation happens once, at creation | Converting at the edges (JSON ↔ value objects) |
| Clear, self-documenting signatures | ORMs need mapping help for value objects |

## 🍛 Real-time example: FoodDash

### The situation

```python
def refund_amount(order: dict) -> int:      # Orders team stores money in paise
    return order["total"]


def bank_transfer(amount: int) -> str:      # Bank integration expects rupees
    return f"Transferred ₹{amount:,} to customer"


order = {"id": 1001, "total": 67200}        # ₹672, stored as paise
print(bank_transfer(refund_amount(order)))
```

```output
Transferred ₹67,200 to customer
```

Both functions say `int`. Both are "correct" by their own team's convention. Together, they sent 100× the refund. The same kind of bug lurks in phone numbers: `"+91 98450 12345"`, `"09845012345"` and `"98450-12345"` are the same customer, but three different strings, so three duplicate accounts.

### Applying the theory

**Value object: `Money`.** It's stored in whole paise, can only be built safely, and comes with the operations it needs:

```python
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP


@dataclass(frozen=True)
class Money:
    paise: int

    def __post_init__(self):
        if not isinstance(self.paise, int):
            raise TypeError("Money is stored in whole paise; use Money.rupees('672.50')")
        if self.paise < 0:
            raise ValueError("Money can't be negative")

    @classmethod
    def rupees(cls, amount: str | int) -> "Money":
        return cls(int((Decimal(str(amount)) * 100).quantize(Decimal("1"), ROUND_HALF_UP)))

    def __add__(self, other: "Money") -> "Money":
        return Money(self.paise + other.paise)

    def percent(self, pct: str | int) -> "Money":
        return Money(int((Decimal(self.paise) * Decimal(str(pct)) / 100).quantize(Decimal("1"), ROUND_HALF_UP)))

    def __str__(self) -> str:
        rupees, paise = divmod(self.paise, 100)
        return f"₹{rupees:,}.{paise:02d}"


food = Money.rupees("672")
total = food + Money.rupees(40) + food.percent(5)
print(food, "+ ₹40.00 delivery + 5% GST =", total)
print(Money.rupees("672") == Money(67200))          # equal by value

for bad in (lambda: Money(672.0), lambda: Money(-500)):
    try:
        bad()
    except (TypeError, ValueError) as e:
        print("Blocked:", e)
```

```output
₹672.00 + ₹40.00 delivery + 5% GST = ₹745.60
True
Blocked: Money is stored in whole paise; use Money.rupees('672.50')
Blocked: Money can't be negative
```

If the refund service and the bank integration both take `Money`, the "rupees or paise?" question disappears. There's only one way to build an amount.

**Value object: `PhoneNumber`.** It normalises and validates on the way in:

```python
@dataclass(frozen=True)
class PhoneNumber:
    digits: str

    @classmethod
    def parse(cls, raw: str) -> "PhoneNumber":
        digits = "".join(ch for ch in raw if ch.isdigit())
        if digits.startswith("91") and len(digits) == 12:
            digits = digits[2:]
        digits = digits.lstrip("0")
        if len(digits) != 10 or digits[0] not in "6789":
            raise ValueError(f"Not a valid Indian mobile number: {raw!r}")
        return cls(digits)

    def masked(self) -> str:
        return f"{self.digits[:2]}xxxxxx{self.digits[-2:]}"


a = PhoneNumber.parse("+91 98450 12345")
b = PhoneNumber.parse("098450-12345")
print(a == b, a.masked())
```

```output
True 98xxxxxx45
```

That's one customer, not three duplicate accounts.

**Entity: `Customer`.** It's identified by `id`, not by its fields:

```python
class Customer:
    def __init__(self, customer_id: str, name: str, phone: PhoneNumber):
        self.id, self.name, self.phone = customer_id, name, phone

    def change_phone(self, new_phone: PhoneNumber) -> None:
        self.phone = new_phone                 # replace the value object, never mutate it

    def __eq__(self, other):
        return isinstance(other, Customer) and other.id == self.id

    def __hash__(self):
        return hash(self.id)


before = Customer("C42", "Asha", PhoneNumber.parse("9845012345"))
after = Customer("C42", "Asha K.", PhoneNumber.parse("9123456780"))
print("Same customer?", before == after)
```

```output
Same customer? True
```

Asha changed her name and her number, and she's still customer C42, with her order history and loyalty points intact.

## 🌍 Where you've seen it

- **Python's own value objects:** `datetime.date`, `decimal.Decimal`, `pathlib.Path`, `ipaddress.IPv4Address`, `uuid.UUID`. All are immutable, compared by value and self-validating.
- **Django model instances** are entities: two objects with the same primary key represent the same row.
- **`frozen=True` dataclasses** and `typing.NamedTuple` are Python's easiest way to make value objects.

## ⚠️ When NOT to use it

Don't wrap every string in a class. `dish_name: str` is fine if it has no rules. Create a value object when a concept has **rules** (valid ranges, formats), **units** (paise, km, minutes) or **behaviour** (add, mask, format), or when mixing it up with another value would be a bug.

## 🧠 Quick check

Is a **delivery address** an entity or a value object?

<details><summary>Show answer</summary>
It depends on the context, which is a very DDD answer. In <strong>Ordering</strong>, the address on an order is a value object: a snapshot of where to deliver, and changing it means replacing it. In a <strong>"Saved addresses"</strong> feature, where a customer can rename "Home" or set a default, each saved address has an identity and a lifecycle, so it's an entity. Same real-world thing, different model.
</details>

## 🏋️ Try it yourself

Write a `TimeSlot` value object for scheduled deliveries: a start and an end time, the end must be after the start, the slot must be at least 30 minutes, and it needs `overlaps(other)` and `__str__` ("1:00–1:30 PM"). Then try to create an invalid one.

> **Today's takeaway:** Model things that have identity as entities, and model everything else as small, immutable, self-validating value objects. Primitive values (`int`, `str`) can't protect you from mixing up rupees and paise. A `Money` type can.
