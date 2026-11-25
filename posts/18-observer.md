---
title: "Observer: Everyone Wants to Know When the Order Moves"
summary: The customer, the restaurant, loyalty points and a legacy CRM all react to order status changes. Observer lets them subscribe, instead of the order calling each one.
topic: Design Patterns
---

<p class="hook">The sales team's old CRM went down, and somehow customers' order tracking froze for 40 minutes. Why could a CRM nobody uses stop the whole app?</p>

## 📘 The theory

> **"Define a one-to-many dependency between objects so that when one object changes state, all its dependents are notified and updated automatically."** — GoF

**In plain words:** like subscribing to a YouTube channel. The channel (subject) doesn't know who you are or what you'll do with the video. It just notifies every subscriber when something new happens.

### Key ideas

- **Subject (publisher):** keeps a list of observers and notifies them on change (`OrderTracker`).
- **Observer (subscriber):** registers interest and reacts to notifications (`push_to_customer`, `loyalty_points`).
- **Loose coupling:** the subject knows only "something that can be called". New reactions are added without editing the subject (OCP).
- **Push vs. pull:** the subject can *push* the data (order id + status), or just say "something changed" and let observers *pull* what they need.
- **Failure isolation:** one failing observer must not stop the others.
- **Observer is the in-process ancestor of event-driven architecture.** Swap the list of callbacks for a message broker and you get pub/sub across services (Day 31).

### Structure

```text
                        ┌──► push_to_customer
   OrderTracker.update ─┼──► restaurant_screen
   (subject)            ├──► loyalty_points
                        └──► legacy_crm  💥 (caught, others still run)
```

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| Add reactions without editing the source | Control flow is hidden ("what happens when status changes?") |
| Teams own their own observers | Synchronous: one *slow* observer still blocks the rest |
| Easy to unsubscribe and retire features | No guaranteed order; possible memory leaks |

Let's fix the 40-minute freeze.

## 🍛 Real-time example: FoodDash

### The situation

When an order's status changes, more and more parts of FoodDash need to react:

```python
def update_status(order_id, status):
    db_save(order_id, status)
    send_push(order_id, status)                 # customer app
    if status == "PLACED":
        restaurant_screen_alert(order_id)       # restaurant tablet
    if status == "DELIVERED":
        add_loyalty_points(order_id)            # loyalty team
    legacy_crm_sync(order_id, status)           # sales team's old CRM
```

Four teams depend on this one function. Last Tuesday the **legacy CRM went down**, its call threw an exception, and status updates stopped completely. Customers' apps froze on "Preparing" for 40 minutes.

### Applying the theory

```python
from typing import Callable

Listener = Callable[[int, str], None]


class OrderTracker:                                       # the subject
    def __init__(self):
        self._listeners: list[Listener] = []

    def subscribe(self, listener: Listener) -> Callable[[], None]:
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)   # call this to unsubscribe

    def update(self, order_id: int, status: str) -> None:
        print(f"Order {order_id} → {status}")
        for listener in list(self._listeners):
            try:
                listener(order_id, status)
            except Exception as e:                        # one bad observer can't stop the rest
                print(f"  ! {listener.__name__} failed: {e}")
```

Each team writes its own observer, in its own module, and subscribes it:

```python
def push_to_customer(order_id, status):
    print(f"  push: your order is {status.lower().replace('_', ' ')}")


def restaurant_screen(order_id, status):
    if status == "PLACED":
        print(f"  restaurant: NEW ORDER #{order_id} on screen")


def loyalty_points(order_id, status):
    if status == "DELIVERED":
        print("  loyalty: +67 points")


def legacy_crm(order_id, status):
    raise TimeoutError("CRM is down")


tracker = OrderTracker()
for listener in (push_to_customer, restaurant_screen, loyalty_points):
    tracker.subscribe(listener)
unsubscribe_crm = tracker.subscribe(legacy_crm)

tracker.update(1001, "PLACED")
unsubscribe_crm()                         # sales team retires the old CRM
tracker.update(1001, "OUT_FOR_DELIVERY")
tracker.update(1001, "DELIVERED")
```

```output
Order 1001 → PLACED
  push: your order is placed
  restaurant: NEW ORDER #1001 on screen
  ! legacy_crm failed: CRM is down
Order 1001 → OUT_FOR_DELIVERY
  push: your order is out for delivery
Order 1001 → DELIVERED
  push: your order is delivered
  loyalty: +67 points
```

The CRM failure was **contained**, and the customer still got their push. Retiring the CRM was one line, with no change to `OrderTracker`. When the marketing team wants "send a review request 30 minutes after delivery", they add an observer and don't need to touch order code.

### The trade-offs to know about

Observer is powerful, and it has real downsides:

- **Hidden flow.** Reading `update()` no longer tells you everything that happens. You have to find every subscriber. Good naming and a single place where subscriptions are wired help a lot.
- **Synchronous by default.** In the code above, a *slow* observer (say the CRM takes 30 s) still blocks everyone. Catching exceptions isolates failures, but not slowness.
- **Order isn't guaranteed.** Don't write observers that depend on running before or after another observer.
- **Memory leaks.** Long-lived subjects keep observers alive. Unsubscribe when you're done (that's why `subscribe` returns an unsubscribe function).

The fix for "slow" and "the subscriber lives in another service" is to move the notification list **out of the process** and into a message broker. That's **Event-Driven Architecture**, coming on Day 31. Observer is the in-process ancestor of it.

## 🌍 Where you've seen it

- **JavaScript:** `button.addEventListener("click", ...)`
- **Django signals:** `post_save.connect(handler, sender=Order)`
- **Spreadsheets:** change one cell, and every formula that refers to it recalculates.
- **YouTube:** "subscribe" is literally the Observer pattern.

## 🧠 Quick check

The `legacy_crm` observer doesn't crash, but takes 30 seconds to respond. Does the `try/except` in `update()` protect the customer's push notification?

<details><summary>Show answer</summary>
Only if <code>push_to_customer</code> runs first. Exceptions are isolated, but <strong>slowness</strong> isn't: the observers run one after another in the same thread. Real fixes are timeouts, running observers in the background, or moving to an event broker (Day 31), where each subscriber works at its own pace.
</details>

## 🏋️ Try it yourself

Add a `review_request` observer that, when status becomes `DELIVERED`, records "ask for review" with the order id. Then make `subscribe` accept an optional `statuses={"DELIVERED"}` filter, so observers don't need their own `if` statements.

> **Today's takeaway:** When many parts of the system need to react to one change, let them subscribe instead of having the source call each one. The source stays simple, and a failing listener can't take everything else down with it.
