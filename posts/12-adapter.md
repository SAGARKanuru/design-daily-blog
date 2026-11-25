---
title: "Adapter: Two Payment Gateways, One Interface"
summary: The main payment gateway went down during a cricket final. Adapters let FoodDash fail over to a second gateway with a completely different API.
topic: Design Patterns
---

<p class="hook">Cricket final, second innings break, 8× normal traffic, and the payment gateway starts timing out. The backup gateway is ready, but its API looks nothing like the first one.</p>

## 📘 The theory

> **"Convert the interface of a class into another interface clients expect. Adapter lets classes work together that couldn't otherwise because of incompatible interfaces."** — GoF

**In plain words:** like a travel plug adapter. Your laptop charger (the client) and the foreign wall socket (the third-party code) don't change. A small piece in between makes them fit.

### Key ideas

- **Target:** the interface your code wants to use, in *your* terms (`PaymentGateway.collect(amount, upi_id)`).
- **Adaptee:** the existing class with an incompatible interface, usually third-party code you can't change (`QuickPaySDK.pay(rupees_str, upi_handle)`).
- **Adapter:** implements the Target by translating calls into the Adaptee's API: renaming methods, converting units (rupees ↔ paise), and reshaping results.
- **Object adapter** (wraps an instance, the usual choice) vs. **class adapter** (inherits from the adaptee, rarely a good idea).
- **Anti-corruption layer:** adapters keep a vendor's vocabulary from leaking into your domain. We'll meet this idea again in DDD.

### Structure

```text
   Checkout ──► «PaymentGateway»          (our interface, our language)
                  collect(amount, upi_id)
                     ▲               ▲
          PaywiseAdapter       QuickPayAdapter       (translators)
                │                     │
                ▼                     ▼
          PaywiseClient          QuickPaySDK          (third-party, unchangeable)
          create_payment(paise)  pay("672.00")
```

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| Vendor changes touch one class | One small class per integration |
| Failover and multi-vendor become a loop | Lowest-common-denominator interfaces can hide vendor features |
| Business code speaks your language | |

Here's how FoodDash survived the final.

## 🍛 Real-time example: FoodDash

### The situation

It's the cricket final. Order volume is 8× normal. At the second innings break, the main payment gateway, **Paywise**, starts timing out. FoodDash has a contract with a backup gateway, **QuickPay**, but the two SDKs look nothing alike:

| | Paywise SDK | QuickPay SDK |
|---|---|---|
| Method | `create_payment(amount_paise, vpa)` | `pay(rupees, upi_handle)` |
| Amount | integer **paise** (`67200`) | **string** rupees (`"672.00"`) |
| Result | `{"status": "captured", "pid": ...}` | `(True, "QP-...")` tuple |

Our checkout code calls Paywise directly, all over the place. Switching gateways tonight means editing dozens of call sites.

### Applying the theory

First we define the interface **we** want, in our own terms (rupees as `Decimal`, a clear result object). Then we write one adapter per vendor that translates.

```python
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol


# ── Third-party SDKs: we can't change these ───────────────────────────────
class PaywiseClient:
    def __init__(self, healthy: bool = True):
        self.healthy = healthy

    def create_payment(self, amount_paise: int, vpa: str) -> dict:
        if not self.healthy:
            return {"status": "failed", "error": "GATEWAY_TIMEOUT"}
        return {"status": "captured", "pid": f"pw_{amount_paise}"}


class QuickPaySDK:
    def pay(self, rupees: str, upi_handle: str) -> tuple[bool, str]:
        return True, f"QP-{upi_handle.split('@')[0].upper()}-{rupees}"


# ── Our interface, in our language ────────────────────────────────────────
@dataclass
class PaymentResult:
    ok: bool
    reference: str


class PaymentGateway(Protocol):
    def collect(self, amount: Decimal, upi_id: str) -> PaymentResult: ...


# ── Adapters: the only code that knows each vendor's quirks ───────────────
class PaywiseAdapter:
    def __init__(self, client: PaywiseClient):
        self.client = client

    def collect(self, amount, upi_id):
        resp = self.client.create_payment(int(amount * 100), vpa=upi_id)
        return PaymentResult(resp["status"] == "captured", resp.get("pid") or resp["error"])


class QuickPayAdapter:
    def __init__(self, sdk: QuickPaySDK):
        self.sdk = sdk

    def collect(self, amount, upi_id):
        ok, ref = self.sdk.pay(f"{amount:.2f}", upi_handle=upi_id)
        return PaymentResult(ok, ref)
```

Since both adapters fit the same interface, failover is just a loop:

```python
def collect_with_failover(gateways: list[PaymentGateway], amount: Decimal, upi_id: str) -> PaymentResult:
    for gw in gateways:
        result = gw.collect(amount, upi_id)
        print(f"{type(gw).__name__}: {'OK' if result.ok else 'FAILED'} ({result.reference})")
        if result.ok:
            return result
    raise RuntimeError("All gateways failed")


gateways = [PaywiseAdapter(PaywiseClient(healthy=False)), QuickPayAdapter(QuickPaySDK())]
collect_with_failover(gateways, Decimal("672.00"), "asha@okbank")
```

```output
PaywiseAdapter: FAILED (GATEWAY_TIMEOUT)
QuickPayAdapter: OK (QP-ASHA-672.00)
```

Checkout never knew which gateway answered. The payments team can add a third gateway next month with one new adapter class.

### Why this matters more than it looks

Adapters are also **anti-corruption layers**, a DDD idea we'll meet later. They stop a vendor's vocabulary (paise, `vpa`, `pid`) from leaking into your business code. If Paywise's v3 API renames everything, exactly one class changes.

This is also how Day 6's Dependency Inversion works in practice: **our** code owns `PaymentGateway`, and adapters plug vendor SDKs into it.

## 🌍 Where you've seen it

- **Database drivers:** Python's DB-API (PEP 249) lets the same `cursor.execute()` code talk to PostgreSQL, MySQL or SQLite.
- **`io.TextIOWrapper`** adapts a byte stream into a text stream.
- Every **"integration"** at a company: Slack, Stripe, Google Maps. Wrap them, don't scatter them.

## ⚠️ When NOT to use it

If you control both sides, just change the interface instead of adapting it. And if you'll only ever have one vendor with a sane API, a thin wrapper is fine; don't build a big abstraction for a hypothetical second one (Day 8, YAGNI). FoodDash needed the adapter because the second vendor was **real**.

## 🧠 Quick check

Should the `PaymentResult` returned by adapters include Paywise's raw `pid` field name?

<details><summary>Show answer</summary>
No. The adapter's job is to translate into <em>your</em> vocabulary, so it returns a neutral <code>reference</code>. If <code>pid</code> leaked into the result, business code would start depending on Paywise's naming, and the anti-corruption layer would have a hole in it.
</details>

## 🏋️ Try it yourself

FoodDash's maps vendor returns distances in **metres** as a string (`"4700"`), while a new vendor returns **miles** as a float. Write a `DistanceService` target interface (in km) and both adapters.

> **Today's takeaway:** Define the interface in your own business terms, and write one small adapter per outside system to translate into it. Vendor quirks stay at the edges, and swapping vendors becomes a config change.
