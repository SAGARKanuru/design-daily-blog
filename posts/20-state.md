---
title: "State: The Customer Who Got the Food AND the Refund"
summary: A customer cancelled after the rider had picked up the food, and got both the biryani and a full refund. The State pattern makes illegal moves impossible.
topic: Design Patterns
---

<p class="hook">The rider was already at the customer's gate when they hit "Cancel". The system gave a full refund. The rider, who never got the message, handed over the food. A Reddit post explaining the trick got 4,000 upvotes.</p>

## 📘 The theory

> **"Allow an object to alter its behavior when its internal state changes. The object will appear to change its class."** — GoF

**In plain words:** when an object behaves differently depending on what "stage" it's in, give each stage its own class. The object hands each request to its current stage, and the stage decides what's allowed and what happens next.

### Key ideas

- **Context:** the object with a lifecycle (`Order`). It holds a reference to its current state and delegates to it.
- **State interface:** every action the context supports (`accept`, `pick_up`, `deliver`, `cancel`).
- **Concrete states:** one class per stage (`Placed`, `Preparing`, `PickedUp`, ...). Each implements only the actions that are legal in that stage, and the rest are refused by default.
- **Transitions:** a state moves the context to the next state, so the lifecycle rules live *inside the states*, not scattered across the codebase.
- **Behaviour can differ per state, not just transitions.** Cancelling while `Placed` is a full refund. Cancelling while `Preparing` is a 50% refund, because the restaurant has already cooked. Cancelling once `PickedUp` isn't allowed at all.
- **Finite State Machine (FSM):** the underlying idea. When only the *transitions* differ (no special behaviour), a simple transition table is often enough.

### Structure

```text
              accept           pick_up            deliver
   PLACED ───────────► PREPARING ───────► PICKED_UP ───────► DELIVERED
     │                    │                   ✖ cancel not allowed
     │ cancel             │ cancel
     ▼ (100% refund)      ▼ (50% refund)
   CANCELLED ◄────────────┘
```

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| Illegal transitions are impossible, not just "checked somewhere" | One class per state |
| Each state's rules are in one readable place | Transitions are spread across state classes (draw the diagram!) |
| Adding a state doesn't touch the others | Overkill for 2–3 states with no special behaviour |

## 🍛 Real-time example: FoodDash

### The situation

Order status was a string, and each feature checked it in its own way:

```python
def cancel_order(order):
    if order["status"] == "DELIVERED":
        raise ValueError("Already delivered")
    order["status"] = "CANCELLED"
    order["refund"] = order["total"]


order = {"id": 1003, "total": 229, "status": "PICKED_UP"}
cancel_order(order)        # the rider is at the gate...
print(order)
```

```output
{'id': 1003, 'total': 229, 'status': 'CANCELLED', 'refund': 229}
```

The developer remembered "can't cancel after delivery", but forgot "can't cancel after pickup". The same kinds of gaps existed in `accept_order`, `assign_rider` and `mark_delivered`, each with its own slightly different `if`.

### Applying the theory

```python
class InvalidAction(Exception):
    pass


class OrderState:
    name = "?"

    # By default every action is refused. States opt in to what they allow.
    def accept(self, order):  self._deny("accept", order)
    def pick_up(self, order): self._deny("pick up", order)
    def deliver(self, order): self._deny("deliver", order)
    def cancel(self, order):  self._deny("cancel", order)

    def _deny(self, action, order):
        raise InvalidAction(f"Can't {action} order {order.id}: it is {self.name}")


class Placed(OrderState):
    name = "PLACED"
    def accept(self, order): order.move_to(Preparing())
    def cancel(self, order): order.move_to(Cancelled(), refund=order.total)


class Preparing(OrderState):
    name = "PREPARING"
    def pick_up(self, order): order.move_to(PickedUp())
    def cancel(self, order):  order.move_to(Cancelled(), refund=order.total // 2)  # food already cooked


class PickedUp(OrderState):
    name = "PICKED_UP"
    def deliver(self, order): order.move_to(Delivered())
    # no cancel() override: cancelling is refused


class Delivered(OrderState):
    name = "DELIVERED"


class Cancelled(OrderState):
    name = "CANCELLED"


class Order:                                      # the context
    def __init__(self, id: int, total: int):
        self.id, self.total, self.state, self.refund = id, total, Placed(), 0

    def move_to(self, new_state: OrderState, refund: int = 0) -> None:
        note = f", refund ₹{refund}" if refund else ""
        print(f"Order {self.id}: {self.state.name} → {new_state.name}{note}")
        self.state, self.refund = new_state, refund

    def accept(self):  self.state.accept(self)
    def pick_up(self): self.state.pick_up(self)
    def deliver(self): self.state.deliver(self)
    def cancel(self):  self.state.cancel(self)
```

