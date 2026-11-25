---
title: "Proxy: Cutting the Maps Bill by 90%"
summary: Every scroll of the restaurant list called a paid maps API. A caching Proxy with the same interface cut the calls without changing a line of the listing code.
topic: Design Patterns
---

<p class="hook">₹3.8 lakh a month, just to show "2.4 km away" on restaurant cards. The same customer asked the same question 20 times per visit, and paid the maps API every single time.</p>

## 📘 The theory

> **"Provide a surrogate or placeholder for another object to control access to it."** — GoF

**In plain words:** a stand-in object with the **same interface** as the real one. Callers can't tell the difference, but the proxy decides whether, when and how the real object is actually reached.

### Key ideas

- **Subject:** the shared interface (`DistanceService.distance_km`).
- **Real subject:** the actual, often expensive or sensitive, object (`MapsApi`).
- **Proxy:** holds a reference to the real subject and controls access to it.
- **Four classic kinds:**
  - **Caching proxy:** remembers answers to repeat questions.
  - **Protection proxy:** checks permissions before forwarding.
  - **Virtual (lazy) proxy:** creates the expensive real object only when first needed.
  - **Remote proxy:** looks local, but forwards calls over the network.
- **Proxy vs. Decorator:** the code structure is identical. The *intent* differs: a decorator **adds** behaviour, a proxy **controls access**.

### Structure

```text
  restaurant_list() ──► «DistanceService» ◄── CachingDistanceProxy ──(only on cache miss)──► MapsApi 💰
                                               │ cache: {(origin,dest): (km, time)}
                                               └ ttl: 10 min
```

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| Lower cost and latency, with callers unchanged | **Stale data** (the classic caching bug) |
| Central place for access control | Memory for the cache, plus eviction logic |
| Lazy loading of heavy objects | Debugging "why didn't it call the API?" |

Let's cut that bill.

## 🍛 Real-time example: FoodDash

### The situation

The finance team flags a line item: **₹3.8 lakh a month on the maps distance API.**

The restaurant list shows "2.4 km away" on every card. Each time a customer scrolls, pulls to refresh or comes back from a restaurant page, the app recomputes every distance with a paid API call, at ₹0.40 each. The same customer at the same spot asks the same question again and again.

### Applying the theory

```python
import math
from typing import Protocol

Point = tuple[float, float]


class DistanceService(Protocol):
    def distance_km(self, origin: Point, dest: Point) -> float: ...


class MapsApi:
    """The real, paid service. Counts calls so we can see the bill."""

    def __init__(self):
        self.calls = 0

    def distance_km(self, origin, dest):
        self.calls += 1
        dy = (dest[0] - origin[0]) * 111
        dx = (dest[1] - origin[1]) * 111 * math.cos(math.radians(origin[0]))
        return round(math.hypot(dx, dy) * 1.3, 1)      # × 1.3 approximates road distance


class CachingDistanceProxy:
    """Same interface as MapsApi. Answers repeat questions from memory."""

    def __init__(self, real: DistanceService, ttl_seconds: float, clock):
        self.real, self.ttl, self.clock = real, ttl_seconds, clock
        self.cache: dict[tuple, tuple[float, float]] = {}

    def distance_km(self, origin, dest):
        # Round to 3 decimal places (~100 m) so a customer who shifts a few
        # metres still gets a cache hit.
        key = (round(origin[0], 3), round(origin[1], 3), dest)
        now = self.clock()
        if key in self.cache and now - self.cache[key][1] < self.ttl:
            return self.cache[key][0]
        value = self.real.distance_km(origin, dest)
        self.cache[key] = (value, now)
        return value
```

The listing code takes any `DistanceService`. It never changes:

```python
RESTAURANTS = {
    "Udupi Grand": (12.9250, 77.5938),
    "Biryani Junction": (12.9352, 77.6101),
    "Third Wave Cafe": (12.9719, 77.6412),
    "Chai Point": (12.9340, 77.6260),
}


def restaurant_list(maps: DistanceService, me: Point) -> list[str]:
    return [f"{name}: {maps.distance_km(me, loc)} km" for name, loc in RESTAURANTS.items()]


now = [0.0]                                   # a fake clock we can move forward
api = MapsApi()
maps = CachingDistanceProxy(api, ttl_seconds=600, clock=lambda: now[0])

customer = (12.93521, 77.62449)               # Koramangala
for scroll in range(5):
    restaurant_list(maps, (customer[0] + scroll * 0.00001, customer[1]))   # tiny GPS jitter
print("After 5 refreshes, API calls:", api.calls)

now[0] += 900                                 # 15 minutes later: the cache has expired
print(restaurant_list(maps, customer)[0])
print("After expiry, API calls:", api.calls)
```

```output
After 5 refreshes, API calls: 4
Udupi Grand: 4.6 km
After expiry, API calls: 8
```

That's 4 paid calls instead of 20. In production, with real scroll behaviour, the calls dropped by about 90%. The listing code didn't change. The proxy was plugged in at the composition root.

Notice the injected `clock`. Like the Singleton fix on Day 11, passing time in instead of calling `time.time()` directly makes the expiry testable.

### The proxy family

All of these share one idea: same interface, controlled access.

| Kind | What it controls | FoodDash example |
|---|---|---|
| **Caching proxy** | repeat expensive calls | today's maps proxy |
| **Protection proxy** | who may call what | restaurant staff can see orders, only owners can see payouts |
| **Virtual (lazy) proxy** | when the real object is created | don't load the 2,000-item menu until the restaurant page opens |
| **Remote proxy** | where the real object lives | a client object that looks local but calls the pricing microservice over HTTP |

### Proxy vs. Decorator

They look identical in code: wrap an object and keep its interface. The difference is the **intent**:

- A **Decorator** (Day 13) *adds behaviour* the caller wants, like retries. You often stack several.
- A **Proxy** *controls access* to the real object: whether, when, and how often it's reached.

## 🌍 Where you've seen it

- **`functools.lru_cache`** is a caching proxy for a function.
- **Django's `request.user`** is a lazy proxy: the user is loaded from the database only when you first touch it.
- **ORM lazy loading:** `order.restaurant` doesn't query the database until you use it.
- **CDNs** are caching proxies for your whole website.

## ⚠️ When NOT to use it

Caching adds a classic risk: **stale data**. Distances to a restaurant barely change, so a 10-minute cache is safe. Caching "is this restaurant open?" for 10 minutes would show closed restaurants as open. Only cache what can safely be a little out of date, and always set an expiry.

## 🧠 Quick check

Should you put a 10-minute caching proxy in front of `RestaurantService.is_open()`?

<details><summary>Show answer</summary>
No. Opening status can change at any moment (a restaurant pauses orders during a rush), and showing a closed restaurant as open causes failed orders. Cache things that change slowly (distances, menus with a short TTL), not things the customer acts on immediately.
</details>

## 🏋️ Try it yourself

Write a **protection proxy** for `PayoutService.get_payouts(restaurant_id)` that lets only users with the `owner` role through and raises `PermissionError` for `staff`. The real service must not change.

> **Today's takeaway:** To control access to an expensive or sensitive object (cache it, guard it, load it lazily), put a proxy with the same interface in front. Callers don't change, and you choose the proxy when you wire up the app.
