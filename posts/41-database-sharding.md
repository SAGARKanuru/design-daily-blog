---
title: "Database Sharding: When One Database Can't Hold Every Order"
summary: Replicas helped with reads, but every write still went to one primary, and it was full. Sharding splits the data across databases. Choosing the shard key, and how to add shards without moving everything.
topic: Databases
---

<p class="hook">The orders table hit 2 billion rows. The primary's disk was 92% full, and writes at peak exceeded what one machine could commit. Replicas couldn't help, because replicas copy everything, writes included. FoodDash needed to split the data itself.</p>

## 📘 The theory

> **Sharding (horizontal partitioning) splits one large dataset across several databases, called shards. Each shard holds a subset of the rows, and together they hold everything.**

**In plain words:** instead of one giant register for every order in India, keep one register per group of customers. Each register is small and fast, and you can add more as you grow.

### Key ideas

- **Vertical vs. horizontal partitioning:** *vertical* splits columns or tables (orders here, payments there). *Horizontal* (sharding) splits **rows** of the same table across machines.
- **Shard key:** the column that decides which shard a row lives on. It's **the** most important decision:
  - High **cardinality** (many distinct values), so data spreads evenly.
  - Matches the most common **query** ("orders for customer X"), so a query touches one shard.
  - Avoids **hot spots**: sharding by city puts all of Bengaluru on one overloaded shard.
- **Sharding strategies:**

| Strategy | How | ✅ | ⚠️ |
|---|---|---|---|
| **Range** | ids 1–1M → shard 1, 1M–2M → shard 2 | Range scans are easy | New rows all hit the last shard (hot spot) |
| **Hash (mod N)** | `hash(key) % N` | Even spread | Changing N moves almost every row |
| **Consistent hashing** | Keys and shards placed on a hash ring | Adding a shard moves only ~1/N of the keys | A bit more complex |
| **Directory** | A lookup table: key → shard | Full control, easy to move tenants | The directory is a dependency itself |

- **Resharding:** growing from 4 shards to 5. With `hash % N`, most rows change shards. With **consistent hashing** (plus *virtual nodes* for evenness), only about a fifth of them move.
- **What gets harder:** queries across shards ("top restaurants across India"), joins across shards, transactions across shards, and unique ids (use UUIDs or a central id generator, not per-shard auto-increment).

### Structure

```text
   order for customer C42 ──► router: shard = ring.lookup(hash("C42")) ──► shard-2
                                       │
          ┌──────────────┬─────────────┼─────────────┬──────────────┐
       shard-1        shard-2       shard-3       shard-4      (+ shard-5 later:
     (+ replicas)   (+ replicas)  (+ replicas)  (+ replicas)    only ~1/5 of keys move)
```

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| Write capacity and storage grow with each shard | Cross-shard queries and joins get hard |
| Smaller indexes, faster queries per shard | Rebalancing and resharding operations |
| A failure affects only part of the users | A bad shard key is very expensive to change |

## 🍛 Real-time example: FoodDash

### The situation

The team considers three shard keys for orders: **city**, **order id**, and **customer id**. The most common queries are "my orders" (by customer) and "track this order" (by order id, which can carry the customer id).

### Step 1: why not shard by city?

```python
from collections import Counter

orders_by_city = Counter({"Bengaluru": 620_000, "Mumbai": 300_000, "Delhi": 260_000,
                          "Pune": 90_000, "Jaipur": 40_000, "Kochi": 30_000})
shards_by_city = {"Bengaluru": 0, "Mumbai": 1, "Delhi": 2, "Pune": 3, "Jaipur": 3, "Kochi": 3}
load = Counter()
for city, n in orders_by_city.items():
    load[shards_by_city[city]] += n
total = sum(load.values())
for shard in sorted(load):
    print(f"shard-{shard}: {load[shard] / total:.0%} of orders")
```

```output
shard-0: 46% of orders
shard-1: 22% of orders
shard-2: 19% of orders
shard-3: 12% of orders
```

The city shard key is low-cardinality and skewed. When Bengaluru grows, shard 0 melts, and there's no way to split it further.

### Step 2: hash by customer id, then add a shard

`customer_id` has millions of values, and "my orders" touches only one shard. But how we hash matters when it's time to grow from 4 to 5 shards:

