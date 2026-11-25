---
title: "Facade: One Call to Onboard a Restaurant"
summary: Getting a restaurant live means a licence check, a bank verification, geocoding, a menu import and a directory entry. The sales app shouldn't have to know all that. A Facade gives it one simple door.
topic: Design Patterns
---

<p class="hook">Three restaurants went live with the wrong bank accounts, and their payouts bounced. A script had copied the five-step onboarding sequence and forgotten one step.</p>

## 📘 The theory

> **"Provide a unified interface to a set of interfaces in a subsystem. Facade defines a higher-level interface that makes the subsystem easier to use."** — GoF

**In plain words:** when doing one thing takes many calls to many subsystems in the right order, give callers one simple front door that does it all.

### Key ideas

- **Subsystem classes:** the specialists that do the real work (licence check, bank check, geocoding, menu import).
- **Facade:** knows *which* specialists to call and *in what order*. It **coordinates**, but doesn't contain their logic.
- **Clients:** use the facade for the common path. Advanced clients can still use the subsystems directly, because the facade doesn't hide them.
- **Reduces coupling:** clients depend on one facade instead of five subsystems, so the subsystems can be reorganised without breaking clients.
- **Not a God object:** if the facade starts holding business rules of its own, it has gone too far.

### Structure

```text
   Sales app ─┐
   Support ───┼──► RestaurantOnboarding.onboard()   (the facade)
   Bulk import┘          │
                         ├──► FssaiRegistry.verify()
                         ├──► BankVerifier.penny_drop()
                         ├──► GeoService.geocode()
                         ├──► MenuImporter.parse()
                         └──► PartnerDirectory.create()
```

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| Simple API for the common case | One more layer |
| Steps can't be skipped or reordered by callers | Risk of growing into a God object |
| Subsystems can change without breaking callers | Can hide useful subsystem options if overused |

Let's onboard a restaurant.

## 🍛 Real-time example: FoodDash

### The situation

FoodDash's field sales team signs up 40 restaurants a day from a tablet app. To get one restaurant live, the backend has to:

1. Verify its **FSSAI food licence** (14 digits, valid).
2. Do a **penny-drop** bank check (send ₹1 to make sure the account exists).
3. **Geocode** the address so riders can find it.
4. **Import the menu** from the CSV the owner emailed.
5. Create the **partner record**.

At first, the sales app called all five services itself. Then the partner-support app needed onboarding too, and copied the sequence. Then a bulk-import script copied it again, but forgot the bank check. Three restaurants went live with wrong bank accounts, and their payouts bounced.

### Applying the theory

```python
class FssaiRegistry:
    def verify(self, licence_no: str) -> bool:
        return licence_no.isdigit() and len(licence_no) == 14


class BankVerifier:
    def penny_drop(self, account: str, ifsc: str) -> bool:
        print(f"₹1 sent to {account} ({ifsc})")
        return True


class GeoService:
    def geocode(self, address: str) -> tuple[float, float]:
        return (12.9250, 77.5938)          # a real system would call a maps API


class MenuImporter:
    def parse(self, csv_text: str) -> list[tuple[str, int]]:
        rows = (line.split(",") for line in csv_text.strip().splitlines())
        return [(name.strip(), int(price)) for name, price in rows]


class PartnerDirectory:
    def __init__(self):
        self.next_id = 501

    def create(self, name, location, menu) -> str:
        pid, self.next_id = f"R{self.next_id}", self.next_id + 1
        return pid


class RestaurantOnboarding:                 # ← the facade
    def __init__(self, fssai, bank, geo, menus, directory):
        self.fssai, self.bank, self.geo = fssai, bank, geo
        self.menus, self.directory = menus, directory

    def onboard(self, app: dict) -> str:
        if not self.fssai.verify(app["fssai"]):
            raise ValueError("Invalid FSSAI licence")
        if not self.bank.penny_drop(app["account"], app["ifsc"]):
            raise ValueError("Bank verification failed")
        location = self.geo.geocode(app["address"])
        menu = self.menus.parse(app["menu_csv"])
        pid = self.directory.create(app["name"], location, menu)
        print(f"{app['name']} is live as {pid} with {len(menu)} dishes")
        return pid
```

Every caller (the sales app, the support app, the bulk importer) now makes **one** call, and none of them can skip a step:

```python
onboarding = RestaurantOnboarding(
    FssaiRegistry(), BankVerifier(), GeoService(), MenuImporter(), PartnerDirectory()
)

onboarding.onboard({
    "name": "Udupi Grand",
    "fssai": "11223344556677",
    "account": "001234567",
    "ifsc": "HDFC0000123",
    "address": "Jayanagar 4th Block, Bengaluru",
    "menu_csv": "Idli,60\nVada,50\nMasala Dosa,90",
})

try:
    onboarding.onboard({"name": "Shady Snacks", "fssai": "123", "account": "", "ifsc": "",
                        "address": "", "menu_csv": ""})
except ValueError as e:
    print("Rejected:", e)
```

```output
₹1 sent to 001234567 (HDFC0000123)
Udupi Grand is live as R501 with 3 dishes
Rejected: Invalid FSSAI licence
```

### Facade vs. a "God object"

A facade **coordinates**. It doesn't **do** the work. Notice that `RestaurantOnboarding` has no licence-checking logic, no geocoding and no CSV parsing. If your facade starts growing business rules of its own, it's turning back into Day 1's `place_order`.

The subsystems stay public. An admin tool that only needs to re-geocode a restaurant can call `GeoService` directly.

### Facade vs. Adapter

They're both wrappers, but they have different goals:

| | Adapter (Day 12) | Facade (today) |
|---|---|---|
| Wraps | **one** object | **many** objects |
| Goal | make it fit an interface you already have | make a complex workflow simple to use |

## 🌍 Where you've seen it

- **`requests.get(url)`** hides connection pools, retries, TLS, redirects and encoding behind one call.
- **`shutil.copytree`** is a facade over many `os` calls.
- A hotel **reception desk**: you ask once, and they coordinate housekeeping, billing and the kitchen.

## 🧠 Quick check

The product team asks for: "If the restaurant is in a mall, skip geocoding and use the mall's stored location." Where should that rule go: in the facade or in `GeoService`?

<details><summary>Show answer</summary>
In <code>GeoService</code> (or a small new <code>LocationResolver</code> it uses). How to find a restaurant's location is geocoding knowledge. The facade should keep calling <code>geocode()</code> and stay a coordinator. Adding the rule to the facade is how facades turn into God objects.
</details>

## 🏋️ Try it yourself

Design an `OffboardRestaurant` facade: settle pending payouts, hide the menu, cancel open orders with refunds, and archive the partner record. What order must the steps run in, and why?

> **Today's takeaway:** When callers must run several subsystems in the right order, give them one front door that does it. Each caller's code gets simpler, and no caller can forget a step.
