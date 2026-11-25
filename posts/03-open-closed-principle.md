---
title: O is for Open/Closed: Add a Wallet Without Touching Checkout
summary: Product wants a FoodDash Wallet. With an if/elif chain that means editing tested payment code. With OCP it's one new class.
topic: SOLID
---

<p class="hook">Product wants FoodDash Wallet by Friday. The only way to add it is to edit the function that already moves real money for three payment methods. What could go wrong?</p>

## 📘 The theory

> **"Software entities (classes, modules, functions) should be open for extension, but closed for modification."** — Bertrand Meyer, 1988

**In plain words:** you should be able to add new behaviour by writing **new** code, without editing code that already works and is already tested.

### Key ideas

- **Open for extension:** the module's behaviour can grow (new payment method, new report format).
- **Closed for modification:** its source code doesn't need to change for that to happen.
- **How it's done:** find the part that *varies*, hide it behind an **abstraction** (an interface, base class, or just a function signature), and let new variants plug in.
- **The smell it fixes:** an `if/elif` or `match` on a "type" field that keeps growing, often copied into several places.
- **You can't be closed against everything.** Choose the axis of change you actually see coming. That's a judgement call, not a rule.

### What it looks like

```text
  BEFORE                                AFTER
  pay(method):                          Checkout ──uses──► «PaymentMethod»
    if upi:    ...                                            ▲   ▲   ▲   ▲
    elif card: ...    ← edit for                              │   │   │   │
    elif cod:  ...      every new                           UPI Card COD Wallet ← new class,
    elif ???          method                                                    nothing edited
```

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| New features don't risk old features | An abstraction to design up front |
| Smaller, safer PRs | Indirection: "where is the UPI code?" needs one more hop |
| Plugins and third parties can extend you | The wrong abstraction is worse than none |

Let's see it in action.

## 🍛 Real-time example: FoodDash

### The situation

Product wants **FoodDash Wallet**: customers top up ₹1,000 and pay in one tap. Here's today's payment code:

```python
def pay(method, amount, customer):
    if method == "upi":
        return f"UPI collect request for ₹{amount} sent to {customer['upi_id']}"
    elif method == "card":
        return f"Card ending {customer['card'][-4:]} charged ₹{amount}"
    elif method == "cod":
        return f"Collect ₹{amount} in cash at the door"
    else:
        raise ValueError(f"Unsupported payment method: {method}")
```

Adding a wallet means opening this function, which already handles real money for three payment methods, and adding a fourth branch. Next quarter it'll be "Pay Later", then "Meal vouchers". The function grows forever, and each edit risks the branches that already work.

### The fix: one class per payment method

```python
from abc import ABC, abstractmethod


class PaymentMethod(ABC):
    code: str

    @abstractmethod
    def charge(self, amount: float, customer: dict) -> str: ...


class Upi(PaymentMethod):
    code = "upi"

    def charge(self, amount, customer):
        return f"UPI collect request for ₹{amount} sent to {customer['upi_id']}"


class Card(PaymentMethod):
    code = "card"

    def charge(self, amount, customer):
        return f"Card ending {customer['card'][-4:]} charged ₹{amount}"


class CashOnDelivery(PaymentMethod):
    code = "cod"

    def charge(self, amount, customer):
        return f"Collect ₹{amount} in cash at the door"


class Checkout:
    """Closed for modification: this class never changes when a method is added."""

    def __init__(self, methods: list[PaymentMethod]):
        self._methods = {m.code: m for m in methods}

    def pay(self, code: str, amount: float, customer: dict) -> str:
        try:
            method = self._methods[code]
        except KeyError:
            raise ValueError(f"Unsupported payment method: {code}") from None
        return method.charge(amount, customer)


asha = {"id": "C42", "upi_id": "asha@okbank", "card": "4111111111111111"}
checkout = Checkout([Upi(), Card(), CashOnDelivery()])
print(checkout.pay("upi", 672.0, asha))
print(checkout.pay("cod", 229.0, asha))
```

```output
UPI collect request for ₹672.0 sent to asha@okbank
Collect ₹229.0 in cash at the door
```

### Now add the wallet

All we do is write **new** code. `Checkout`, `Upi`, `Card` and `CashOnDelivery` stay exactly as they are:

```python
class FoodDashWallet(PaymentMethod):
    code = "wallet"

    def __init__(self, balances: dict[str, float]):
        self.balances = balances

    def charge(self, amount, customer):
        balance = self.balances.get(customer["id"], 0)
        if balance < amount:
            raise ValueError(f"Wallet balance ₹{balance} is less than ₹{amount}")
        self.balances[customer["id"]] = balance - amount
        return f"Paid ₹{amount} from wallet, ₹{self.balances[customer['id']]} left"


checkout = Checkout([Upi(), Card(), CashOnDelivery(), FoodDashWallet({"C42": 1000.0})])
print(checkout.pay("wallet", 672.0, asha))
```

```output
Paid ₹672.0 from wallet, ₹328.0 left
```

The PR is one new file. Nobody has to re-test card payments, because card code didn't change.

### The Pythonic version

OCP doesn't require classes. A dictionary of functions is extension without modification too:

```python
HANDLERS = {
    "upi": lambda amt, c: f"UPI ₹{amt} → {c['upi_id']}",
    "cod": lambda amt, c: f"Cash ₹{amt}",
}
HANDLERS["paylater"] = lambda amt, c: f"Added ₹{amt} to Pay Later bill"   # extension
print(HANDLERS["paylater"](150.0, asha))
```

```output
Added ₹150.0 to Pay Later bill
```

## 🌍 Where you've seen it

- **Django middleware, Flask blueprints, pytest plugins**: you add behaviour by registering something new, not by editing the framework.
- A **power socket** is closed for modification and open for extension. You don't rewire the house to plug in a new kettle.

## ⚠️ When NOT to use it

You can't make code open to *every* change, and you shouldn't try. Build the extension point **once a second or third variant actually shows up**, not on day one. If FoodDash had only ever had UPI, a plain function would be perfectly fine. Tomorrow's post shows what goes wrong when a new class *claims* to fit the abstraction but doesn't.

## 🧠 Quick check

FoodDash adds "Pay Later". With the new design, which existing files change?

<details><summary>Show answer</summary>
None of the existing payment classes, and not <code>Checkout</code>. You write a new <code>PayLater(PaymentMethod)</code> class and register it where the app is wired together (one line in the list passed to <code>Checkout</code>). That registration line is the only edit, and it's the point of the design.
</details>

## 🏋️ Try it yourself

FoodDash sends order receipts by email today, and soon by WhatsApp and SMS too. Write a `ReceiptChannel` abstraction and two implementations, so adding a third channel needs no edits to the code that sends receipts.

> **Today's takeaway:** When the same `if/elif` keeps growing, turn each branch into its own class or function behind one interface. New features become new code, and old code stays as it was.
