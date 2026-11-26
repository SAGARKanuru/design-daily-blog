---
title: "Season 2: Designing Scalable Web Applications, or Why One Server Melted During the IPL Final"
summary: FoodDash's single server handled 300 orders a minute until the IPL final brought 3,000. Season 2 starts with the fundamentals of scale, beginning with how to estimate the load before it arrives.
topic: Scalability
---

<p class="hook">IPL final, 7:45 PM. Orders jumped from 300 a minute to 3,000. FoodDash's one big server hit 100% CPU, the app started returning errors, and the team's only plan was "buy a bigger server". Bengaluru's hungriest night was spent watching a loading spinner.</p>

## 📘 The theory

Season 1 was about structuring **code**. Season 2 is about structuring **systems**, so they keep working when traffic grows 10× or 100×, and when parts of them fail.

> **"A system is scalable if it can handle growing load by adding resources, without being redesigned."**

**In plain words:** when traffic doubles, you should be able to add more machines and carry on, not rewrite the app at 8 PM on a Sunday.

### Key ideas

- **Performance vs. scalability:** performance is *how fast one request is*. Scalability is *whether it stays fast as the number of requests grows*. A fast system can still be unscalable.
- **Vertical scaling (scale up):** a bigger machine. It's simple, but it has a ceiling, it gets expensive, and that one machine is a **single point of failure**.
- **Horizontal scaling (scale out):** more machines behind a load balancer. There's no hard ceiling, and it survives a machine dying, but it **requires stateless services**.
- **Stateless services:** a server keeps nothing between requests (no in-memory sessions or carts). State lives in shared stores (a database, Redis), so **any** server can handle **any** request.
- **Back-of-the-envelope estimation:** before you design, estimate requests per second (RPS), peak load, storage and bandwidth. The numbers decide the design.
- **Little's Law:** `requests in flight = arrival rate × time each request takes`. It tells you how much concurrency you need.
- **Latency numbers worth knowing (roughly):**

| Operation | Time |
|---|---|
| Read from memory (RAM) | ~100 ns |
| Redis lookup in the same data centre | ~0.5 ms |
| Database query (indexed) | ~1–10 ms |
| Network round trip within India | ~20–50 ms |
| Round trip India ↔ US | ~200 ms |

### The scaling journey (what this season covers)

```text
  Day 36  1 server ─► many stateless servers
  Day 37            ─► load balancer in front
  Day 38            ─► API gateway as the single front door
  Day 39            ─► Redis cache to protect the database
  Day 40            ─► database replicas for reads
  Day 41            ─► sharding when one database can't hold the writes
  Day 42–43         ─► high availability and disaster recovery
  Day 44–46         ─► rate limiting, circuit breakers, service discovery
  Day 47            ─► the whole architecture, end to end
```

### Benefits and costs of scaling out

| ✅ You gain | ⚠️ You pay |
|---|---|
| Near-linear capacity growth | Distributed-systems problems: partial failures, consistency |
| No single machine can take you down | More moving parts to deploy and monitor |
| Pay for capacity only when you need it (autoscaling) | State must move to shared stores |

## 🍛 Real-time example: FoodDash

### The situation

FoodDash ran on one large server that kept each user's session (cart, login) in memory. Two problems showed up together on IPL night: the box ran out of CPU, and when the team rushed to add a second server, **customers' carts disappeared**.

### Step 1: estimate before you build

```python
import math


def capacity_plan(orders_per_day: int, requests_per_order: int, peak_factor: float,
                  latency_ms: float, concurrency_per_server: int, headroom: float = 0.3) -> dict:
    avg_rps = orders_per_day * requests_per_order / 86_400          # seconds in a day
    peak_rps = avg_rps * peak_factor
    in_flight = peak_rps * latency_ms / 1000                        # Little's Law
    servers = math.ceil(in_flight / concurrency_per_server * (1 + headroom))
    return {"avg_rps": round(avg_rps), "peak_rps": round(peak_rps),
            "in_flight_at_peak": round(in_flight), "servers_needed": servers}


normal_day = capacity_plan(400_000, requests_per_order=30, peak_factor=3,
                           latency_ms=200, concurrency_per_server=50)
ipl_final = capacity_plan(400_000, requests_per_order=30, peak_factor=10,
                          latency_ms=200, concurrency_per_server=50)
print("Normal day:", normal_day)
print("IPL final: ", ipl_final)
```

