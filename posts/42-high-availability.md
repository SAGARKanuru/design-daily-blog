---
title: "High Availability: From 99% to 99.99%, and the Split-Brain That Almost Doubled Charges"
summary: FoodDash promised restaurants "always on". The maths of nines, single points of failure, redundancy, and failover, including the dangerous moment when two databases both think they're the leader.
topic: Reliability
---

<p class="hook">"99% uptime" sounded great in the sales deck. Then a restaurant owner did the maths: 99% means more than 3½ days of downtime a year, and three of those days could be Fridays. FoodDash needed to understand what "available" really costs.</p>

## 📘 The theory

> **Availability is the share of time a system is working and able to serve requests. High availability (HA) means designing so that no single failure takes the whole system down.**

**In plain words:** things *will* break: servers, disks, networks, whole data centres. HA is not about preventing failure. It's about **surviving** it automatically, quickly enough that users barely notice.

### Key ideas

- **The nines:**

| Availability | Downtime per year | Downtime per month |
|---|---|---|
| 99% ("two nines") | ~3.65 days | ~7.3 hours |
| 99.9% | ~8.8 hours | ~44 minutes |
| 99.99% | ~53 minutes | ~4.4 minutes |
| 99.999% ("five nines") | ~5 minutes | ~26 seconds |

- **SLI / SLO / SLA:** an **SLI** is what you measure (successful requests ÷ total). An **SLO** is your internal target (99.95%). An **SLA** is the contractual promise, with penalties.
- **Single point of failure (SPOF):** any component whose failure takes everything down. HA design starts by hunting these down.
- **Availability maths:**
  - Components **in series** (all needed): multiply, so `A_total = A1 × A2 × A3`. Every extra dependency *lowers* availability.
  - Components **in parallel** (any one is enough): `A = 1 − (1 − A1)ⁿ`. Redundancy *raises* it dramatically.
- **Redundancy patterns:**
  - **Active–active:** all copies serve traffic, and a failed one is simply removed (stateless app servers).
  - **Active–passive (hot standby):** a standby takes over on failure (typical for databases).
- **Failure detection:** health checks and **heartbeats**. Declare a node dead after several missed heartbeats, not just one, to avoid flapping.
- **Split-brain:** after a network glitch, the old leader comes back still believing it's the leader. **Two** nodes now accept writes. The fix is **fencing**: every new leader gets a higher **epoch (term) number**, and storage rejects writes from older epochs.
- **Spread the risk:** put copies in different **availability zones** (separate data centres), so one fire or power cut doesn't take out every copy.

### Structure

```text
            ┌── AZ-1 (Mumbai a) ─────┐      ┌── AZ-2 (Mumbai b) ─────┐
  users ──► │ LB ─► app ×3            │ ◄──► │ LB ─► app ×3            │   active–active
            │ Redis primary           │      │ Redis replica           │
            │ DB PRIMARY  (epoch 7)   │ ───► │ DB STANDBY              │   active–passive
            └─────────────────────────┘ sync └─────────────────────────┘
                     ▲ heartbeats every second, failover after 3 missed
```

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| Survives server and even data-centre failures | Roughly 2× infrastructure for redundant parts |
| Fewer 2 AM pages, failover is automatic | Failover logic is subtle (split-brain, data loss) |
| You can promise and keep an SLA | Each extra nine costs far more than the last |

## 🍛 Real-time example: FoodDash

### The situation

The order path goes through a load balancer, an app server, Redis and the database: **one of each**. The team wants to know their real availability, and what redundancy buys.

### Step 1: do the maths

```python
def downtime(availability: float) -> str:
    minutes = (1 - availability) * 365 * 24 * 60
    return f"{minutes / 60:.1f} h/year" if minutes >= 60 else f"{minutes:.0f} min/year"


def series(*parts: float) -> float:
    total = 1.0
    for a in parts:
        total *= a
    return total


def parallel(a: float, copies: int) -> float:
    return 1 - (1 - a) ** copies


LB, APP, CACHE, DB = 0.9999, 0.99, 0.999, 0.999

single = series(LB, APP, CACHE, DB)
redundant = series(parallel(LB, 2), parallel(APP, 3), parallel(CACHE, 2), parallel(DB, 2))

print(f"One of each:     {single:.4%}  → {downtime(single)}")
print(f"With redundancy: {redundant:.4%}  → {downtime(redundant)}")
```

