---
title: "Singleton: The Pattern You Should Mostly Avoid"
summary: A global feature-flag Singleton made tests pass or fail depending on the order they ran in. Here's what Singleton is, why it hurts, and what to do instead.
topic: Design Patterns
---

<p class="hook">The tests passed on your laptop and failed in CI. Then they passed in CI and failed on your laptop. The culprit was the most famous design pattern of all.</p>

## 📘 The theory

> **"Ensure a class only has one instance, and provide a global point of access to it."** — GoF

**In plain words:** a class that refuses to create a second copy of itself, and lets anyone anywhere grab the one copy.

### Key ideas

The pattern combines **two separate promises**, and it's important to look at them separately:

1. **Single instance.** Often reasonable: one connection pool, one config object, one logger per name.
2. **Global access.** This part causes the trouble:
   - **Hidden dependencies:** `delivery_fee()` looks like it takes no input, but secretly reads global state.
   - **Shared mutable state:** any code can change it, and every other piece of code sees the change.
   - **Test pollution:** one test's changes leak into the next, so results depend on test order.
   - **Tight coupling:** callers name the concrete class directly, so you can't swap it out (a DIP violation).

That's why many experienced engineers call Singleton an **anti-pattern** when it's used for global access.

### The modern alternative

```text
  Singleton                                  Create-once-and-inject
  any_function() ──► FeatureFlags()           main() ──creates──► flags = Flags()
  any_class()    ──► FeatureFlags()                    ──passes──► OrderService(flags)
  any_test()     ──► FeatureFlags()  ← shared          ──passes──► PricingService(flags)
                                       by all        tests ──► Flags(rain_surge=True)  ← own copy
```

### Benefits and costs

| ✅ You gain (with Singleton) | ⚠️ You pay |
|---|---|
| Guaranteed single instance | Hidden dependencies, global mutable state |
| Lazy creation | Flaky, order-dependent tests |
| | Hard to replace in tests or for multi-tenant setups |

Let's watch it go wrong.

## 🍛 Real-time example: FoodDash

### The situation

FoodDash charges a **rain surge** delivery fee during Bengaluru's monsoon. It's switched on by a feature flag. Someone made the flags a classic Singleton so "there's only ever one":

```python
class FeatureFlags:
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance.flags = {"rain_surge": False}
        return cls._instance


def delivery_fee() -> int:
    return 60 if FeatureFlags().flags["rain_surge"] else 40


print(FeatureFlags() is FeatureFlags())   # always the same object
```

```output
True
```

Then the test suite started failing *randomly*:

```python
def test_surge_fee():
    FeatureFlags().flags["rain_surge"] = True
    assert delivery_fee() == 60


def test_normal_fee():
    assert delivery_fee() == 40          # passes alone, fails after test_surge_fee


test_surge_fee()
try:
    test_normal_fee()
except AssertionError:
    print("test_normal_fee FAILED: state leaked from the previous test")
```

```output
test_normal_fee FAILED: state leaked from the previous test
```

The first test changed the one-and-only instance, and the second test inherited that change. Run the tests in a different order and they pass. This is the classic Singleton pain.

### What to do instead: create one, pass it in

Keep the "one instance" part. Drop the "global access" part. Create the object once at startup, in the composition root from Day 6, and pass it to whoever needs it:

```python
class Flags:
    def __init__(self, **overrides):
        self.values = {"rain_surge": False, **overrides}


def delivery_fee(flags: Flags) -> int:          # the dependency is now visible
    return 60 if flags.values["rain_surge"] else 40


APP_FLAGS = Flags()      # created once at startup: one instance, no Singleton machinery

print(delivery_fee(APP_FLAGS))
print(delivery_fee(Flags(rain_surge=True)))     # each test gets its own fresh copy
print(delivery_fee(APP_FLAGS))                  # unaffected
```

```output
40
60
40
```

The tests are now independent, the dependency is visible in the function signature, and production still has exactly one `Flags` object.

### Python already gives you singletons

A **module** is imported once and cached in `sys.modules`. A module-level object is effectively a singleton without any `__new__` tricks:

```python
import functools


@functools.cache
def get_settings() -> dict:          # built on first call, the same dict afterwards
    print("loading settings...")
    return {"gst_rate": 0.05, "city": "Bengaluru"}


get_settings()
get_settings()
print(get_settings() is get_settings())
```

```output
loading settings...
True
```

### When a single instance is genuinely right

- **Logging:** `logging.getLogger("orders")` returns the same logger everywhere, by design.
- **Expensive shared resources:** a database connection pool or HTTP session, created once and reused.
- **Real hardware:** one printer driver for the restaurant's receipt printer.

Even then, prefer *create once and inject* over *reach out and grab*. Your code stays testable.

## 🧠 Quick check

Python modules are imported only once. Does that make every module-level variable a "Singleton", with the same problems?

<details><summary>Show answer</summary>
It gives you the <em>single instance</em> for free. The problems return only if code everywhere reaches in and <strong>changes</strong> that module-level object. A read-only module constant (like <code>GST_RATE</code>) is fine. A mutable module-level dict that every function edits has all of Singleton's problems.
</details>

## 🏋️ Try it yourself

Find a Singleton (or a mutable global) in a codebase you know. Refactor one function that uses it so it receives the object as a parameter instead. Write a test that passes in its own instance.

> **Today's takeaway:** "Only one instance" is often fine. "Reachable from anywhere" is the part that causes hidden dependencies and flaky tests. Create shared objects once at startup and pass them in.
