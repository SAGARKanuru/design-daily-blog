---
title: "Load Balancing: Why Round Robin Overloaded the Slow Server"
summary: FoodDash added 3 servers, but one was an older, slower machine. Round robin kept sending it an equal share until it fell over. Here's how load balancers really choose, and how health checks save you.
topic: Load Balancing
---

<p class="hook">Three servers, perfectly evenly loaded according to the dashboard: 33% of requests each. Yet one of them had 40 requests queued and was timing out. "Even" requests aren't the same as even work.</p>

## 📘 The theory

> **A load balancer distributes incoming requests across a pool of servers, so that no single server is overwhelmed and failed servers are taken out of rotation.**

**In plain words:** it's the person at a restaurant entrance who decides which table each group goes to, and who stops seating people at the table where the waiter has gone home.

### Key ideas

- **Why it matters:** it's what makes horizontal scaling (Day 36) possible. Clients talk to one address, and the balancer spreads the work.
- **Health checks:** the balancer regularly probes each server (`GET /health`). Servers that fail are removed from the pool until they recover. This turns a dead server from an outage into a non-event.
- **Layer 4 vs. Layer 7:**
  - **L4 (transport):** routes by IP and port. Very fast, can't see the request content.
  - **L7 (application):** reads the HTTP request, so it can route `/api/orders` to one pool and `/images` to another, terminate TLS, and add headers.
- **Common algorithms:**

| Algorithm | How it picks | Good for | Weakness |
|---|---|---|---|
| **Round robin** | Next server in turn | Identical servers, similar requests | Ignores how busy each server is |
| **Weighted round robin** | More turns for bigger servers | Mixed hardware | Weights are static |
| **Least connections** | Server with the fewest active requests | Requests with varied duration | Needs connection tracking |
| **Least response time** | Fastest recent responses | Latency-sensitive APIs | Can over-react to noise |
| **IP hash / consistent hash** | Same client → same server | Caches, sticky sessions | Uneven if a few clients are huge |

- **Sticky sessions** (always sending a user to the same server) are a workaround for *stateful* servers. With stateless servers (Day 36), you rarely need them.
- **The balancer must not be a single point of failure** itself: run a pair, or use a managed service (AWS ALB, GCP Load Balancer, Cloudflare).

### Structure

```text
                         ┌──► server-A  ✅ healthy
   clients ──► LOAD ─────┼──► server-B  ✅ healthy
               BALANCER  ├──► server-C  🐢 slow (older machine)
               (L7)      └──X server-D  ❌ failed health check, skipped
                 │
                 └── every 5 s: GET /health on each server
```

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| Capacity grows by adding servers | One more component to run (or pay for) |
| Failed servers are skipped automatically | Health checks must test real dependencies, not just "process is up" |
| Zero-downtime deploys (drain one server at a time) | L7 balancers add a little latency |

## 🍛 Real-time example: FoodDash

### The situation

FoodDash runs three app servers: two new ones and one older machine that takes 4× longer per request. The load balancer uses round robin. Let's simulate 60 seconds of dinner-rush traffic: two requests arrive every tick.

### Applying the theory

```python
class Server:
    def __init__(self, name: str, ticks_per_request: int):
        self.name, self.ticks = name, ticks_per_request
        self.busy_until: list[int] = []          # when each in-progress request finishes
        self.handled = self.peak = 0
        self.healthy = True

    def active(self, now: int) -> int:
        self.busy_until = [t for t in self.busy_until if t > now]
        return len(self.busy_until)

    def accept(self, now: int) -> None:
        self.busy_until.append(now + self.ticks)
        self.handled += 1
        self.peak = max(self.peak, self.active(now))


class RoundRobin:
    def __init__(self):
        self.i = -1

    def pick(self, servers, now):
        pool = [s for s in servers if s.healthy]
        self.i = (self.i + 1) % len(pool)
        return pool[self.i]


class LeastConnections:
    def pick(self, servers, now):
        return min((s for s in servers if s.healthy), key=lambda s: s.active(now))


def simulate(balancer, ticks: int = 60, arrivals_per_tick: int = 2) -> None:
    servers = [Server("A", 3), Server("B", 3), Server("C-old", 12)]   # C is 4× slower
    for now in range(ticks):
        for _ in range(arrivals_per_tick):
            balancer.pick(servers, now).accept(now)
    print(type(balancer).__name__)
    for s in servers:
        print(f"  {s.name:<6} handled {s.handled:>2}, peak in-flight {s.peak}")


simulate(RoundRobin())
simulate(LeastConnections())
```

```output
RoundRobin
  A      handled 40, peak in-flight 2
  B      handled 40, peak in-flight 2
  C-old  handled 40, peak in-flight 8
LeastConnections
  A      handled 55, peak in-flight 3
  B      handled 55, peak in-flight 3
  C-old  handled 10, peak in-flight 2
```

With round robin, the old server gets the **same number** of requests as the new ones, so requests pile up on it, and those customers wait. Least connections notices that C is still busy and sends it fewer requests, so no server builds a big queue.

### Health checks: removing a dead server

```python
servers = [Server("A", 3), Server("B", 3), Server("C-old", 12)]
lb = LeastConnections()


def health_check(server: Server, responds: bool) -> None:
    if server.healthy and not responds:
        print(f"health check: {server.name} failed, removed from pool")
    server.healthy = responds


health_check(servers[2], responds=False)        # C-old crashes
for now in range(10):
    lb.pick(servers, now).accept(now)
print({s.name: s.handled for s in servers})
```

```output
health check: C-old failed, removed from pool
{'A': 7, 'B': 3, 'C-old': 0}
```

The crashed server received **zero** requests. Customers never noticed it died.

## 🌍 Where you've seen it

- **Nginx and HAProxy** are the classic open-source L7/L4 balancers. `upstream` blocks with `least_conn;` are exactly today's code.
- **AWS ALB / NLB, Google Cloud Load Balancing, Azure Front Door** are managed balancers.
- **Kubernetes Services** balance traffic across pods and use readiness probes as health checks.
- **Supermarket checkouts:** you pick the shortest queue (least connections), not "the next till in order".

## ⚠️ When NOT to use it

With a single server and no plans to add more, a load balancer only adds cost and a hop. And don't try to fix stateful servers with sticky sessions forever: make them stateless instead.

## 🧠 Quick check

Your health check endpoint returns `200 OK` as long as the web process is running. The database is down, and every real request fails. What's wrong?

<details><summary>Show answer</summary>
The health check is too shallow. It says "healthy" while the server can't do any real work, so the balancer keeps sending traffic to it. A good readiness check verifies critical dependencies (can it reach the database and cache?). Keep it cheap, and keep a separate "liveness" check for "the process is alive" so a DB outage doesn't cause every server to be restarted.
</details>

## 🏋️ Try it yourself

Implement **weighted round robin** where A and B have weight 4 and C-old has weight 1. Run the simulation. How does it compare with least connections? When would you prefer weights over least connections?

> **Today's takeaway:** A load balancer spreads requests and skips failed servers. Choose an algorithm that matches your traffic (least connections when request times vary), and make health checks test whether a server can really do its job.
