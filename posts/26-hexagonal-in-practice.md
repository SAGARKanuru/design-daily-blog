---
title: "Hexagonal in Practice: Contract Tests, and Clean vs Hexagonal vs Onion"
summary: How do you know the in-memory fake behaves like the real database? Contract tests run one test suite against every adapter. Plus the comparison everyone asks for.
topic: Hexagonal Architecture
---

<p class="hook">All 400 tests passed. Production failed on the first order. The in-memory fake returned <code>None</code> for a missing order, and the real database adapter raised an exception. The fake had been lying.</p>

## 📘 The theory

### The problem: fakes that drift from reality

Hexagonal architecture lets you test the core with fakes on every driven port. That's great, until a fake behaves **differently** from the real adapter. Then your fast tests are testing an imaginary system.

### The solution: contract tests

> A **port is a contract**. Every adapter that implements it must honour the same behaviour, not just the same method names.

A **contract test** is a single test suite, written against the port, that you run against **every** adapter: the in-memory fake *and* the real database. If both pass, the fake is trustworthy, and all those fast core tests mean something.

This is Liskov Substitution (Day 4) applied at architecture scale: every adapter must be substitutable for the port.

```text
           contract_tests(make_repo)
             ├── saved orders can be loaded back
             ├── missing order → raises OrderNotFound   ← the rule the fake broke
             └── saving twice updates, doesn't duplicate
                 │                         │
         run with InMemoryRepo      run with SqlRepo
              ✅ fast, every commit       ✅ slower, in CI
```

### Clean vs. Hexagonal vs. Onion

These three get compared constantly. They're **the same core idea**, described by different people with different emphasis:

| | Hexagonal (Cockburn, 2005) | Onion (Palermo, 2008) | Clean (Martin, 2012) |
|---|---|---|---|
| **Picture** | A hexagon with ports on its edges | Concentric layers | Concentric circles |
| **Emphasis** | **Symmetry** of inputs and outputs; tests as adapters | **Domain model** at the centre | **Dependency Rule**; use cases as a named layer |
| **Inside** | "The application" | Domain model → domain services → app services | Entities → use cases |
| **Outside** | Driving and driven adapters | Infrastructure, UI, tests | Interface adapters, frameworks |
| **Shared rule** | Dependencies point **inward**. The core defines interfaces, and the outside implements them. | ← same | ← same |

**The practical answer:** pick the vocabulary your team finds clearest. Many teams use Clean's *layers* (entities, use cases) with Hexagonal's *language* (ports, driving and driven adapters). That's what FoodDash does.

### Benefits and costs of contract tests

| ✅ You gain | ⚠️ You pay |
|---|---|
| Fakes you can trust, so fast tests stay meaningful | A test suite per port |
| Adapter bugs caught before production | Real-adapter runs need infrastructure in CI |
| A clear, executable definition of each port | |

## 🍛 Real-time example: FoodDash

### The situation

FoodDash's `OrderRepository` port has two adapters: `InMemoryOrderRepo` (used in 400 core tests) and `SqlOrderRepo` (production). Here's the bug that got through: the fake returned `None` for a missing order, and the real adapter raised. A core function checked `if order is None:`, which worked with the fake and crashed in production.

### Applying the theory

First, make the contract **explicit** on the port itself:

```python
import sqlite3
from dataclasses import dataclass
from typing import Protocol


@dataclass
class Order:
    id: int
    customer_id: str
    total: int


class OrderNotFound(Exception):
    pass


class OrderRepository(Protocol):
    def save(self, order: Order) -> None:
        """Insert or update. Saving the same id twice must not duplicate."""

    def get(self, order_id: int) -> Order:
        """Return the order, or raise OrderNotFound. Never return None."""

    def count(self) -> int: ...
```

Two adapters. This in-memory one has the bug from the incident:

