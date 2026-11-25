---
title: Factory Method: Bike, E-cycle or Van?
summary: FoodDash now delivers by e-cycle, motorbike and van. Before the vehicle-choosing logic gets copied into five places, we give object creation one home.
topic: Design Patterns
---

<p class="hook">An 18 kg catering order, 1 km away. The ETA screen promised a van. The rider app sent a cyclist. Two copies of "which vehicle?" had quietly drifted apart.</p>

## 📘 The theory

### First: what is a design pattern?

In 1994, four authors, Gamma, Helm, Johnson and Vlissides (the **"Gang of Four"**, or GoF), published *Design Patterns: Elements of Reusable Object-Oriented Software*. They noticed experienced developers solving the same problems the same way, and catalogued **23 patterns**.

A pattern is **not** a library you install. It's a **named, proven shape of a solution** to a recurring problem. Each pattern has four parts: a **name**, the **problem** it solves, the **solution** structure, and the **consequences** (trade-offs). The name alone is valuable: "use a Strategy here" says in four words what would otherwise take a whiteboard session.

| Family | Question it answers | We'll cover |
|---|---|---|
| **Creational** | How are objects created? | Factory Method, Builder, Singleton |
| **Structural** | How do objects fit together? | Adapter, Decorator, Facade, Composite, Proxy |
| **Behavioural** | How do objects share responsibility? | Strategy, Observer, Command, State, Template Method, Chain of Responsibility |

### The Factory Method pattern

> **"Define an interface for creating an object, but let subclasses decide which class to instantiate. Factory Method lets a class defer instantiation to subclasses."** — GoF

**In plain words:** don't scatter `SomeClass()` calls, and the decisions about *which* class to create, all over your code. Put that decision in one method or function that callers ask instead.

### Key ideas

- **Product:** the interface of the things being created (`Vehicle`).
- **Concrete products:** the actual classes (`ECycle`, `Motorbike`, `Van`).
- **Creator:** the class with the factory method (`create_vehicle()`) and the workflow that uses it.
- **Concrete creators:** subclasses that override the factory method to choose a product.
- **Simple Factory** (a single function with the `if`s) isn't an official GoF pattern, but it's the most common form in Python, where functions are first-class.
- **Abstract Factory** is a sibling pattern: one object that creates a whole *family* of related products that must match.

### Structure

```text
        Creator                                    «Product»
   ┌──────────────────────┐   creates      ┌──────────────┐
   │ dispatch(order)      │ ─────────────► │ Vehicle      │
   │ create_vehicle() ◄─┐ │                └──────────────┘
   └────────────────────│─┘                  ▲    ▲     ▲
           ▲            │ abstract           │    │     │
   ┌───────┴────────┐   │              ECycle Motorbike Van
   FoodDelivery   CateringDelivery
   (overrides create_vehicle to pick the product)
```

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| One home for creation rules, so copies can't disagree | Another layer between caller and constructor |
| Callers depend on `Vehicle`, not concrete classes (DIP) | Subclass explosion if overused (GoF form) |
| New products without touching callers (OCP) | |

Now let's watch the drift happen at FoodDash.

## 🍛 Real-time example: FoodDash

### The situation

FoodDash adds two vehicles: **e-cycles** for short hops in dense areas, and **vans** for catering orders. Now three parts of the codebase each pick a vehicle:

```python
def pick_vehicle_for_eta(order):        # in the ETA service
    if order["weight_kg"] > 15:
        return "van"
    return "ecycle" if order["distance_km"] <= 2 else "bike"


def pick_vehicle_for_rider_app(order):  # in the rider app backend: slightly different!
    if order["distance_km"] <= 2:
        return "ecycle"
    return "van" if order["weight_kg"] > 20 else "bike"
```

The two copies have already drifted apart: 15 kg versus 20 kg, and the checks run in a different order. A 3 kg order going 1 km gets an e-cycle in both. A 18 kg order going 1 km gets a **van** ETA but an **e-cycle** rider. That's a real bug and a very unhappy cyclist.

### Step 1: a simple factory (the most common form in Python)

