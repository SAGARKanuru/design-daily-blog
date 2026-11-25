---
title: "Template Method: The ₹0 Dish 300 People Ordered"
summary: Two menu importers shared the same steps, but one forgot the price check, and a ₹0 test item went live. Template Method fixes the order of the steps and lets only the varying part change.
topic: Design Patterns
---

<p class="hook">"Test Item: ₹0" appeared on a popular restaurant's menu at 7 PM on a Friday. By 7:20, 300 people had ordered it. The validation existed, just not in that importer.</p>

## 📘 The theory

> **"Define the skeleton of an algorithm in an operation, deferring some steps to subclasses. Template Method lets subclasses redefine certain steps of an algorithm without changing the algorithm's structure."** — GoF

**In plain words:** when several processes follow the **same recipe** with one or two different ingredients, write the recipe once in a base class, and let subclasses supply only the parts that differ.

### Key ideas

- **Template method:** the base-class method that defines the fixed sequence of steps (`run()`). Subclasses shouldn't override it.
- **Abstract steps:** steps that *must* be supplied by each subclass (`parse()`).
- **Hooks:** optional steps with a sensible default that subclasses *may* override (`skip()` returns `False` by default).
- **The Hollywood Principle:** *"Don't call us, we'll call you."* The base class calls the subclass's code at the right moment, not the other way round.
- **Template Method vs. Strategy:** both vary part of an algorithm. Template Method uses **inheritance** (subclass fills the gaps). Strategy uses **composition** (pass the varying part in). In Python, Strategy is often simpler, but Template Method shines when there are several related steps that vary together.

### Structure

```text
  MenuImport.run(raw)              ← template method: fixed order, never overridden
     1. rows = self.parse(raw)     ← abstract: each POS format is different
     2. normalise names            ← shared
     3. if self.skip(row): ...     ← hook: optional override
     4. validate price 1–5000      ← shared: can't be forgotten any more
     5. report                     ← shared
          ▲                ▲
   TillMateImport    KotProImport
   parse(): JSON     parse(): pipe-separated, skip(): staff meals
```

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| Shared steps written once, so they can't be forgotten | Inheritance couples subclasses to the base class |
| The overall order of steps is guaranteed | Harder to follow: the flow jumps between classes |
| Subclasses stay tiny | Too many hooks turn the base class into a puzzle |

## 🍛 Real-time example: FoodDash

### The situation

Restaurants use different point-of-sale (POS) systems. FoodDash imports menus from two: **TillMate** (JSON, prices in paise) and **KotPro** (pipe-separated text). Two developers wrote two importers:

```python
import json


def import_tillmate(raw):
    items = [(i["title"], i["price_paise"] // 100) for i in json.loads(raw)["items"]]
    items = [(" ".join(n.split()).title(), p) for n, p in items]
    return [(n, p) for n, p in items if 1 <= p <= 5000]          # validates prices


def import_kotpro(raw):
    items = [line.split("|") for line in raw.strip().splitlines()]
    return [(n.strip().title(), int(p)) for n, p in items]        # ...no price check!


print(import_kotpro("Idli|60\nTest Item|0"))
```

```output
[('Idli', 60), ('Test Item', 0)]
```

There's the ₹0 dish. The TillMate importer had the price check, and the KotPro one didn't. Two copies of "normalise, validate, report", already drifting apart. That's a DRY problem (Day 7) with a fixed sequence of steps.

### Applying the theory

```python
from abc import ABC, abstractmethod


class MenuImport(ABC):
    MIN_PRICE, MAX_PRICE = 1, 5000

    def run(self, raw: str) -> list[tuple[str, int]]:
        """The template method: the same steps, in the same order, for every POS."""
        rows = self.parse(raw)
        items = []
        for name, price in rows:
            name = " ".join(name.split()).title()           # normalise "masala  DOSA"
            if self.skip(name, price):
                continue
            if not self.MIN_PRICE <= price <= self.MAX_PRICE:
                print(f"rejected {name!r}: price ₹{price}")
                continue
            items.append((name, price))
        print(f"{type(self).__name__}: imported {len(items)} of {len(rows)} items")
        return items

    @abstractmethod
    def parse(self, raw: str) -> list[tuple[str, int]]:
        """Each POS format is different. Subclasses must implement this."""

    def skip(self, name: str, price: int) -> bool:
        """Hook: by default, nothing is skipped."""
        return False


class TillMateImport(MenuImport):
    def parse(self, raw):
        return [(i["title"], int(i["price_paise"]) // 100) for i in json.loads(raw)["items"]]


class KotProImport(MenuImport):
    def parse(self, raw):
        return [(name, int(price)) for name, price in
                (line.split("|") for line in raw.strip().splitlines())]

    def skip(self, name, price):
        return name.startswith("Staff")                  # KotPro exports staff meals too
```

Both importers now get normalisation, validation and reporting for free:

```python
tillmate = '{"items": [{"title": "masala  dosa", "price_paise": 9000},' \
           ' {"title": "FILTER coffee", "price_paise": 3000},' \
           ' {"title": "test item", "price_paise": 0}]}'
print(TillMateImport().run(tillmate))

kotpro = "Idli|60\nStaff Meal|0\nvada|50\nTest Item|0"
print(KotProImport().run(kotpro))
```

```output
rejected 'Test Item': price ₹0
TillMateImport: imported 2 of 3 items
[('Masala Dosa', 90), ('Filter Coffee', 30)]
rejected 'Test Item': price ₹0
KotProImport: imported 2 of 4 items
[('Idli', 60), ('Vada', 50)]
```

Adding a third POS means writing **one** `parse()` method, and the price check can't be forgotten, because new importers never write it.

## 🌍 Where you've seen it

- **`unittest.TestCase`:** the framework runs `setUp()` → your `test_*()` → `tearDown()`. You fill in the steps, it controls the order.
- **Django class-based views:** `View.dispatch()` calls your `get()` / `post()`. `ListView` calls your `get_queryset()`.
- **`threading.Thread`:** `start()` is the template, and you override `run()`.

## ⚠️ When NOT to use it

If only *one* step varies, passing a function (Strategy) is simpler than a class hierarchy: `import_menu(raw, parse=parse_kotpro)`. Use Template Method when **several related steps** vary together and the fixed skeleton matters, as with validation that must never be skipped.

## 🧠 Quick check

A new developer overrides `run()` in `FastImport` "to make it faster", copying the loop but leaving out the price check. How do you prevent that in Python?

<details><summary>Show answer</summary>
Python has no <code>final</code> keyword that's enforced at runtime, but you can mark <code>run</code> with <code>@typing.final</code> so type checkers (mypy, pyright) flag any override, and add a code-review rule. Even better, keep the safety-critical steps (price validation) in a separate function the template calls, so even a rewrite is likely to reuse it.
</details>

## 🏋️ Try it yourself

Add a third importer for a POS that sends **CSV with a header row** and prices like `"₹1,250.00"`. Only `parse()` should be needed. Then add a hook `transform_price()` for a POS that exports prices *including* GST.

> **Today's takeaway:** When processes share a recipe but differ in one or two steps, write the recipe once and let subclasses fill only the gaps. The steps that must never be skipped stay in one place, where nobody can forget them.
