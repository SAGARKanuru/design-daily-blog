---
title: "Season 2 Finale: Following One Biryani Order Through FoodDash at IPL-Final Scale"
summary: We trace a single order through every component of Season 2, from the API gateway to the database shard, then wrap up with a system-design checklist you can use in interviews and design reviews.
topic: System Design Capstone
---

<p class="hook">One year after the IPL-final meltdown, FoodDash handled 10× the traffic with no downtime. Here's the journey of a single order through every system we built this season, and why each one is there.</p>

## 📘 The theory

### System design is a set of trade-offs, not a set of boxes

Every component this season solves one specific pain and brings its own costs. A good design is one where **every box can explain why it's there**:

| Pain | Component | Day | What it costs you |
|---|---|---|---|
| One server can't handle the load | Stateless servers, scale out | 36 | Shared state stores |
| Traffic must spread, dead servers must be skipped | **Load balancer** + health checks | 37 | Another hop, health-check design |
| Many services, many clients, auth done N times | **API gateway** | 38 | A critical component to keep HA |
| The database drowns in repeated reads | **Redis cache** | 39 | Stale data, invalidation |
| Reads exceed one database | **Read replicas** | 40 | Replication lag |
| Writes or data exceed one database | **Sharding** | 41 | Cross-shard queries, resharding |
| Single points of failure | **High availability**: redundancy, failover | 42 | ~2× infrastructure, split-brain risk |
| Mistakes, ransomware, region loss | **Disaster recovery**: backups, PITR | 43 | Storage, drills |
| Abuse and runaway clients | **Rate limiting** | 44 | Tuning, shared counters |
| One slow dependency drags everything down | **Circuit breakers**, timeouts | 45 | Fallback design |
| Instances come and go | **Service discovery** | 46 | A registry to run |

### How to approach any system design question

```text
  1. Clarify requirements   functional ("place an order") + non-functional (latency, availability, scale)
  2. Estimate               users → RPS → peak, storage per day, bandwidth   (Day 36)
  3. High-level design      clients → gateway → services → data stores
  4. Deep-dive bottlenecks  reads? cache + replicas. writes? shard. spikes? queue + autoscale
  5. Failure modes          what if X is slow / dead / wrong?  (HA, DR, breakers, limits)
  6. Trade-offs             say out loud what you gave up, and why
```

## 🍛 Real-time example: FoodDash

### The final architecture

```text
   📱 app ──► CDN (images) 
      │
      ▼
   API GATEWAY ── auth · rate limit (Redis) · route · aggregate /home       [Day 38, 44]
      │
      ▼
   LOAD BALANCER ── least connections, health checks                         [Day 37]
      │
      ▼
   ORDERING SERVICE ×N (stateless, autoscaled, registered in discovery)    [Day 36, 46]
      │  ├─► Redis: menus, sessions (cache-aside, TTL, stampede lock)        [Day 39]
      │  ├─► ETA service via circuit breaker + fallback                     [Day 45]
      │  └─► Orders DB: 5 shards by customer_id (consistent hashing)         [Day 41]
      │          each shard: primary + sync standby (other AZ) + read replicas [Day 40, 42]
      │          continuous WAL archive + nightly snapshots, other region     [Day 43]
      └─► outbox → broker → kitchen, dispatch, notifications (Season 1)
```

### Tracing three requests

A compact simulation that wires small versions of this season's components together, so you can watch each request move through them:

```python
import bisect
import hashlib


def h(key: str) -> int:
    return int(hashlib.md5(key.encode()).hexdigest(), 16)


class Gateway:                                             # Day 38 + Day 44
    def __init__(self, tokens: dict[str, str], limit_per_min: int):
        self.tokens, self.limit, self.counts = tokens, limit_per_min, {}

    def admit(self, token: str, minute: int, trace: list) -> str | None:
        user = self.tokens.get(token)
        if user is None:
            trace.append("gateway: 401 bad token")
            return None
        key = (user, minute)
        self.counts[key] = self.counts.get(key, 0) + 1
        if self.counts[key] > self.limit:
            trace.append(f"gateway: 429 rate limit for {user}")
            return None
        trace.append(f"gateway: authenticated {user}, within rate limit")
        return user


class Discovery:                                           # Day 46 + Day 37
    def __init__(self, instances: list[str]):
        self.instances, self.i = instances, -1

    def pick(self, trace: list) -> str:
        self.i = (self.i + 1) % len(self.instances)
        trace.append(f"lb: → {self.instances[self.i]} (from discovery)")
        return self.instances[self.i]


class Cache:                                               # Day 39
    def __init__(self):
        self.data = {"menu:R7": {"Chicken Biryani": 320}}

    def get(self, key: str, trace: list):
        hit = key in self.data
        trace.append(f"redis: {key} {'HIT' if hit else 'MISS'}")
        return self.data.get(key)


class ShardedDB:                                           # Day 41 + Day 40
    def __init__(self, shards: list[str]):
        self.ring = sorted((h(f"{s}#{v}"), s) for s in shards for v in range(50))
        self.points = [p for p, _ in self.ring]

    def write_order(self, customer: str, order: dict, trace: list) -> None:
        shard = self.ring[bisect.bisect(self.points, h(customer)) % len(self.ring)][1]
        trace.append(f"db: INSERT order on {shard} primary (sync copy to standby in AZ-2)")


class EtaBreaker:                                          # Day 45
    def __init__(self, open_: bool):
        self.open = open_

    def eta(self, km: float, trace: list) -> int:
        if self.open:
            trace.append("eta: circuit OPEN → fallback estimate")
            return round(10 + km * 4)
        trace.append("eta: maps service OK")
        return round(8 + km * 3)


def place_order(token, minute, eta_breaker, gateway, discovery, cache, db) -> list[str]:
    trace: list[str] = []
    user = gateway.admit(token, minute, trace)
    if user is None:
        return trace
    discovery.pick(trace)
    menu = cache.get("menu:R7", trace)
    total = menu["Chicken Biryani"] * 2
    db.write_order(user, {"total": total}, trace)
    trace.append(f"done: ₹{total}, ETA {eta_breaker.eta(3.0, trace)} min")
    return trace


gateway = Gateway({"tok-asha": "C42", "tok-bot": "C666"}, limit_per_min=2)
discovery = Discovery(["ordering-7", "ordering-12", "ordering-31"])
cache, db = Cache(), ShardedDB(["s1", "s2", "s3", "s4", "s5"])

scenarios = [
    ("Asha orders on a normal evening", "tok-asha", EtaBreaker(open_=False)),
    ("Asha orders while maps is down", "tok-asha", EtaBreaker(open_=True)),
    ("A bot's third order in a minute", "tok-bot", EtaBreaker(open_=False)),
]
gateway.counts[("C666", 0)] = 2                       # the bot has already used its quota
for title, token, breaker in scenarios:
    print(f"▶ {title}")
    for step in place_order(token, 0, breaker, gateway, discovery, cache, db):
        print("   ", step)
```