```python
from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class Order:
    id: int
    distance_km: float
    weight_kg: float


class Vehicle(ABC):
    speed_kmph: float

    @abstractmethod
    def describe(self) -> str: ...

    def eta_minutes(self, km: float) -> int:
        return round(km / self.speed_kmph * 60)


class ECycle(Vehicle):
    speed_kmph = 12
    def describe(self): return "e-cycle"


class Motorbike(Vehicle):
    speed_kmph = 25
    def describe(self): return "motorbike"


class Van(Vehicle):
    speed_kmph = 20
    def describe(self): return "van"


def create_vehicle(order: Order) -> Vehicle:
    """The ONE place that decides which vehicle an order gets."""
    if order.weight_kg > 15:
        return Van()
    if order.distance_km <= 2:
        return ECycle()
    return Motorbike()


for o in [Order(1, 1.5, 2), Order(2, 6, 3), Order(3, 8, 40), Order(4, 1, 18)]:
    v = create_vehicle(o)
    print(f"Order {o.id}: {v.describe()}, ETA {v.eta_minutes(o.distance_km)} min")
```

```output
Order 1: e-cycle, ETA 8 min
Order 2: motorbike, ETA 14 min
Order 3: van, ETA 24 min
Order 4: van, ETA 3 min
```

Both the ETA service and the rider app now call `create_vehicle`. They can't disagree any more.

### Step 2: the GoF Factory Method (when the *creator* varies too)

FoodDash launches **FoodDash Catering**, which always uses vans. The dispatch steps are the same for both businesses, but the vehicle choice differs. The GoF version leaves creation to a method that subclasses override:

```python
class DeliveryService(ABC):
    @abstractmethod
    def create_vehicle(self, order: Order) -> Vehicle:   # ← the factory method
        ...

    def dispatch(self, order: Order) -> str:             # shared workflow
        vehicle = self.create_vehicle(order)
        eta = vehicle.eta_minutes(order.distance_km)
        return f"{type(self).__name__}: order {order.id} by {vehicle.describe()}, {eta} min"


class FoodDelivery(DeliveryService):
    def create_vehicle(self, order):
        return create_vehicle(order)


class CateringDelivery(DeliveryService):
    def create_vehicle(self, order):
        return Van()


print(FoodDelivery().dispatch(Order(5, 1.0, 1)))
print(CateringDelivery().dispatch(Order(6, 1.0, 1)))
```

```output
FoodDelivery: order 5 by e-cycle, 5 min
CateringDelivery: order 6 by van, 3 min
```

`dispatch` never names a concrete vehicle class. Adding "FoodDash Grocery" with its own vehicles is one new subclass.

### Its sibling: Abstract Factory

When you need a whole **family** of related objects that must match, use an Abstract Factory. Say FoodDash expands to Dubai: you need an *Indian* tax calculator + payment gateway + address formatter, or a *UAE* set, and never a mix. One `IndiaFactory` / `UaeFactory` object hands out all three.

## 🌍 Where you've seen it

- `logging.getLogger("orders")` decides whether to create a logger or return an existing one.
- `datetime.fromisoformat(...)`, `dict.fromkeys(...)`: "alternate constructor" classmethods are factories.
- Django's `get_user_model()` returns whichever user class the project configured.

## ⚠️ When NOT to use it

If there's one class and one place that creates it, just call the constructor. A factory earns its place when **the choice of class is a business rule** (like "over 15 kg means a van") that more than one caller needs.

## 🧠 Quick check

What's the difference between a **Factory Method** and an **Abstract Factory**?

<details><summary>Show answer</summary>
A Factory Method creates <strong>one</strong> product and lets subclasses pick which class (e.g. which <code>Vehicle</code>). An Abstract Factory is an object that creates a <strong>family</strong> of related products that must go together (e.g. India's tax calculator + payment gateway + address format, versus the UAE's set).
</details>

## 🏋️ Try it yourself

FoodDash wants **drone delivery** for orders under 2 kg within 3 km, in Whitefield only. Add it in two ways: (1) by changing only `create_vehicle()`, and (2) as a new `DroneDelivery` creator. Which feels right, and why?

> **Today's takeaway:** When choosing *which class* to create is a business decision, give that decision a single home: a factory function in most cases, or an overridable factory method when the creator itself varies.