Now let's replay three customers' evenings:

```python
early = Order(1001, 672)
early.cancel()                       # changed their mind straight away

cooking = Order(1002, 400)
cooking.accept()
cooking.cancel()                     # the restaurant already started cooking

at_gate = Order(1003, 229)
at_gate.accept()
at_gate.pick_up()
try:
    at_gate.cancel()                 # the Reddit trick
except InvalidAction as e:
    print("Blocked:", e)
at_gate.deliver()
```

```output
Order 1001: PLACED → CANCELLED, refund ₹672
Order 1002: PLACED → PREPARING
Order 1002: PREPARING → CANCELLED, refund ₹200
Order 1003: PLACED → PREPARING
Order 1003: PREPARING → PICKED_UP
Blocked: Can't cancel order 1003: it is PICKED_UP
Order 1003: PICKED_UP → DELIVERED
```

The loophole is closed **structurally**: there's simply no code path that cancels a picked-up order. The refund policy (100% vs. 50%) lives right next to the state it belongs to.

### The lightweight alternative: a transition table

If states only differ in *which moves are allowed*, with no special behaviour, a dictionary is enough:

```python
TRANSITIONS = {
    "PLACED": {"accept": "PREPARING", "cancel": "CANCELLED"},
    "PREPARING": {"pick_up": "PICKED_UP", "cancel": "CANCELLED"},
    "PICKED_UP": {"deliver": "DELIVERED"},
}


def next_status(status: str, action: str) -> str:
    try:
        return TRANSITIONS[status][action]
    except KeyError:
        raise InvalidAction(f"Can't {action} when {status}") from None


print(next_status("PREPARING", "pick_up"))
```

```output
PICKED_UP
```

## 🌍 Where you've seen it

- **TCP connections:** `LISTEN`, `SYN_SENT`, `ESTABLISHED`, `CLOSE_WAIT`. The same packet means different things in each state.
- **A traffic light**, a **vending machine**, an **ATM** ("insert card" only works in the idle state).
- Python libraries **`transitions`** and **`python-statemachine`**, and Django FSM fields.

## ⚠️ When NOT to use it

For two or three states with no special behaviour, an `Enum` plus a transition table is clearer than five classes. Reach for State classes when **behaviour** (not just "allowed or not") differs per state, as with the refund rules here.

## 🧠 Quick check

State and Strategy (Day 17) have the same class diagram. What's the real difference?

<details><summary>Show answer</summary>
<strong>Who chooses.</strong> A Strategy is picked from <em>outside</em> (config, user type, A/B bucket) and usually stays fixed for the operation. A State <em>changes itself</em> as events happen: <code>Placed</code> moves the order to <code>Preparing</code>. Strategies don't know about each other. States know which state comes next.
</details>

## 🏋️ Try it yourself

Add a `RiderAssigned` state between `Preparing` and `PickedUp`. Cancelling in that state should refund 50% **and** pay the rider ₹20 for the wasted trip. How many existing classes did you have to change?

> **Today's takeaway:** When an object's rules depend on its stage, give each stage a class that allows only its legal moves. Illegal transitions stop being bugs you check for, because they become code paths that don't exist.
