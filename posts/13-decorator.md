---
title: "Decorator: Retries and Duplicate Protection Without Touching the SMS Code"
summary: The SMS provider times out during peak hours, and a retry bug sent customers the same text twice. Decorators stack retry and dedup behaviour around any notifier.
topic: Design Patterns
---

<p class="hook">First the SMS provider kept timing out during the dinner rush. Then someone added a retry, and customers got the same message three times. You can fix both without touching a single line of SMS code.</p>

## 📘 The theory

> **"Attach additional responsibilities to an object dynamically. Decorators provide a flexible alternative to subclassing for extending functionality."** — GoF

**In plain words:** wrap an object in another object that has the **same interface**. The wrapper does something extra before or after passing the call through, and wrappers can be stacked like layers.

### Key ideas

- **Component:** the shared interface (`Notifier.send`).
- **Concrete component:** the real worker (`SmsNotifier`).
- **Decorator:** implements the same interface, holds a reference to another component, and adds behaviour around the call (`Retrying`, `Deduplicating`, `Logging`).
- **Composition over inheritance:** instead of a subclass for every combination (`RetryingDedupSms`, `RetryingWhatsApp`, ...), you combine small wrappers at runtime.
- **Order matters:** each layer sees the call before the layers inside it.
- **Python's `@decorator` syntax** applies the same idea to *functions*: a function that takes a function and returns a wrapped one.

### Structure

```text
  caller ──► Deduplicating ──► Retrying ──► SmsNotifier ──► 📱
             (skip repeats)    (try 3×)     (does the work)
             └────────── all three implement Notifier.send() ──────────┘
```

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| Add behaviour without editing the original (OCP) | Many small objects, so debugging means peeling layers |
| Mix and match at runtime | Layer order can cause subtle bugs |
| Each wrapper has one job (SRP) | Identity checks (`is`) see the wrapper, not the original |

Let's fix FoodDash's messaging.

## 🍛 Real-time example: FoodDash

### The situation

Two complaints in the same week:

1. **Ops:** "During the dinner rush the SMS provider times out about 1 in 5 times, and customers never hear their order is out for delivery."
2. **Support:** "After someone added a quick retry, some customers got the *same* SMS three times."

The easy fix is to put retry and duplicate-checking logic inside `SmsNotifier`. Then WhatsApp needs the same thing, then email. Soon every notifier has its own copy of retry code (Day 7: DRY), and `SmsNotifier` has four reasons to change (Day 2: SRP).

### Applying the theory

```python
from typing import Protocol


class Notifier(Protocol):
    def send(self, phone: str, message: str) -> None: ...


class FlakySms:
    """A stand-in for a real SMS provider that times out the first few calls."""

    def __init__(self, failures: int):
        self.failures = failures

    def send(self, phone, message):
        if self.failures > 0:
            self.failures -= 1
            raise ConnectionError("SMS provider timeout")
        print(f"[SMS → {phone}] {message}")


class Retrying:                                   # a decorator
    def __init__(self, inner: Notifier, attempts: int = 3):
        self.inner, self.attempts = inner, attempts

    def send(self, phone, message):
        for attempt in range(1, self.attempts + 1):
            try:
                return self.inner.send(phone, message)
            except ConnectionError as e:
                print(f"attempt {attempt} failed: {e}")
        raise ConnectionError(f"gave up after {self.attempts} attempts")


class Deduplicating:                              # another decorator
    def __init__(self, inner: Notifier):
        self.inner, self.sent = inner, set()

    def send(self, phone, message):
        if (phone, message) in self.sent:
            print(f"skipped duplicate to {phone}")
            return
        self.inner.send(phone, message)
        self.sent.add((phone, message))           # record only after a successful send
```

Now we put the layers together, at the composition root, as usual:

```python
notifier = Deduplicating(Retrying(FlakySms(failures=2)))

notifier.send("98450-00000", "Order 1001 is out for delivery")
notifier.send("98450-00000", "Order 1001 is out for delivery")   # e.g. an event delivered twice
```

```output
attempt 1 failed: SMS provider timeout
attempt 2 failed: SMS provider timeout
[SMS → 98450-00000] Order 1001 is out for delivery
skipped duplicate to 98450-00000
```

`FlakySms` knows nothing about retries. `Retrying` knows nothing about SMS. Each layer does exactly one job, and you can wrap a `WhatsAppNotifier` in the same layers for free.

**Order matters.** `Deduplicating(Retrying(...))` checks for duplicates once, then retries. If you wrote `Retrying(Deduplicating(...))`, a failed send would retry through the dedup check. Here that would still work, but in general think about which layer should see the call first.

### Python's `@decorator` syntax is the same idea for functions

```python
import functools


def log_calls(fn):
    @functools.wraps(fn)
    def wrapper(*args):
        result = fn(*args)
        print(f"{fn.__name__}{args} -> {result}")
        return result
    return wrapper


@log_calls
def delivery_fee(subtotal: int) -> int:
    return 0 if subtotal >= 500 else 40


delivery_fee(672)
delivery_fee(229)
```

```output
delivery_fee(672,) -> 0
delivery_fee(229,) -> 40
```

Use `@decorator` for **functions** and cross-cutting concerns like logging, timing, caching (`@functools.cache`) and auth (`@login_required`). Use the GoF object decorator when you're wrapping **objects** behind an interface and want to choose the layers at runtime.

### Decorator vs. subclassing

You could make `RetryingSms(SmsNotifier)`. Then you'd need `RetryingWhatsApp`, `DedupRetryingSms`, `DedupRetryingWhatsApp`... and the number of subclasses multiplies. Decorators **compose** at runtime instead: 2 channels × any combination of 3 layers needs 5 classes, not 16.

## 🌍 Where you've seen it

- **Django/Flask:** `@login_required`, `@cache_page`, `@app.route`
- **Web middleware** (WSGI/ASGI): each middleware wraps the app and has the same interface.
- **`io.BufferedReader(raw_file)`** adds buffering to any raw stream.

## 🧠 Quick check

You want to log every message, *including* failed attempts. Should `Logging` go outside `Retrying` or inside it?

<details><summary>Show answer</summary>
Inside: <code>Retrying(Logging(SmsNotifier()))</code>. Then every attempt passes through the logger. If you put <code>Logging</code> outside, it sees only one call per message, no matter how many retries happen underneath.
</details>

## 🏋️ Try it yourself

Write a `QuietHours` decorator that holds promotional messages sent between 10 PM and 8 AM (store them in a list) but lets order updates through immediately. Inject a clock so you can test it (see Day 6's challenge).

> **Today's takeaway:** To add behaviour like retries, caching or logging around an object, wrap it in another object with the same interface. Each wrapper does one job, and you can stack them in any combination.