```output
One of each:     98.7922%  → 105.8 h/year
With redundancy: 99.9997%  → 2 min/year
```

Notice how the single chain is **worse than its weakest part**, because every dependency multiplies in more risk. Redundancy turns about four days of downtime a year into well under an hour.

### Step 2: failover with heartbeats and fencing

The database pair uses a monitor that promotes the standby after 3 missed heartbeats. Each promotion increases the **epoch**, and storage only accepts writes from the current epoch:

```python
class Storage:
    def __init__(self):
        self.current_epoch, self.rows = 1, []

    def write(self, node: str, epoch: int, row: str) -> str:
        if epoch < self.current_epoch:
            return f"REJECTED {node} (epoch {epoch} < {self.current_epoch}): {row}"
        self.rows.append(row)
        return f"ok        {node} (epoch {epoch}): {row}"


class FailoverMonitor:
    def __init__(self, storage: Storage, max_missed: int = 3):
        self.storage, self.max_missed = storage, max_missed
        self.leader, self.standby, self.missed = "db-1", "db-2", 0

    def tick(self, heartbeat_received: bool, t: int) -> None:
        self.missed = 0 if heartbeat_received else self.missed + 1
        if self.missed == self.max_missed:
            self.storage.current_epoch += 1
            self.leader, self.standby = self.standby, self.leader
            print(f"t={t}s: {self.max_missed} heartbeats missed → promote {self.leader} "
                  f"(epoch {self.storage.current_epoch})")


storage = Storage()
monitor = FailoverMonitor(storage)

print(storage.write("db-1", 1, "order 1001"))
for t, beat in enumerate([True, True, False, False, False], start=1):   # db-1's network drops
    monitor.tick(beat, t)

print(storage.write("db-2", storage.current_epoch, "order 1002"))       # new leader works
print(storage.write("db-1", 1, "charge ₹672 for order 1001 again"))      # old leader wakes up!
```

```output
ok        db-1 (epoch 1): order 1001
t=5s: 3 heartbeats missed → promote db-2 (epoch 2)
ok        db-2 (epoch 2): order 1002
REJECTED db-1 (epoch 1 < 2): charge ₹672 for order 1001 again
```

When db-1's network came back, it still believed it was the leader and tried to write. Without the epoch check, that write would have gone through: two leaders, conflicting data, and possibly a customer charged twice. **Fencing** turned a split-brain into a rejected write.

## 🌍 Where you've seen it

- **AWS Multi-AZ RDS, Google Cloud SQL HA, Azure zone-redundant databases:** managed active–passive failover.
- **Raft and Paxos** (used by etcd, Consul, CockroachDB) are consensus algorithms built around terms and epochs to prevent split-brain.
- **UPI's published uptime figures** for each bank are SLIs that people actually check.

## ⚠️ When NOT to use it

Not everything needs four nines. An internal admin dashboard can be down for an hour, and an analytics batch job can just retry tomorrow. Set the target per service based on business impact. Every extra nine roughly multiplies cost and complexity.

## 🧠 Quick check

Your app depends on 10 services in series, each at 99.9%. What's the best availability you can promise?

<details><summary>Show answer</summary>
0.999¹⁰ ≈ <strong>99.0%</strong>: about 3.6 days of downtime a year, even though every service is "three nines". This is why HA systems reduce hard dependencies, make some features optional (show the menu even if reviews are down), and use timeouts and circuit breakers (Day 45) so one failing dependency doesn't fail the whole request.
</details>

## 🏋️ Try it yourself

Add **flapping protection** to the monitor: after a failover, don't allow another one for 60 seconds, and require 5 consecutive good heartbeats before a recovered node counts as a healthy standby. Simulate a network that goes up and down every second.

> **Today's takeaway:** Find and remove single points of failure, add redundancy across zones, detect failures with heartbeats, and fence old leaders with epoch numbers. Availability is designed in; it isn't a hope.