```output
Normal day: {'avg_rps': 139, 'peak_rps': 417, 'in_flight_at_peak': 83, 'servers_needed': 3}
IPL final:  {'avg_rps': 139, 'peak_rps': 1389, 'in_flight_at_peak': 278, 'servers_needed': 8}
```

Every order involves ~30 requests (browsing menus, searching, tracking the rider). The estimate shows that IPL night needs **nearly 3×** the servers of a normal peak (8 instead of 3), more than any single machine can provide. The team now has a number to plan for, not a guess.

### Step 2: make the servers stateless

Here's why the carts vanished. Each server kept sessions in its own memory:

```python
class StatefulServer:
    def __init__(self, name: str):
        self.name, self.sessions = name, {}

    def add_to_cart(self, user: str, dish: str) -> None:
        self.sessions.setdefault(user, []).append(dish)

    def view_cart(self, user: str) -> str:
        return f"{self.name}: {self.sessions.get(user, [])}"


a, b = StatefulServer("server-A"), StatefulServer("server-B")
a.add_to_cart("asha", "Chicken Biryani")      # request 1 lands on A
print(b.view_cart("asha"))                    # request 2 lands on B: empty cart!
```

```output
server-B: []
```

The fix is to move the state out of the servers and into a **shared store** (Redis, on Day 39). Then the servers are interchangeable:

```python
class SharedSessionStore:                     # stands in for Redis
    def __init__(self):
        self.data: dict[str, list[str]] = {}


class StatelessServer:
    def __init__(self, name: str, store: SharedSessionStore):
        self.name, self.store = name, store

    def add_to_cart(self, user: str, dish: str) -> None:
        self.store.data.setdefault(user, []).append(dish)

    def view_cart(self, user: str) -> str:
        return f"{self.name}: {self.store.data.get(user, [])}"


store = SharedSessionStore()
servers = [StatelessServer(f"server-{c}", store) for c in "ABCD"]
servers[0].add_to_cart("asha", "Chicken Biryani")
servers[2].add_to_cart("asha", "Raita")
print(servers[3].view_cart("asha"))          # any server sees the same cart
```

```output
server-D: ['Chicken Biryani', 'Raita']
```

Now FoodDash can run 4 servers on a normal day and 40 on IPL night, and any of them can serve any customer.

## 🌍 Where you've seen it

- **IRCTC Tatkal booking at 10 AM** is the classic Indian example of a system designed around a predictable peak.
- **Big Billion Days and Great Indian Festival sales:** e-commerce sites scale out for days with 10–20× traffic.
- **Twelve-Factor App**, factor VI: "Execute the app as one or more stateless processes."

## ⚠️ When NOT to use it

If your app has 50 users and steady traffic, one well-tuned server (plus backups) is simpler, cheaper and easier to debug. Scale out when your estimates or your monitoring say you need to, not because big companies do (Day 8: YAGNI applies to infrastructure too).

## 🧠 Quick check

Your API takes 400 ms per request and receives 1,000 requests per second at peak. How many requests are in flight at once?

<details><summary>Show answer</summary>
Little's Law: 1,000 req/s × 0.4 s = <strong>400 requests in flight</strong>. If each server handles 50 concurrent requests, you need at least 8 servers, plus headroom. Halving the latency to 200 ms halves the servers you need, which is why performance work and scalability work go together.
</details>

## 🏋️ Try it yourself

Estimate **storage** for FoodDash: 400,000 orders a day, each order record about 2 KB, plus 5 GPS points a minute during a 30-minute delivery at 100 bytes each. How much data per day, and per year? Which of the two dominates?

> **Today's takeaway:** Estimate the load before you design, keep servers stateless, and scale out by adding machines. When one server is the plan, one bad night is the outage.
