---
title: "Event-Driven Architecture: Surviving Diwali Night When Dispatch Goes Down"
summary: On the busiest night of the year the rider-dispatch service slowed down, and customers couldn't even place orders. Moving from direct calls to events lets each service work at its own pace.
topic: Event-Driven Architecture
---

<p class="hook">Diwali, 8:30 PM, 10× normal orders. The rider-dispatch service starts responding in 20 seconds instead of 200 milliseconds. Checkout calls dispatch directly, so checkout times out too. FoodDash stops taking orders on the most profitable night of the year, because one service was slow.</p>

## 📘 The theory

> **"Event-driven architecture is a software architecture paradigm in which the flow of the program is determined by events: significant changes in state that are published, detected and reacted to."**

**In plain words:** instead of service A **calling** service B and waiting ("please assign a rider"), A **announces** what happened ("an order was placed") to a message broker and moves on. Any service that cares picks the event up, whenever it's ready.

### Key ideas

- **Event:** an immutable record of a fact, in the past tense (`order.placed`). It's the cross-service version of yesterday's domain events.
- **Producer:** publishes events, without knowing who (if anyone) listens.
- **Consumer:** subscribes to the events it cares about and reacts.
- **Broker:** the middleman that stores and delivers events (Kafka, RabbitMQ, AWS SNS/SQS, Google Pub/Sub, Redis Streams). Because it **stores** events, a consumer that's down catches up when it comes back.
- **Three kinds of decoupling:**
  - **Temporal:** producer and consumer don't need to be up at the same time.
  - **Spatial:** they don't need to know each other's address.
  - **Rate:** a slow consumer builds a backlog instead of slowing the producer down.
- **Three event styles** (Martin Fowler):
  - **Event notification:** a thin message ("order 1001 placed"). Consumers call back for the details.
  - **Event-carried state transfer:** the event carries the data consumers need, so there's no callback.
  - **Event sourcing:** events *are* the database (Day 34).

### Choreography vs. orchestration

| | **Choreography** | **Orchestration** |
|---|---|---|
| How | Each service reacts to events and emits new ones. Nobody is in charge. | A central coordinator tells each service what to do, step by step. |
| Like | Dancers who each know their cue | A conductor with an orchestra |
| ✅ | Very loosely coupled, easy to add consumers | The whole flow is visible in one place, and failures are easier to handle |
| ⚠️ | The end-to-end flow is hard to see | The coordinator can become a bottleneck or a "God service" |

### Structure

