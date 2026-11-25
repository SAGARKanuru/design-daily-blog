---
title: "Strategy: Rain Surge, Gold Members and Late-Night Fees"
summary: The delivery-fee function had grown 11 flags and nobody dared touch it. The Strategy pattern turns each pricing rule into a separate, swappable, testable piece.
topic: Design Patterns
---

<p class="hook">It's raining in Bengaluru. A Gold member orders at 11:30 PM. How much is delivery? The function that answers has 11 flags, and nobody knows which rule should win.</p>

## 📘 The theory

> **"Define a family of algorithms, encapsulate each one, and make them interchangeable. Strategy lets the algorithm vary independently from clients that use it."** — GoF

**In plain words:** when there are several ways to do one job (calculate a fee, sort a list, pick a route), put each way in its own piece with the same shape, and choose one at runtime.

### Key ideas

- **Strategy interface:** the shared shape, e.g. `(FeeContext) -> int`.
- **Concrete strategies:** each algorithm on its own (`standard`, `rain_surge`, `gold_member`, `late_night`).
- **Context:** the code that *uses* a strategy without knowing which one it has (checkout).
- **Selection** is a separate concern: something has to pick the strategy (config, user type, A/B bucket). Keep that logic in **one** small place, with the priority order written down.
- **In Python, a strategy is often just a function.** Use a class when the strategy needs its own settings (`DistanceBased(base=20, per_km=8)`).
- **Strategy vs. State** (in two days): same structure, but strategies are chosen **from outside**, while states **switch themselves**.

### Structure

```text
   checkout ──► fee = strategy(ctx)
                        ▲
     choose_fee_strategy(ctx) picks one of:
       standard │ rain_surge │ gold_member │ late_night │ DistanceBased(20, 8)
```

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| Each rule is tiny and testable on its own | More small units to name |
| New rules don't touch old ones (OCP) | Callers or a selector must know which strategy to use |
| Easy A/B tests and per-city config | Overkill for two variants that never change |

Let's price some deliveries.

## 🍛 Real-time example: FoodDash

### The situation

It's monsoon season. The delivery-fee function, once just "₹40, free above ₹500", now looks like this:

```python
def delivery_fee(subtotal, is_gold, raining, hour, city, is_first_order, ab_bucket):
    if is_gold:
        return 0
    if raining and city == "Bengaluru":
        return (0 if subtotal >= 500 else 40) + 25
    if hour >= 23 or hour < 5:
        return 60
    if ab_bucket == "B" and city == "Pune":
        return 20 + 8 * 3            # TODO: use real distance
    ...
    return 0 if subtotal >= 500 else 40
```

Every new pricing idea from the business team adds another `if`. The order of the `if`s matters (should a Gold member pay rain surge?), but nobody wrote down why. Testing one rule means setting up all seven parameters.

### Applying the theory

In Python, a strategy is often just a **function**:

```python
from dataclasses import dataclass
from typing import Callable


@dataclass
class FeeContext:
    subtotal: int
    distance_km: float
    is_gold: bool = False
    raining: bool = False
    hour: int = 13


FeeStrategy = Callable[[FeeContext], int]


def standard(ctx: FeeContext) -> int:
    return 0 if ctx.subtotal >= 500 else 40


def rain_surge(ctx: FeeContext) -> int:
    return standard(ctx) + 25                 # riders get the extra ₹25


def gold_member(ctx: FeeContext) -> int:
    return 0


def late_night(ctx: FeeContext) -> int:
    return 60
```

Each rule is now tiny and can be tested on its own. The question of **which rule applies** gets its own small function too, with the priority order written down:

```python
def choose_fee_strategy(ctx: FeeContext) -> FeeStrategy:
    """Priority order agreed with the business team (Nov 2026)."""
    if ctx.is_gold:
        return gold_member                    # Gold always wins, even in rain
    if ctx.raining:
        return rain_surge
    if ctx.hour >= 23 or ctx.hour < 5:
        return late_night
    return standard


scenarios = {
    "Asha, ₹672 order": FeeContext(672, 3.0),
    "Ravi, ₹229 order": FeeContext(229, 3.0),
    "Ravi, ₹229, raining": FeeContext(229, 3.0, raining=True),
    "Meera (Gold), raining": FeeContext(229, 3.0, is_gold=True, raining=True),
    "Ravi, ₹229, 11:30 PM": FeeContext(229, 3.0, hour=23),
}
for label, ctx in scenarios.items():
    strategy = choose_fee_strategy(ctx)
    print(f"{label}: ₹{strategy(ctx)} ({strategy.__name__})")
```

```output
Asha, ₹672 order: ₹0 (standard)
Ravi, ₹229 order: ₹40 (standard)
Ravi, ₹229, raining: ₹65 (rain_surge)
Meera (Gold), raining: ₹0 (gold_member)
Ravi, ₹229, 11:30 PM: ₹60 (late_night)
```

### When a strategy needs settings, use a class

Pune is A/B testing **distance-based** pricing. That strategy needs settings, so make it a small callable class. It still fits the same `FeeStrategy` shape:

```python
class DistanceBased:
    def __init__(self, base: int, per_km: int):
        self.base, self.per_km = base, per_km

    def __call__(self, ctx: FeeContext) -> int:
        return self.base + round(self.per_km * ctx.distance_km)


pune_variant_b: FeeStrategy = DistanceBased(base=20, per_km=8)
print("Pune B, 3 km:", pune_variant_b(FeeContext(229, 3.0)))
print("Pune B, 6.5 km:", pune_variant_b(FeeContext(229, 6.5)))
```

```output
Pune B, 3 km: 44
Pune B, 6.5 km: 72
```

Adding this didn't change `standard`, `rain_surge` or the checkout code (Day 3, Open/Closed).

### Strategy vs. Day 3's Open/Closed fix

They're closely related. Open/Closed is the **principle** ("extend, don't modify"). Strategy is one of the most common **patterns** for achieving it: when the thing that varies is *an algorithm* (pricing, sorting, routing, ranking), make the algorithm a pluggable piece.

## 🌍 Where you've seen it

- **`sorted(items, key=...)`**: the `key` function is a strategy.
- **Django authentication backends**, **logging formatters**, **scikit-learn estimators** (swap `LogisticRegression` for `RandomForest`, same `.fit()`).
- **Google Maps:** "fastest", "avoid tolls" and "two-wheeler" are routing strategies.

## ⚠️ When NOT to use it

If there are only two variants and they'll never grow, a plain `if` is clearer. Strategy pays off when variants **keep arriving** (and pricing rules always do), or when you need to pick one at runtime from config or an A/B test.

## 🧠 Quick check

`sorted(restaurants, key=lambda r: r.rating)`: where is the Strategy pattern here?

<details><summary>Show answer</summary>
The <code>key</code> function is the strategy. <code>sorted</code> is the context: it runs the same sorting algorithm and uses whatever ranking strategy you pass in. Swap in <code>key=lambda r: r.distance_km</code> and you get "nearest first" with no change to <code>sorted</code>.
</details>

## 🏋️ Try it yourself

Product wants **restaurant ranking** strategies: "Relevance" (default), "Fastest delivery", "Rating 4.0+", "Pure veg". Write them as strategies, plus a `rank(restaurants, strategy)` function. Bonus: combine two of them (filter + sort) without a new class.

> **Today's takeaway:** When one decision ("how much is delivery?") has many algorithms, put each algorithm in its own function or class with a shared shape, and keep the "which one applies" logic in one small, readable place.