```python
class BuggyInMemoryRepo:
    def __init__(self):
        self.rows = {}

    def save(self, order):
        self.rows[order.id] = order

    def get(self, order_id):
        return self.rows.get(order_id)            # 🐛 returns None instead of raising

    def count(self):
        return len(self.rows)


class SqlOrderRepo:
    def __init__(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.execute("CREATE TABLE orders (id INTEGER PRIMARY KEY, customer_id TEXT, total INTEGER)")

    def save(self, order):
        self.conn.execute("INSERT OR REPLACE INTO orders VALUES (?, ?, ?)",
                          (order.id, order.customer_id, order.total))

    def get(self, order_id):
        row = self.conn.execute("SELECT id, customer_id, total FROM orders WHERE id = ?",
                                (order_id,)).fetchone()
        if row is None:
            raise OrderNotFound(order_id)
        return Order(*row)

    def count(self):
        return self.conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
```

Now **one** contract suite, parameterised by a factory that creates a fresh adapter:

```python
def contract_tests(make_repo) -> list[str]:
    failures = []

    def check(name, fn):
        try:
            fn(make_repo())
        except AssertionError as e:
            failures.append(f"{name}: {e}")

    def saved_orders_can_be_loaded(repo):
        repo.save(Order(1001, "C42", 672))
        assert repo.get(1001) == Order(1001, "C42", 672), "loaded order differs"

    def missing_order_raises(repo):
        try:
            result = repo.get(9999)
        except OrderNotFound:
            return
        raise AssertionError(f"expected OrderNotFound, got {result!r}")

    def saving_twice_updates(repo):
        repo.save(Order(1001, "C42", 672))
        repo.save(Order(1001, "C42", 700))
        assert repo.count() == 1, f"expected 1 row, found {repo.count()}"
        assert repo.get(1001).total == 700, "update was lost"

    for test in (saved_orders_can_be_loaded, missing_order_raises, saving_twice_updates):
        check(test.__name__, test)
    return failures


for adapter in (BuggyInMemoryRepo, SqlOrderRepo):
    failures = contract_tests(adapter)
    print(f"{adapter.__name__}: {'PASS' if not failures else 'FAIL'}")
    for f in failures:
        print("   ", f)
```

```output
BuggyInMemoryRepo: FAIL
    missing_order_raises: expected OrderNotFound, got None
SqlOrderRepo: PASS
```

The contract caught the lying fake. Fix it, and both adapters are interchangeable:

```python
class InMemoryOrderRepo(BuggyInMemoryRepo):
    def get(self, order_id):
        if order_id not in self.rows:
            raise OrderNotFound(order_id)
        return self.rows[order_id]


print("InMemoryOrderRepo:", "PASS" if not contract_tests(InMemoryOrderRepo) else "FAIL")
```

```output
InMemoryOrderRepo: PASS
```

From now on, the 400 fast core tests run against a fake that's **proven** to behave like production.

### FoodDash's testing strategy, in one picture

```text
  Core tests (hundreds, ms)      drive the core via its driving ports, fakes on every driven port
  Contract tests (per port)      same suite → InMemory adapter (every commit) + real adapter (CI)
  A few end-to-end tests         real HTTP → real core → real DB, just the critical journeys
```

## 🌍 Where you've seen it

- **Pact** and other consumer-driven contract testing tools apply the same idea between microservices.
- **Python's DB-API** test suites check that every database driver behaves the same way.
- **Abstract base test classes** (`class RepoContract:` with `TestSql(RepoContract)` and `TestMemory(RepoContract)`) are the pytest-style way to write the code above.

## ⚠️ When NOT to use it

If a port has only one adapter (no fake, no second implementation), there's nothing to compare. A normal integration test is enough. Contract tests earn their keep when **fakes stand in for real adapters** in a large share of your test suite.

## 🧠 Quick check

Your team argues for a week about whether to call the project "Clean" or "Hexagonal". What's the useful question to ask instead?

<details><summary>Show answer</summary>
"Do all our dependencies point inward, toward the business logic?" That's the rule all three styles share. If the answer is yes, the label doesn't matter much. If it's no, renaming folders won't help. Agree on one vocabulary for the team and move on.
</details>

## 🏋️ Try it yourself

Write a contract suite for the `CustomerNotifier` port from yesterday. What must *every* notifier guarantee? (Ideas: rejects an empty message, never raises on an unknown phone number but reports the failure, the message is stored or sent exactly once.) Run it against a fake and a "console" adapter.

> **Today's takeaway:** A port is a contract. Write one test suite for it and run it against every adapter, so your fakes are proven to behave like production. And remember that Clean, Hexagonal and Onion share the same core rule: dependencies point inward.
