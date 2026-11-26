---
title: "Caching with Redis: 95% of Menu Reads Never Need the Database"
summary: Every app open loaded menus from the database, and the database buckled at dinner time. A Redis cache-aside layer fixed it. Then the hard parts arrived: stale prices, and a stampede when a popular cache entry expired.
topic: Caching
---

<p class="hook">At 8 PM the database CPU hit 98%. The culprit wasn't orders, it was menus: 40,000 people browsing, and every scroll re-reading the same Biryani Junction menu from disk. The menu changes maybe twice a day. It was read 2 million times.</p>

## 📘 The theory

> **"There are only two hard things in Computer Science: cache invalidation and naming things."** — Phil Karlton

**In plain words:** keep a copy of frequently read data in fast memory, so most reads never reach the slow, expensive database. The hard part isn't storing the copy. It's knowing **when the copy is wrong**.

### Key ideas

- **Redis:** an in-memory key-value store. A lookup takes well under a millisecond, versus several milliseconds or more for a database query under load. It also offers expiry (TTL), atomic counters and locks, which this season uses again for rate limiting.
- **Hit ratio:** the share of reads served from the cache. 95% hits means the database sees only 1 in 20 reads.
- **Caching strategies:**

| Strategy | How it works | Use when |
|---|---|---|
| **Cache-aside (lazy loading)** | App checks the cache; on a miss it reads the DB and stores the result | The default choice for read-heavy data |
| **Read-through** | The cache library itself loads from the DB on a miss | You want callers to only see the cache |
| **Write-through** | Every write goes to the cache *and* the DB | Reads must almost never be stale |
| **Write-behind** | Write to the cache, flush to the DB later | Very high write rates (risk: data loss) |

- **TTL (time to live):** every entry expires after a set time, which puts an upper limit on how stale it can get.
- **Invalidation:** when the data changes, **delete** the cached copy so the next read reloads it. Delete rather than update, so you don't race with other writers.
- **Eviction:** when memory is full, Redis drops entries according to a policy such as **LRU** (least recently used).
- **Cache stampede (thundering herd):** a hot key expires, and 1,000 requests all miss at once and hit the database together. Fixes: a short **lock** so only one request reloads, random **jitter** on TTLs, or refreshing popular keys early.
- **What not to cache:** data that must be exact right now (wallet balance, "is this restaurant open?") or that is rarely read twice.

### Structure (cache-aside)

```text
   GET menu:R7
     │
     ▼
   Redis ── hit (95%) ──────────────────────────► return in < 1 ms
     │ miss (5%)
     ▼
   Database ──► SET menu:R7 (TTL 10 min) ──► return
   
   Restaurant edits menu ──► UPDATE DB ──► DEL menu:R7  (invalidate)
```

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| Much faster reads | **Stale data** if invalidation is missed |
| Database protected from read floods | Another system to run and monitor |
| Cheaper than scaling the database | Cold-cache stampedes after restarts or expiries |

## 🍛 Real-time example: FoodDash

### The situation

The menu endpoint read straight from the database. We'll use a small in-memory stand-in with Redis's own method names (`get`, `set` with `ex=`, `set` with `nx=`, `delete`) and a controllable clock, so the example runs anywhere. The real Redis code is shown at the end.

### Applying the theory

```python
import json


class FakeRedis:
    """Same method names and behaviour as redis-py, for the parts we use."""

    def __init__(self, clock):
        self.clock, self.data = clock, {}

    def get(self, key):
        value, expires = self.data.get(key, (None, None))
        if expires is not None and self.clock() >= expires:
            del self.data[key]
            return None
        return value

    def set(self, key, value, ex=None, nx=False):
        if nx and self.get(key) is not None:
            return False                      # key exists: SET NX fails (used as a lock)
        self.data[key] = (value, self.clock() + ex if ex else None)
        return True

    def delete(self, key):
        self.data.pop(key, None)


class MenuDatabase:
    def __init__(self):
        self.reads = 0
        self.menus = {"R7": {"Chicken Biryani": 320, "Raita": 40}}

    def load_menu(self, restaurant_id):
        self.reads += 1
        return dict(self.menus[restaurant_id])
```

**Cache-aside, with invalidation on update:**

