---
title: Welcome to FoodDash: Why Design Matters
summary: Meet the app we'll rebuild together over 35 days, and the 60-line function that's about to cause us a lot of pain.
topic: Start Here
---

<p class="hook">Every design principle you've heard of, from SOLID to Event Sourcing, was invented by someone who was in pain. For the next 35 days, we're going to feel that pain on purpose, one real incident at a time, and watch each principle make it go away.</p>

## 📘 The theory: what "good design" actually means

Before we write any code, here's the one idea that every topic in this series comes back to.

> **"The only way to go fast is to go well."** — Robert C. Martin

Software design is the set of decisions about **where code lives and what it's allowed to know about**. Good design isn't about beauty. It's about one measurable thing: **how expensive is the next change?**

Two forces decide that cost:

| Concept | Meaning | You want it... |
|---|---|---|
| **Cohesion** | How strongly the code *inside* one module belongs together | **High**: everything in the module serves one purpose |
| **Coupling** | How much one module depends on the *details* of another | **Low**: modules talk through small, stable interfaces |

```text
  LOW cohesion + HIGH coupling            HIGH cohesion + LOW coupling
  ┌───────────────────────┐              ┌─────────┐   ┌─────────┐
  │ pricing+payment+SMS+DB│◄──┐          │ Pricing │   │ Payment │
  └───────────────────────┘   │          └────┬────┘   └────┬────┘
        ▲     ▲      ▲        │               └──► interface ◄┘
  every change ripples everywhere          a change stays where it belongs
```

Every principle and pattern ahead is a specific technique for **raising cohesion** or **lowering coupling**:

- **SOLID** shapes classes and interfaces.
- **Design patterns** are proven shapes for recurring problems.
- **Clean / Hexagonal Architecture** applies the same ideas to whole applications.
- **DDD** shapes the code around how the *business* thinks.
- **Event-driven, CQRS and Event Sourcing** apply them across services and over time.

Now let's meet the code we'll be fixing.

## 🍛 Real-time example: FoodDash

FoodDash is a small food-delivery startup in Bengaluru. Customers order from local restaurants. Delivery partners pick up the food on bikes. Payment is by UPI, card or cash on delivery.

The founding engineer shipped the first version over a weekend. Here's the heart of it:

```python
def place_order(customer, restaurant, items, payment_method):
    # 1. validate
    if not items:
        raise ValueError("Cart is empty")
    if not restaurant["open"]:
        raise ValueError(f"{restaurant['name']} is closed")

    # 2. price it
    subtotal = sum(i["price"] * i["qty"] for i in items)
    delivery_fee = 0 if subtotal >= 500 else 40
    gst = round(subtotal * 0.05, 2)
    total = subtotal + delivery_fee + gst

    # 3. take payment
    if payment_method == "upi":
        print(f"Collecting ₹{total} via UPI from {customer['phone']}")
    elif payment_method == "card":
        print(f"Charging card ending {customer['card'][-4:]} ₹{total}")
    elif payment_method == "cod":
        print(f"Cash on delivery: ₹{total}")
    else:
        raise ValueError("Unknown payment method")

    # 4. save it
    order = {"id": 1001, "customer": customer["name"], "total": total, "status": "PLACED"}
    print(f"INSERT INTO orders VALUES {tuple(order.values())}")

    # 5. tell people
    print(f"SMS to {customer['phone']}: Order {order['id']} placed!")
    print(f"Notify {restaurant['name']}: new order {order['id']}")
    return order


customer = {"name": "Asha", "phone": "98450-00000", "card": "4111111111111111"}
restaurant = {"name": "Biryani Junction", "open": True}
items = [{"name": "Chicken Biryani", "price": 320, "qty": 2}]

place_order(customer, restaurant, items, "upi")
```

```output
Collecting ₹672.0 via UPI from 98450-00000
INSERT INTO orders VALUES (1001, 'Asha', 672.0, 'PLACED')
SMS to 98450-00000: Order 1001 placed!
Notify Biryani Junction: new order 1001
```

It works. Customers are happy. Investors are happy. Nothing about this code is "wrong".

### Then the requests start coming in

Here's the founder's Slack channel over the next three months. These are all requests a real delivery company gets.

- "Can we add Wallet payments?" *(Edit `place_order`.)*
- "Free delivery for Gold members." *(Edit `place_order`.)*
- "Send WhatsApp instead of SMS for some users." *(Edit `place_order`.)*
- "We're moving from MySQL to Postgres." *(Edit `place_order`.)*
- "Why can't we unit-test pricing without sending an SMS?" *(Because it's in `place_order`.)*
- "Two devs edited `place_order` at the same time and the merge broke card payments in production."

Every new feature touches the same function. Every change risks breaking something unrelated. Tests are hard to write, so nobody writes them. This is **the pain**, and nearly every topic in this series is a tool for removing some part of it.

## The roadmap

| Days | Topic | The pain it removes |
|---|---|---|
| 2–8 | SOLID, DRY, KISS/YAGNI | One change breaks five things |
| 9–22 | Design patterns (GoF) | Re-solving solved problems, badly |
| 23–26 | Clean & Hexagonal Architecture | Business rules tangled with frameworks and databases |
| 27–30 | Domain-Driven Design | Code that doesn't match how the business talks |
| 31–32 | Event-Driven Architecture | Services that must all be up at once |
| 33–35 | CQRS & Event Sourcing | Reads and writes fighting over one model; lost history |
| 36–47 | **Season 2: System Design**: load balancing, API gateway, caching, replication, sharding, HA, DR, rate limiting, circuit breakers, service discovery | One server, one database and one bad night away from an outage |

## How each post works

Every day you get the same five-part structure, so you always know where you are:

1. **📘 The theory:** the definition, the key concepts, a structure diagram, and the benefits *and* costs.
2. **🍛 A real-time example:** a real FoodDash incident, the "before" code that caused it, and the "after" code that fixes it.
3. **🌍 Where you've seen it:** the same idea in Python, Django and tools you already use.
4. **⚠️ When NOT to use it:** every principle has a cost, and over-applying them is its own kind of mess.
5. **🧠 Quick check + 🏋️ Try it yourself:** one question to test yourself, and one small challenge to make it stick.

All the code is real Python. A test runs every snippet in every post before the site is published, so if a post says the code prints something, it does.

## 🧠 Quick check

In Day 1's `place_order`, is the problem **low cohesion**, **high coupling**, or both?

<details><summary>Show answer</summary>
Both. Cohesion is low because pricing, payments, storage and messaging have nothing in common but share one function. Coupling is high because the business flow depends directly on the details of the SMS vendor, the database and every payment method. Changing any of them means editing, and re-testing, everything.
</details>

## 🏋️ Try it yourself

Before tomorrow, list the **people or teams** who might ask for changes to `place_order`. Keep the list: tomorrow's principle is built on it.

> **Today's takeaway:** Design principles aren't rules to memorise. They're answers to specific pains. Learn the pain first, and the principle will make sense on its own.