```output
▶ Asha orders on a normal evening
    gateway: authenticated C42, within rate limit
    lb: → ordering-7 (from discovery)
    redis: menu:R7 HIT
    db: INSERT order on s2 primary (sync copy to standby in AZ-2)
    eta: maps service OK
    done: ₹640, ETA 17 min
▶ Asha orders while maps is down
    gateway: authenticated C42, within rate limit
    lb: → ordering-12 (from discovery)
    redis: menu:R7 HIT
    db: INSERT order on s2 primary (sync copy to standby in AZ-2)
    eta: circuit OPEN → fallback estimate
    done: ₹640, ETA 22 min
▶ A bot's third order in a minute
    gateway: 429 rate limit for C666
```

Each line of the trace is one of this season's ideas doing its job: the gateway authenticates and limits, discovery and the load balancer pick a healthy instance, Redis answers without touching the database, the order lands on the right shard with a synchronous standby copy, and the circuit breaker keeps checkout working while maps is down.

## 🎓 Season 2 on one page

| Day | Topic | One-line version |
|---|---|---|
| 36 | Scalable apps | Estimate first, stay stateless, scale out |
| 37 | Load balancing | Spread by real load, skip the unhealthy |
| 38 | API gateway | One thin front door for auth, limits and routing |
| 39 | Caching | Cache-aside, delete on change, TTL everything, stop stampedes |
| 40 | Replication | Replicas scale reads; route your own reads around lag |
| 41 | Sharding | Split writes by a good key; consistent hashing for growth |
| 42 | High availability | No SPOFs, redundancy across zones, fenced failover |
| 43 | Disaster recovery | RPO/RTO per service, PITR, practise restores |
| 44 | Rate limiting | Token buckets at the gateway; always say when to retry |
| 45 | Circuit breakers | Timeouts first, fail fast, fall back |
| 46 | Service discovery | Register, heartbeat, expire, look up |

### Where to go next

- *Designing Data-Intensive Applications*, Martin Kleppmann: the deepest single book on replication, sharding and consistency
- *System Design Interview* (Vols 1 & 2), Alex Xu: worked examples of classic designs
- *Release It!*, Michael Nygard: where circuit breakers and bulkheads come from
- *Site Reliability Engineering*, Google (free online): SLOs, error budgets and running systems in production

## 🌍 Where you've seen it

Every large app you use daily (food delivery, UPI, ride-hailing, streaming) runs some version of the architecture above. Next time an app stays up on a festival night, you'll know how many of these pieces are working at once.

## ⚠️ When NOT to use it

**Don't build all of this on day one.** FoodDash added each component when a real pain appeared: one server, then a load balancer, then a cache, replicas, and shards much later. Start simple, measure, and add the next box when the numbers say you need it.

## 🧠 Quick check

In an interview you're asked to "design a food delivery app". What should you do in the first five minutes?

<details><summary>Show answer</summary>
<strong>Don't draw boxes yet.</strong> Ask clarifying questions (which features? how many users and cities? what latency and availability targets?), then do a quick estimate of RPS, peak and storage. The numbers justify everything you draw next: whether you need a cache, replicas, sharding, and how much redundancy.
</details>

## 🏋️ Try it yourself: the final challenge

Design **"FoodDash Live Tracking"**: every active rider sends a GPS point every 4 seconds, and customers watch the rider move on a map. Estimate the writes per second for 50,000 active riders, choose where the points are stored (and for how long), decide how customers get updates (polling vs. WebSockets), and list the failure modes. Which of this season's components do you need, and which don't you?

> **Today's takeaway:** Scalable systems are built one justified component at a time: stateless servers, a gateway, load balancing, caching, replication, sharding, and the reliability layers that keep it all up. Each one removes a specific pain and brings a specific cost. Know both.

Thank you for following both seasons. 🙏 If this series helped you, **share it with one friend** preparing for a system design interview.
