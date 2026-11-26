---
title: "When to Use CQRS and Event Sourcing (and When Not To): FoodDash's Final Architecture Review"
summary: The team wants Event Sourcing everywhere after last week. The final post is a decision guide for CQRS and ES, plus the full map of everything we've built in 35 days.
topic: CQRS & Event Sourcing
---

<p class="hook">After the wallet fix, an excited engineer proposed: "Let's event-source <em>everything</em>! Menus, user profiles, the restaurant FAQ page..." The CTO's reply became the most-shared Slack message in FoodDash history: "Show me which problem it solves in each one."</p>

## 📘 The theory

### The most important rule

> **"CQRS is not a top-level architecture... It should be applied within a bounded context, not across the entire system."** — Greg Young (paraphrased), who coined CQRS

Every pattern in this series is a **tool for a specific pain**. CQRS and Event Sourcing fix *expensive* pains, and they're also *expensive* to adopt, so the bar is higher. Decide **per bounded context** (Day 27), never for the whole company.

### Use CQRS when...

| ✅ Signals | ❌ Counter-signals |
|---|---|
| Reads and writes have **very different shapes** (writes are small and transactional, reads are wide aggregations) | Screens map closely to tables (CRUD) |
| Read and write **loads differ a lot** (100:1), so you want to scale them separately | An index or a cached query solves the slowness |
| **Many different views** of the same data (dashboard, history, search, analytics) | Users must see their write reflected immediately everywhere, and you can't design around it |
| Complex write-side rules you want to keep free of read concerns | Small team, simple domain |

### Use Event Sourcing when...