```python
class MenuService:
    TTL_SECONDS = 600

    def __init__(self, cache: FakeRedis, db: MenuDatabase):
        self.cache, self.db = cache, db
        self.hits = self.misses = 0

    def get_menu(self, restaurant_id: str) -> dict:
        key = f"menu:{restaurant_id}"
        cached = self.cache.get(key)
        if cached is not None:
            self.hits += 1
            return json.loads(cached)
        self.misses += 1
        menu = self.db.load_menu(restaurant_id)
        self.cache.set(key, json.dumps(menu), ex=self.TTL_SECONDS)
        return menu

    def update_price(self, restaurant_id: str, dish: str, price: int) -> None:
        self.db.menus[restaurant_id][dish] = price       # 1. write the source of truth
        self.cache.delete(f"menu:{restaurant_id}")      # 2. invalidate the copy


now = [0]
cache, db = FakeRedis(clock=lambda: now[0]), MenuDatabase()
menus = MenuService(cache, db)

for _ in range(1000):                       # 1,000 customers open the menu
    menus.get_menu("R7")
print(f"1,000 reads → DB reads: {db.reads}, hit ratio: {menus.hits / 1000:.1%}")

menus.update_price("R7", "Chicken Biryani", 340)        # festival price change
print("After update:", menus.get_menu("R7")["Chicken Biryani"], "| DB reads:", db.reads)

now[0] += 601                                           # TTL passes
menus.get_menu("R7")
print("After TTL expiry, DB reads:", db.reads)
```

```output
1,000 reads → DB reads: 1, hit ratio: 99.9%
After update: 340 | DB reads: 2
After TTL expiry, DB reads: 3
```

That's 1,000 reads with **one** database query. The price change shows up immediately because of the delete, and the TTL limits staleness even if an invalidation is ever missed.

### The stampede, and the lock that stops it

When a hot key expires, every request in that same moment misses. Here are 50 simultaneous requests at the instant `menu:R7` expires, with and without a short reload lock (`SET key NX EX`):

```python
def stampede(use_lock: bool) -> int:
    cache, db = FakeRedis(clock=lambda: 0), MenuDatabase()
    # All 50 requests check the cache before the first reload has finished,
    # so none of them can see a refreshed value yet.
    for _ in range(50):
        if cache.get("menu:R7") is not None:
            continue
        if use_lock and not cache.set("lock:menu:R7", "1", ex=5, nx=True):
            continue          # someone else is reloading: wait briefly, or serve the old copy
        db.load_menu("R7")
    return db.reads


print("Without lock, DB reads:", stampede(use_lock=False))
print("With lock,    DB reads:", stampede(use_lock=True))
```

```output
Without lock, DB reads: 50
With lock,    DB reads: 1
```

Without the lock, all 50 requests hammer the database at once. With it, one request reloads while the others briefly wait or serve the slightly old copy.

### The same thing with real Redis

With a Redis server and `pip install redis`, the production code looks like this (shown for reference, not run by this blog's checker):

```py
import json, redis

r = redis.Redis(host="localhost", port=6379, decode_responses=True)

def get_menu(restaurant_id):
    key = f"menu:{restaurant_id}"
    if (cached := r.get(key)) is not None:
        return json.loads(cached)
    menu = db.load_menu(restaurant_id)
    r.set(key, json.dumps(menu), ex=600 + random.randint(0, 60))   # TTL + jitter
    return menu

def update_price(restaurant_id, dish, price):
    db.update_price(restaurant_id, dish, price)
    r.delete(f"menu:{restaurant_id}")
```

## 🌍 Where you've seen it

- **Your browser cache and CDNs** (Cloudflare, Akamai) are caches in front of whole websites.
- **Instagram, X and Stack Overflow** have all written about Redis and Memcached absorbing most of their read traffic.
- **Django's cache framework** (`cache.get_or_set`) is cache-aside in one line.

## ⚠️ When NOT to use it

Don't cache before you've measured a problem: a database with the right index may already be fast enough. Never cache data where a stale answer costs money or trust (wallet balances, payment status, stock that sells out), unless you invalidate with great care.

## 🧠 Quick check

On a price update, why **delete** the cache entry instead of **writing the new menu** into the cache?

<details><summary>Show answer</summary>
Because of races. If two updates happen close together, their "write new value to cache" steps can arrive in the wrong order, leaving the <em>older</em> price cached until the TTL expires. Deleting is safe in any order: the next read always reloads the current truth from the database.
</details>

## 🏋️ Try it yourself

Add **TTL jitter**: instead of exactly 600 seconds, use 600 + a random 0–60 seconds. Simulate 1,000 restaurants' menus all cached at the same moment, and count how many expire in the same second, with and without jitter.

> **Today's takeaway:** Cache data that's read often and changes rarely, delete the copy whenever the source changes, give everything a TTL, and guard hot keys against stampedes. Most of your reads should never reach the database.