```text
  BEFORE: synchronous chain (one slow link stalls everything)
   Checkout ──call──► Kitchen ──call──► Dispatch 🐢 ──call──► Notifications
       └──────────── customer waits for ALL of it ─────────────┘

  AFTER: events through a broker (choreography)
   Checkout ──order.placed──► ┌────────┐ ──► Kitchen ──order.ready──► ┐
                              │ BROKER │ ──► Notifications            │
                              │  📬    │ ──► Analytics                │
   Dispatch ◄──order.ready─── └────────┘ ◄────────────────────────────┘
      └──rider.assigned──► broker ──► Notifications
```

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| A slow or down service doesn't stop the others | **Eventual consistency**: things happen "soon", not "now" |
| Add consumers without touching producers | Harder to debug ("where did my event go?"), so you need tracing |
| Absorbs traffic spikes with backlogs | Duplicates and ordering problems (tomorrow's post) |
| Natural audit trail of what happened | Running a broker is real infrastructure work |

## 🍛 Real-time example: FoodDash

### The situation

Checkout called every downstream service in turn:

```python
def checkout(order_id, dispatch_is_slow):
    print(f"order {order_id}: saved")
    print(f"order {order_id}: kitchen notified")
    if dispatch_is_slow:
        raise TimeoutError("dispatch took 20s, so checkout timed out")
    print(f"order {order_id}: rider assigned")


try:
    checkout(1001, dispatch_is_slow=True)
except TimeoutError as e:
    print("Customer sees an error:", e)
```

```output
order 1001: saved
order 1001: kitchen notified
Customer sees an error: dispatch took 20s, so checkout timed out
```

Worse: the order was *saved* and the kitchen *notified*, but the customer saw an error and ordered again. Now there are two biryanis cooking.

### Applying the theory

A tiny in-memory broker, enough to show how a real one behaves. Each subscriber gets its **own queue**, so a slow or offline consumer just builds up a backlog:

```python
import json
from collections import defaultdict, deque


class Broker:
    def __init__(self):
        self.routes = defaultdict(list)          # topic → subscriber names
        self.queues: dict[str, deque] = {}       # one queue per subscriber
        self.handlers, self.online = {}, {}

    def subscribe(self, topic: str, name: str, handler) -> None:
        self.routes[topic].append(name)
        self.queues.setdefault(name, deque())
        self.handlers[name], self.online[name] = handler, True

    def publish(self, topic: str, event: dict) -> None:
        message = json.dumps({"topic": topic, **event})       # events cross the wire as data
        for name in self.routes[topic]:
            self.queues[name].append(message)

    def deliver(self) -> None:
        """Let every online consumer work through its queue (in real life this runs continuously)."""
        progress = True
        while progress:
            progress = False
            for name, queue in self.queues.items():
                if queue and self.online[name]:
                    self.handlers[name](json.loads(queue.popleft()))
                    progress = True
```

Each service only publishes facts and reacts to facts. This is **choreography**:

```python
broker = Broker()


def place_order(order_id: int, customer: str, items: list[str]) -> str:   # checkout service
    broker.publish("order.placed", {"order_id": order_id, "customer": customer, "items": items})
    return f"✅ Order {order_id} placed"                                # returns immediately


def kitchen(e):
    print(f"kitchen: cooking {', '.join(e['items'])} for #{e['order_id']}")
    broker.publish("order.ready", {"order_id": e["order_id"], "customer": e["customer"]})


def dispatch(e):
    print(f"dispatch: rider assigned to #{e['order_id']}")
    broker.publish("rider.assigned", {"order_id": e["order_id"], "customer": e["customer"]})


def notifications(e):
    print(f"notify {e['customer']}: {e['topic']} (#{e['order_id']})")


broker.subscribe("order.placed", "kitchen", kitchen)
broker.subscribe("order.placed", "notifications", notifications)
broker.subscribe("order.ready", "dispatch", dispatch)
broker.subscribe("rider.assigned", "notify-rider", notifications)
```

Now replay Diwali night, with dispatch **completely down**:

```python
broker.online["dispatch"] = False                         # 💥 dispatch is down

print(place_order(1001, "C42", ["Chicken Biryani"]))
print(place_order(1002, "C77", ["Paneer Tikka", "Naan"]))
broker.deliver()
print("dispatch backlog:", len(broker.queues["dispatch"]), "events waiting\n")

broker.online["dispatch"] = True                          # ✅ 15 minutes later it recovers
broker.deliver()
```

```output
✅ Order 1001 placed
✅ Order 1002 placed
kitchen: cooking Chicken Biryani for #1001
notify C42: order.placed (#1001)
kitchen: cooking Paneer Tikka, Naan for #1002
notify C77: order.placed (#1002)
dispatch backlog: 2 events waiting

dispatch: rider assigned to #1001
notify C42: rider.assigned (#1001)
dispatch: rider assigned to #1002
notify C77: rider.assigned (#1002)
```

Customers kept ordering. Kitchens kept cooking. Dispatch caught up from its backlog when it recovered, and **no events were lost**. The analytics team can add a consumer tomorrow without anyone changing checkout.

## 🌍 Where you've seen it

- **Ride-hailing and food apps:** "Your order is being prepared", "rider assigned", "rider is nearby" are all events flowing between services.
- **Kafka at LinkedIn, Uber and Netflix:** billions of events a day between thousands of services.
- **UPI:** the bank debit, the credit and your SMS alert are separate systems reacting to the same transaction.
- **Webhooks:** Stripe's `payment_intent.succeeded` is an event delivered to your server.

## ⚠️ When NOT to use it

If the caller **needs the answer right now** ("is this coupon valid?", "what's the price?"), make a synchronous call. Don't put a broker between two functions in one small app either: Observer (Day 18) is enough. Event-driven architecture pays off when **independent services** must keep working while others are slow or down, and when **many consumers** care about the same facts.

## 🧠 Quick check

Checkout publishes `order.placed` and immediately tells the customer "Order placed ✅". What if the kitchen later rejects the order (it ran out of chicken)?

<details><summary>Show answer</summary>
That's the cost of eventual consistency: the first answer was "accepted for processing", not "guaranteed". The kitchen publishes <code>order.rejected</code>, and other services react: payments refunds, notifications tells the customer, and the app suggests alternatives. Designing these <strong>compensating</strong> flows is part of event-driven design, and it's tomorrow's topic (sagas).
</details>

## 🏋️ Try it yourself

Add an **analytics** consumer that counts orders per item, *without changing* `place_order`, `kitchen` or `dispatch`. Then make it go offline for a while and come back. Does it still count everything?

> **Today's takeaway:** Announce facts instead of making calls, and let each service react at its own pace through a broker. One slow service then means a backlog, not an outage.
