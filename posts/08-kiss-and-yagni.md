---
title: KISS & YAGNI: The ₹100 Coupon That Took Three Weeks
summary: Marketing asked for one first-order coupon. Engineering built a configurable rules engine. Here's how to tell good design from over-design.
topic: DRY & KISS
---

<p class="hook">Marketing asked for one coupon. Engineering delivered a 7-class rules engine, three weeks later. Here's why the best engineers often write the most boring code.</p>

## 📘 The theory

> **KISS: "Keep it simple, stupid."** — attributed to Kelly Johnson, Lockheed Skunk Works, 1960. Most systems work best when they're kept simple rather than made complicated.

> **YAGNI: "You aren't gonna need it."** — Extreme Programming (Ron Jeffries). Always implement things when you actually need them, never when you only think you'll need them.

**In plain words:** solve today's real problem in the simplest way that works. Add structure when a real need appears, not before.

### Key ideas

- **Simple ≠ easy, and simple ≠ short.** Simple means *few moving parts and few concepts to hold in your head*. A clear 10-line function beats a clever one-liner, and beats a 7-class framework.
- **Essential vs. accidental complexity** (Fred Brooks): some complexity comes from the problem itself (tax law is complex). The rest we add ourselves with frameworks, layers and abstractions. Minimise the second kind.
- **Speculative generality** is a recognised code smell: abstractions, parameters and hooks for cases that don't exist yet.
- **The cost of YAGNI violations** is paid three times: building it, carrying it (every reader must understand it), and removing it when the guess was wrong.
- **YAGNI doesn't mean "no design".** It means *defer* design decisions until you have the information to make them well, and keep the code easy to change so deferring is cheap.

### The balance with SOLID

```text
           too little structure                         too much structure
  ◄──────────────────────────────────────────────────────────────────────────►
  "God function", copy-paste      ★ just enough       Rules engines for 1 coupon,
  (Day 1's place_order)          for real, current    interfaces with 1 implementation,
                                       needs          factories that build 1 class
```

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| Faster delivery, fewer bugs | Occasional refactor when needs grow |
| New joiners understand the code quickly | Discipline to resist "while I'm here..." |
| Easy to change, which is the best defence against an unknown future | |

Now, back to that coupon.

## 🍛 Real-time example: FoodDash

### The situation

Marketing's ask was one line: *"FIRST50: 50% off your first order, maximum ₹100 off."*

Fresh from a week of SOLID, a developer built this:

```python
from abc import ABC, abstractmethod


class Condition(ABC):
    @abstractmethod
    def matches(self, ctx: dict) -> bool: ...


class FirstOrderCondition(Condition):
    def matches(self, ctx):
        return ctx["previous_orders"] == 0


class Effect(ABC):
    @abstractmethod
    def apply(self, ctx: dict) -> float: ...


class PercentOffWithCap(Effect):
    def __init__(self, percent, cap):
        self.percent, self.cap = percent, cap

    def apply(self, ctx):
        return min(ctx["subtotal"] * self.percent / 100, self.cap)


class Rule:
    def __init__(self, conditions, effect):
        self.conditions, self.effect = conditions, effect


class RuleEngine:
    def __init__(self):
        self.registry = {}

    def register(self, code, rule):
        self.registry[code] = rule

    def evaluate(self, code, ctx):
        rule = self.registry.get(code)
        if rule and all(c.matches(ctx) for c in rule.conditions):
            return rule.effect.apply(ctx)
        return 0


engine = RuleEngine()
engine.register("FIRST50", Rule([FirstOrderCondition()], PercentOffWithCap(50, 100)))
print(engine.evaluate("FIRST50", {"subtotal": 672, "previous_orders": 0}))
```

```output
100
```

That's 40 lines, 7 classes, a review that took three weeks, and a new joiner who needs an hour to work out where coupons live. The engine handles every hypothetical coupon marketing might one day want. It's only been asked for one.

### The simple version

```python
def first50_discount(subtotal: float, previous_orders: int) -> float:
    """FIRST50: 50% off the first order, at most ₹100."""
    if previous_orders > 0:
        return 0
    return min(subtotal * 0.5, 100)


print(first50_discount(672, previous_orders=0))
print(first50_discount(150, previous_orders=0))
print(first50_discount(672, previous_orders=3))
```

```output
100
75.0
0
```

That's 5 lines. Anyone can read it in ten seconds, and it's trivial to test. If marketing never asks for another coupon, we're done.

### "But what if they need more coupons later?"

Then we **refactor when the need shows up**, knowing what the real variation looks like. In practice:

| When this happens | Do this |
|---|---|
| 1 coupon | A function |
| 3–5 coupons with the same shape | A dict of `code → (percent, cap, first_order_only)` |
| Marketing creates coupons weekly without engineers | *Now* a data-driven rules engine earns its complexity |

Simple code is **easy to change**, which makes it the best preparation for a future you can't predict. Speculative abstractions usually guess the wrong axis of change: the engine above handles "new conditions" beautifully, but the next real request was "coupons shouldn't stack with Gold membership", which it doesn't handle at all.

### Isn't this the opposite of the last five posts?

No. SOLID and DRY tell you **how** to structure code once the pain is real. KISS and YAGNI tell you **when**. Each SOLID post began with a real pain: a production incident, a vendor switch, a crashing job. Here, there was no pain yet.

A useful test: **can you name the concrete change this abstraction makes easier, and is that change actually on the roadmap?** If not, wait.

## 🌍 Where you've seen it

- A street-side dosa stall with three items beats a 200-item menu on speed and consistency.
- Python itself: *"Simple is better than complex. Complex is better than complicated."* Run `import this` to see the rest.

## Week 1 recap

You now have the core toolkit: **SOLID** for structure, **DRY** for single sources of truth, and **KISS/YAGNI** as the brake on all of it.

## 🧠 Quick check

A teammate adds a `NotificationChannel` interface with one implementation, `SmsChannel`, "in case we add WhatsApp later". Nobody has asked for WhatsApp. YAGNI violation or good design?

<details><summary>Show answer</summary>
Usually a YAGNI violation, with one exception: if the interface exists so tests can use a fake (Day 6's reason), it's pulling its weight <em>today</em>. "In case we need it later" isn't a reason. "So I can test it without sending SMS" is.
</details>

## 🏋️ Try it yourself

Find the most "flexible" piece of code in a project you know: a config-driven anything, a plugin system, a generic base class. Count how many variants it actually supports *today*. If the answer is one or two, sketch the boring version.

> **Today's takeaway:** Start with the simplest code that solves today's real problem. Add structure when a real change makes it hurt, not before.

Starting tomorrow: **design patterns**, the named, reusable solutions to problems that came up so often someone wrote them down.