| ✅ Signals | ❌ Counter-signals |
|---|---|
| **History is the business:** money, ledgers, wallets, inventory, compliance | Only the current state matters (profile picture, menu text) |
| You need to **explain, audit or dispute** past states | Strong "right to be forgotten" needs with no plan for crypto-shredding |
| You want **time travel** or new projections over all of history | The team is new to events, CQRS and eventual consistency |
| The domain is naturally a stream of events (a delivery's GPS trail, a trade log) | Lots of ad-hoc querying of current state, with no CQRS planned |

### The cost ladder

Climb only as far as the pain requires:

```text
   💰💰💰💰  Event Sourcing + CQRS + async projections      wallets, ledgers
   💰💰💰    CQRS with async read models via events         dashboards, feeds, search
   💰💰      Domain events + outbox, one model              ordering, dispatch
   💰        DDD aggregates + Hexagonal ports               any core domain with real rules
   ·        Plain CRUD with your framework (Django/Rails)   menus, settings, CMS pages
   ─────────────────────────────────────────────────────
   Start at the bottom. Move up one rung when a REAL pain appears (KISS & YAGNI, Day 8).
```

### Red flags in a design review

- "We'll use Event Sourcing **for consistency** across the company." (It's a per-context choice.)
- "CQRS means we **need** two databases." (Separate models can share one database.)
- "Event Sourcing means we can **skip** schema design." (Event schemas are forever.)
- "We'll be **eventually consistent** everywhere" without a UX plan for the lag.

## 🍛 Real-time example: FoodDash

### The situation

FoodDash's architecture review. Five bounded contexts are on the table, and the "event-source everything" proposal is waiting for an answer.

### Applying the theory

The team writes the decision guide down as code, so every new context gets the same questions:

```python
from dataclasses import dataclass


@dataclass
class BoundedContext:
    name: str
    complex_rules: bool                 # real invariants (Day 29), not just validation
    other_contexts_react: bool          # do other teams need to know when things change?
    reads_differ_from_writes: bool      # very different shapes or loads?
    history_is_the_business: bool       # disputes, audits, money?


def recommend(ctx: BoundedContext) -> str:
    if not any([ctx.complex_rules, ctx.other_contexts_react,
                ctx.reads_differ_from_writes, ctx.history_is_the_business]):
        return "Plain CRUD with the framework. Nothing to fix here."
    parts = ["DDD aggregates + Hexagonal ports" if ctx.complex_rules else "Thin service layer"]
    if ctx.other_contexts_react:
        parts.append("domain events via outbox")
    if ctx.history_is_the_business:
        parts.append("Event Sourcing")
    if ctx.reads_differ_from_writes or ctx.history_is_the_business:
        parts.append("CQRS read models")
    return " + ".join(parts)


fooddash = [
    BoundedContext("Menu management", False, False, False, False),
    BoundedContext("Ordering", True, True, False, False),
    BoundedContext("Restaurant dashboard", False, False, True, False),
    BoundedContext("Rider dispatch", True, True, True, False),
    BoundedContext("Wallet", True, True, False, True),
]

for ctx in fooddash:
    print(f"{ctx.name:<21} → {recommend(ctx)}")
```

```output
Menu management       → Plain CRUD with the framework. Nothing to fix here.
Ordering              → DDD aggregates + Hexagonal ports + domain events via outbox
Restaurant dashboard  → Thin service layer + CQRS read models
Rider dispatch        → DDD aggregates + Hexagonal ports + domain events via outbox + CQRS read models
Wallet                → DDD aggregates + Hexagonal ports + domain events via outbox + Event Sourcing + CQRS read models
```

Only **one** of the five contexts gets Event Sourcing, the one where customers dispute money. Menus stay boring CRUD, on purpose. That's the answer to the CTO's question.

### FoodDash's final architecture

Here's everything we built over 35 days, in one picture:

```text
  ┌──────────────────────────────── FoodDash ───────────────────────────────────┐
  │                                                                             │
  │  MENU (CRUD)        ORDERING (DDD+Hex)       DISPATCH (DDD+Hex+CQRS)        │
  │  Django admin       GroupCart aggregate      live rider map read model      │
  │                     State: order lifecycle   Strategy: fees, Factory: vehicle│
  │                            │ outbox                  ▲                      │
  │                            ▼                         │                      │
  │                  ════════ BROKER: order.placed, order.ready ... ════════    │
  │                            │                         │                      │
  │                            ▼                         ▼                      │
  │  WALLET (Event Sourced)        DASHBOARD (CQRS)        NOTIFICATIONS        │
  │  append-only ledger            projections             Decorator: retry,    │
  │  Money value objects           per restaurant          dedup; Adapter: SMS  │
  │                                                                             │
  │  Inside every service: SOLID classes · DRY rules · KISS by default          │
  └─────────────────────────────────────────────────────────────────────────────┘
```

## 🎓 The whole series on one page

| Days | Topic | The one-sentence version |
|---|---|---|
| 1 | Coupling & cohesion | Good design makes the next change cheap |
| 2–6 | **SOLID** | One reason to change; extend, don't edit; keep promises; small interfaces; depend on abstractions you own |
| 7–8 | **DRY, KISS, YAGNI** | One home for each rule; the simplest thing that works; build it when you need it |
| 9–22 | **GoF patterns** | Named, proven shapes for creating, combining and coordinating objects |
| 23–24 | **Clean Architecture** | Business rules in the centre; dependencies point inward |
| 25–26 | **Hexagonal** | Everything connects through ports; tests are just another adapter |
| 27–30 | **DDD** | Speak the business's language; draw boundaries; protect invariants |
| 31–32 | **Event-driven** | Announce facts; expect duplicates; use outboxes and sagas |
| 33–35 | **CQRS & Event Sourcing** | Separate read and write models; store history as events, but only where it pays |

### Where to go next

- *Clean Architecture*, Robert C. Martin
- *Design Patterns* (the GoF book), Gamma, Helm, Johnson, Vlissides, plus *Head First Design Patterns* for a friendlier read
- *Domain-Driven Design*, Eric Evans, and *Implementing Domain-Driven Design*, Vaughn Vernon
- *Architecture Patterns with Python* ("Cosmic Python"), Harry Percival & Bob Gregory: the closest book to this series, in Python
- Martin Fowler's articles on CQRS, Event Sourcing and event-driven architecture at martinfowler.com

## 🌍 Where you've seen it

Every large system you use mixes these approaches. Your bank's **ledger** is event-sourced, its **mobile app's home screen** is a CQRS read model, and its **"update your nickname" settings page** is plain CRUD. Good architects choose per problem, not per company.

## ⚠️ When NOT to use it

This whole post is the answer! In one line: **if you can't name the concrete pain a pattern removes in *this* context, don't use it there.**

## 🧠 Quick check

A new "Restaurant reviews" context: customers write reviews, restaurants reply, and the app shows an average rating and the latest reviews. Run it through the decision guide. What do you get?

<details><summary>Show answer</summary>
Mostly simple rules (one review per order, edit within 24 hours), so no heavy aggregates. Other contexts may react (ranking uses ratings), so publish a <code>ReviewPosted</code> event. Reads differ from writes (average rating, "latest 3"), but a cached aggregate or a tiny projection is enough. History isn't something people dispute in money terms, so <strong>no Event Sourcing</strong>. Result: a thin service layer, plus events, plus maybe a small read model.
</details>

## 🏋️ Try it yourself: the final challenge

Pick a system you work on. List its bounded contexts, answer the four questions for each one, and run `recommend()` on them. Then compare the result with how the system is *actually* built. Where they differ, is that a smell, or a good reason? Write it up and share it. Explaining it to someone else is the best way to make it stick.

> **Today's takeaway:** Patterns are tools for specific pains, and CQRS and Event Sourcing are the most powerful and the most expensive of them. Decide per bounded context, start at the bottom of the cost ladder, and climb only when a real problem pushes you up.

That's the end of **Season 1: Software Design**. 🎉 Tomorrow, **Season 2: System Design** begins: load balancers, API gateways, Redis caching, replication, sharding, high availability, disaster recovery, rate limiting, circuit breakers and service discovery, all built around the same FoodDash story.