```python
import bisect
import hashlib


def h(key: str) -> int:
    return int(hashlib.md5(key.encode()).hexdigest(), 16)


def mod_shard(key: str, n: int) -> int:
    return h(key) % n


class ConsistentHashRing:
    def __init__(self, shards: list[str], vnodes: int = 100):
        self.ring = sorted((h(f"{s}#{v}"), s) for s in shards for v in range(vnodes))
        self.points = [p for p, _ in self.ring]

    def shard_for(self, key: str) -> str:
        i = bisect.bisect(self.points, h(key)) % len(self.ring)
        return self.ring[i][1]


customers = [f"C{i}" for i in range(20_000)]

moved_mod = sum(mod_shard(c, 4) != mod_shard(c, 5) for c in customers)

ring4 = ConsistentHashRing(["s1", "s2", "s3", "s4"])
ring5 = ConsistentHashRing(["s1", "s2", "s3", "s4", "s5"])
moved_ring = sum(ring4.shard_for(c) != ring5.shard_for(c) for c in customers)

print(f"hash % N:            {moved_mod / len(customers):.0%} of customers must move")
print(f"consistent hashing:  {moved_ring / len(customers):.0%} of customers must move")

spread = Counter(ring5.shard_for(c) for c in customers)
print("spread over 5 shards:", {s: f"{n / len(customers):.0%}" for s, n in sorted(spread.items())})
```

```output
hash % N:            80% of customers must move
consistent hashing:  17% of customers must move
spread over 5 shards: {'s1': '20%', 's2': '19%', 's3': '22%', 's4': '21%', 's5': '17%'}
```

With `hash % N`, adding one shard means copying most of the data, which is a nightmare migration on live data. Consistent hashing moves only about one fifth of the customers, and the virtual nodes keep the spread even.

### Step 3: route queries

```python
class ShardedOrders:
    def __init__(self, ring: ConsistentHashRing):
        self.ring = ring
        self.shards: dict[str, list] = {}

    def add(self, customer_id: str, order: dict) -> str:
        shard = self.ring.shard_for(customer_id)
        self.shards.setdefault(shard, []).append({"customer": customer_id, **order})
        return shard

    def my_orders(self, customer_id: str) -> list:                 # one shard: fast
        shard = self.ring.shard_for(customer_id)
        return [o for o in self.shards.get(shard, []) if o["customer"] == customer_id]

    def revenue_all_india(self) -> int:                            # scatter-gather: every shard
        return sum(o["total"] for rows in self.shards.values() for o in rows)


db = ShardedOrders(ring5)
for i, (cust, total) in enumerate([("C42", 672), ("C77", 450), ("C42", 229), ("C9", 1320)]):
    db.add(cust, {"order_id": 1001 + i, "total": total})
print("C42 lives on", ring5.shard_for("C42"), "→", db.my_orders("C42"))
print("All-India revenue (asks every shard): ₹", db.revenue_all_india(), sep="")
```

```output
C42 lives on s3 → [{'customer': 'C42', 'order_id': 1001, 'total': 672}, {'customer': 'C42', 'order_id': 1003, 'total': 229}]
All-India revenue (asks every shard): ₹2671
```

The common query touches one shard. The rare analytics query has to ask every shard, so in practice it goes to a separate analytics store fed by events (the CQRS idea from Day 33).

## 🌍 Where you've seen it

- **Instagram** sharded PostgreSQL by user id early on. **Discord** and **Uber** have written about their sharding and re-sharding journeys.
- **MongoDB sharded clusters**, **Vitess** (MySQL sharding, originally from YouTube) and **Citus** (sharded PostgreSQL).
- **Consistent hashing** is behind **DynamoDB**, **Cassandra**, and many CDN and cache clusters.

## ⚠️ When NOT to use it

Sharding is one of the most expensive decisions in system design. First try indexes, archiving old data, read replicas, caching, vertical partitioning, and simply a bigger database server. Modern single-node PostgreSQL handles more than most companies ever need. Shard when **writes or storage** truly exceed one machine.

## 🧠 Quick check

The team shards orders by `order_id`. What happens to the "my orders" screen?

<details><summary>Show answer</summary>
A customer's orders are spread over <strong>every</strong> shard, so "my orders" becomes a scatter-gather query across all shards: slower, and it gets worse as you add shards. Shard by the key your most common queries filter on (<code>customer_id</code>), and embed that key in the order id (e.g. <code>C42-1001</code>) so "track this order" can find the shard too.
</details>

## 🏋️ Try it yourself

Restaurants also need "all orders for my restaurant today", but orders are sharded by customer. Design two options: (1) a second copy of the data sharded by `restaurant_id`, fed by `order.placed` events, or (2) scatter-gather. Which would you choose for 8,000 tablets refreshing every 10 seconds?

> **Today's takeaway:** Shard when one database can't hold the writes or the data. Choose a high-cardinality shard key that matches your main queries, and use consistent hashing so adding a shard moves a fraction of the data, not all of it.
