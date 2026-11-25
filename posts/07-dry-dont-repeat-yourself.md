---
title: DRY: Three GST Calculations, Three Different Answers
summary: The checkout, the invoice and the refund each worked out GST on their own, and a customer noticed they disagreed. DRY is about knowledge, not about lines that look alike.
topic: DRY & KISS
---

<p class="hook">A customer tweeted three different totals for the same order: ₹349.65, ₹350, and ₹349.65000000000003. All three came from FoodDash. Who was right?</p>

## 📘 The theory

> **"Every piece of knowledge must have a single, unambiguous, authoritative representation within a system."** — Andy Hunt & Dave Thomas, *The Pragmatic Programmer*, 1999

**In plain words:** each business rule should be written down in exactly one place. When the rule changes, you change it once.

### Key ideas

- **DRY is about knowledge, not text.** Two identical-looking lines aren't necessarily a DRY violation. Two *different-looking* implementations of the same rule (like three ways to calculate GST) are.
- **Single source of truth (SSOT):** one authoritative place for each rule, constant or schema. Everything else refers to it.
- **Incidental duplication:** two things that happen to look the same today but represent different knowledge. Merging them is a mistake, because they'll need to change independently.
- **Rule of three:** wait until you've seen something three times before you extract it. By then you know what really varies.
- **WET** ("Write Everything Twice") is the jokey opposite. **AHA** ("Avoid Hasty Abstractions") is the counterweight.

### What it looks like

```text
  BEFORE (3 copies of one rule, already drifted)   AFTER (one source of truth)
    checkout.py   subtotal + round(x*0.05, 2)        checkout.py ─┐
    invoice.py    round(x * 1.05)                    invoice.py  ─┼──► pricing.gst_on()
    refunds.py    x * 1.05                           refunds.py  ─┘
```

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| A rule change is one edit, not a hunt | A shared dependency that many modules rely on |
| No "which number is right?" bugs | Over-DRYing couples unrelated code |
| | A wrong shared abstraction needs flags like `is_refund=True` to cope |

Let's sort out that tweet.

## 🍛 Real-time example: FoodDash

### The situation

A customer tweets a screenshot: *"Paid ₹349.65 at checkout, my invoice says ₹350, and my refund was ₹349.65000000000003. Which one is it, FoodDash?"*

The team searches the codebase and finds GST being calculated in three places:

```python
def checkout_total(subtotal):          # written by the checkout team
    return subtotal + round(subtotal * 0.05, 2)


def invoice_total(subtotal):           # written by the finance team
    return round(subtotal * 1.05)


def refund_amount(subtotal):           # written by the support-tools team
    return subtotal * 1.05


for fn in (checkout_total, invoice_total, refund_amount):
    print(f"{fn.__name__:15} {fn(333)}")
```

```output
checkout_total  349.65
invoice_total   350
refund_amount   349.65000000000003
```

Three teams, three versions of the same rule, three answers. When the GST rate changes, someone will update two of them and forget the third.

### The fix: one source of truth for money

While we're at it, we'll stop using `float` for money. Floats can't represent 0.05 exactly, which is where the `...00000000003` came from. Use `Decimal`:

```python
from decimal import Decimal, ROUND_HALF_UP

PAISA = Decimal("0.01")
GST_RATE = Decimal("0.05")


def gst_on(subtotal: Decimal) -> Decimal:
    """The one place FoodDash calculates GST."""
    return (subtotal * GST_RATE).quantize(PAISA, rounding=ROUND_HALF_UP)


def total_with_gst(subtotal: Decimal) -> Decimal:
    return subtotal + gst_on(subtotal)


# all three features now call the same rule
checkout = invoice = refund = total_with_gst
subtotal = Decimal("333")
print(checkout(subtotal), invoice(subtotal), refund(subtotal))
```

```output
349.65 349.65 349.65
```

When the GST rate changes, there's one line to edit and one function to test.

### The trap: duplication that only *looks* the same

A keen developer spots this and wants to "DRY it up":

```python
DELIVERY_FEE = 40        # what the customer pays for delivery
RIDER_BASE_PAYOUT = 40   # what FoodDash pays the rider per trip
```

Same number, so merge them into one constant, right? **No.** These are two different pieces of knowledge that happen to be equal today. Marketing will drop the delivery fee to ₹20 for a festival sale, and riders must still get ₹40. If the two were merged, that sale would silently cut every rider's pay.

This is called **incidental duplication**. Ask: *"If one changes, must the other change too?"* If the answer is no, they aren't duplicates.

### Practical rules

- **Rule of three:** the first time, just write it. The second time, notice the repetition. The third time, extract it. Two cases rarely tell you enough about the right abstraction.
- **DRY applies beyond code.** If the GST rate is in the code *and* a config file *and* the analytics SQL, that's duplication too.
- **A wrong abstraction costs more than duplication.** If you merged two things and now pass `is_refund=True, skip_rounding=False` flags around to tell them apart, un-merge them.

## 🌍 Where you've seen it

- A single **price list** taped in a kitchen, instead of each waiter remembering prices.
- Django's model definition drives the database schema, admin forms and validation from one place.

## 🧠 Quick check

The customer app and the restaurant app both define `MAX_ITEMS_PER_ORDER = 25`. Should you merge them into one shared constant?

<details><summary>Show answer</summary>
Ask: "If one changes, must the other change too?" If 25 is one business rule ("an order can't have more than 25 items") that both apps must enforce, then yes: put it in one place. If the restaurant app's 25 is really "how many items fit on a kitchen ticket", it's different knowledge that happens to be equal, so leave them separate.
</details>

## 🏋️ Try it yourself

Search a codebase you know for a magic number that appears in more than one place (`0.18`, `500`, `86400`). For each place, decide: **same knowledge** (merge it) or **coincidence** (name each one separately so the difference is obvious)?

> **Today's takeaway:** Put each business rule in exactly one place, especially money rules. But only merge things that change *together*. Two values that happen to be equal today aren't duplicates.
