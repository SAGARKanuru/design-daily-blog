---
title: "Composite: Combos Inside Combos on the Menu"
summary: Restaurants want combos, and combos that contain other combos. The Composite pattern lets the cart treat a single dish and a 12-item family feast exactly the same way.
topic: Design Patterns
---

<p class="hook">A Family Feast contains two Biryani Combos, and each combo contains a Gulab Jamun with nuts. Can your allergen warning find nuts three levels deep, without a single <code>if</code>?</p>

## 📘 The theory

> **"Compose objects into tree structures to represent part-whole hierarchies. Composite lets clients treat individual objects and compositions of objects uniformly."** — GoF

**In plain words:** when things can contain other things of the same kind (combos inside combos, folders inside folders), give the single item and the group the **same interface**, so callers never have to ask "is this one thing or a group?".

### Key ideas

- **Component:** the shared interface (`MenuEntry` with `price()` and `contains()`).
- **Leaf:** a single item with no children (`Dish`). It does the work directly.
- **Composite:** a group (`Combo`). It holds children and implements each operation by **delegating to its children** and combining the results (sum, any, all).
- **Recursion does the heavy lifting:** a composite doesn't know or care how deep the tree goes.
- **Uniformity:** client code like `sum(e.price() for e in cart)` works the same for a ₹40 raita and a 12-item feast.

### Structure

```text
                «MenuEntry»
                price(), contains()
                  ▲          ▲
              Dish          Combo ◆──── children: list[MenuEntry]
            (leaf)        (composite)     (can hold Dishes AND other Combos)

   Family Feast
    ├── Biryani Combo
    │    ├── Chicken Biryani
    │    ├── Raita
    │    └── Gulab Jamun 🥜
    ├── Biryani Combo ...
    └── Chicken 65
```

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| One code path for single items and groups | Leaf and composite must share an interface, even where it's awkward |
| Any nesting depth for free | Harder to *restrict* what can go inside what ("no drinks inside drinks") |
| New operations are one method per class | Deep trees can be slow if every call walks the whole tree |

Let's build the menu.

## 🍛 Real-time example: FoodDash

### The situation

Restaurants keep asking for richer menus:

- A **Biryani Combo** = Chicken Biryani + Raita + Gulab Jamun, 10% off.
- A **Family Feast** = 2 × Biryani Combo + Chicken 65 + a 1L soft drink, another 5% off the lot.

The first attempt at pricing:

```python
def price(entry):
    if entry["type"] == "dish":
        return entry["price"]
    elif entry["type"] == "combo":
        total = 0
        for child in entry["children"]:
            if child["type"] == "dish":
                total += child["price"]
            elif child["type"] == "combo":
                ...   # copy the whole block again for combos inside combos?
```

Every function that walks the menu (pricing, kitchen tickets, the "contains nuts?" allergen check, GST breakdown) needs the same `if dish / elif combo` logic, nested as deep as the deepest combo.

### Applying the theory

```python
from abc import ABC, abstractmethod


class MenuEntry(ABC):
    def __init__(self, name: str):
        self.name = name

    @abstractmethod
    def price(self) -> int: ...

    @abstractmethod
    def contains(self, allergen: str) -> bool: ...

    def lines(self, depth: int = 0) -> list[str]:
        return [f"{'  ' * depth}{self.name}  ₹{self.price()}"]


class Dish(MenuEntry):                                   # leaf
    def __init__(self, name: str, price: int, allergens: set[str] | None = None):
        super().__init__(name)
        self._price, self.allergens = price, allergens or set()

    def price(self):
        return self._price

    def contains(self, allergen):
        return allergen in self.allergens


class Combo(MenuEntry):                                  # composite
    def __init__(self, name: str, children: list[MenuEntry], discount_pct: int = 0):
        super().__init__(name)
        self.children, self.discount_pct = children, discount_pct

    def price(self):
        full = sum(child.price() for child in self.children)
        return round(full * (100 - self.discount_pct) / 100)

    def contains(self, allergen):
        return any(child.contains(allergen) for child in self.children)

    def lines(self, depth=0):
        out = super().lines(depth)
        for child in self.children:
            out += child.lines(depth + 1)
        return out
```

`Combo.price()` simply asks each child for its price. It doesn't care whether the child is a dish or another combo. The recursion takes care of any depth.

```python
biryani_combo = Combo("Biryani Combo", [
    Dish("Chicken Biryani", 320),
    Dish("Raita", 40, {"dairy"}),
    Dish("Gulab Jamun", 60, {"dairy", "nuts"}),
], discount_pct=10)

family_feast = Combo("Family Feast", [
    biryani_combo,
    biryani_combo,
    Dish("Chicken 65", 280),
    Dish("Soft Drink 1L", 90),
], discount_pct=5)

print("\n".join(family_feast.lines()))
```

```output
Family Feast  ₹1070
  Biryani Combo  ₹378
    Chicken Biryani  ₹320
    Raita  ₹40
    Gulab Jamun  ₹60
  Biryani Combo  ₹378
    Chicken Biryani  ₹320
    Raita  ₹40
    Gulab Jamun  ₹60
  Chicken 65  ₹280
  Soft Drink 1L  ₹90
```

The cart doesn't need to know what's a combo and what isn't:

```python
cart = [family_feast, Dish("Extra Raita", 40, {"dairy"}), Dish("Lime Soda", 60)]

print("Cart total: ₹", sum(entry.price() for entry in cart), sep="")
print("Warn about nuts?", any(entry.contains("nuts") for entry in cart))
```

```output
Cart total: ₹1170
Warn about nuts? True
```

The allergen warning found the nuts three levels deep, inside a Gulab Jamun inside a Biryani Combo inside the Family Feast, without any special-case code.

## 🌍 Where you've seen it

- **File systems:** a folder contains files and other folders, and `du -sh` works on both.
- **HTML/DOM:** an element contains text and other elements.
- **Org charts, bills of materials, nested comment threads.**
- In Python: `ast` nodes, tkinter widgets and matplotlib figures (axes contain artists that contain artists).

## ⚠️ When NOT to use it

If your data is never more than one level deep (a cart of plain dishes), a flat list is simpler. Composite earns its place once you have **real nesting** and **several operations** (price, allergens, kitchen tickets) that must each walk the tree.

## 🧠 Quick check

How would you add `is_vegetarian()` to the menu tree?

<details><summary>Show answer</summary>
Add it to <code>MenuEntry</code>. <code>Dish</code> returns its own flag. <code>Combo</code> returns <code>all(child.is_vegetarian() for child in self.children)</code>. That's two small methods, and it works for any nesting depth. Notice it's <code>all</code> here and <code>any</code> for allergens: each composite decides how to combine its children.
</details>

## 🏋️ Try it yourself

Add `kitchen_ticket()` that prints only the **dishes** the kitchen must cook, with quantities merged, so two Biryani Combos print "2 × Chicken Biryani" instead of listing it twice.

> **Today's takeaway:** When things nest inside things of the same kind, give the single item and the group the same interface. Every operation then works at any depth without `if leaf / else group` checks.
