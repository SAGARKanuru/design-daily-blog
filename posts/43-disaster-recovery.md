---
title: "Disaster Recovery: The Script That Deleted Every Order at 2:14 PM"
summary: High availability faithfully copied a destructive mistake to every replica in milliseconds. Disaster recovery is the plan for when things go badly wrong: RPO, RTO, backups, point-in-time recovery, and drills.
topic: Reliability
---

<p class="hook">2:14 PM. A cleanup script meant for the test database ran against production: <code>DELETE FROM orders</code>. Within 50 milliseconds, high availability had faithfully copied the deletion to every replica in both zones. Redundancy protects you from broken machines. It doesn't protect you from wrong commands.</p>

## 📘 The theory

> **Disaster recovery (DR) is the set of policies, tools and procedures that let you restore systems and data after a major failure: a deleted table, ransomware, a region outage, a bad deployment.**

**In plain words:** HA keeps you running when *a part* breaks. DR gets you back when *something big* goes wrong, including mistakes that HA copies everywhere instantly.

### Key ideas

- **RPO (Recovery Point Objective):** how much data you can afford to **lose**, measured in time. "RPO = 5 minutes" means losing at most the last 5 minutes of writes.
- **RTO (Recovery Time Objective):** how long you can afford to be **down** before service is restored.
- **Backups:**
  - **Full snapshot:** a complete copy at a point in time.
  - **Incremental / log-based:** only the changes since the last backup. For databases, that's the **write-ahead log (WAL)** or binlog.
  - **Point-in-time recovery (PITR):** restore the latest snapshot *before* the incident, then replay the log **up to one second before the mistake**.
- **The 3-2-1 rule:** 3 copies of your data, on 2 different kinds of storage, with 1 copy off-site (another region or account). Ransomware-era addition: keep one **immutable** copy that can't be deleted, even by an admin.
- **DR strategies** (from cheapest and slowest to most expensive and fastest):

| Strategy | What runs in the DR region | Typical RPO | Typical RTO |
|---|---|---|---|
| **Backup & restore** | Nothing, just backups | Hours | Hours to a day |
| **Pilot light** | Core data replicated, servers off | Minutes | Tens of minutes |
| **Warm standby** | A scaled-down copy, running | Seconds to minutes | Minutes |
| **Multi-site active–active** | Full capacity in both regions | Near zero | Near zero |

- **A backup you've never restored is a hope, not a backup.** Run regular **DR drills**: actually restore, time it, and compare it with your RTO.
- **Runbooks:** written, step-by-step recovery procedures, so the plan doesn't depend on the one engineer who knows it.

### Structure (PITR)

```text
  Sun 02:00          Mon 14:14:07              Mon 14:14:08
  [ full snapshot ]──WAL──WAL──WAL──WAL──► │ ✔ last good write  │ 💥 DELETE FROM orders
        │                                 │
        └─ restore snapshot ─► replay WAL up to 14:14:07 ─► orders back, RPO ≈ 1 s
```

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| Survive mistakes, ransomware and region outages | Storage for backups and logs |
| A known, tested recovery time | Drills take real engineering time |
| Compliance (finance, payments) | Faster DR strategies cost much more |

## 🍛 Real-time example: FoodDash

### The situation

FoodDash takes a nightly snapshot and archives the database's change log continuously. Nobody had ever tried a restore. Let's do the first real one, against the 2:14 PM incident.

### Applying the theory

A tiny database that keeps a change log (like a WAL) and nightly snapshots:

```python
import copy


class Database:
    def __init__(self):
        self.orders: dict[int, int] = {}
        self.wal: list[tuple[int, str, int | None, int | None]] = []   # (time, op, id, total)
        self.snapshots: list[tuple[int, dict]] = []

    def insert(self, t: int, order_id: int, total: int) -> None:
        self.orders[order_id] = total
        self.wal.append((t, "insert", order_id, total))

    def delete_all(self, t: int) -> None:
        self.orders.clear()
        self.wal.append((t, "delete_all", None, None))

    def snapshot(self, t: int) -> None:
        self.snapshots.append((t, copy.deepcopy(self.orders)))


def restore_to(db: Database, target_time: int) -> dict[int, int]:
    """Point-in-time recovery: latest snapshot before the target, then replay the log."""
    snap_time, state = max((s for s in db.snapshots if s[0] <= target_time), key=lambda s: s[0])
    state = copy.deepcopy(state)
    for t, op, order_id, total in db.wal:
        if snap_time < t <= target_time:
            if op == "insert":
                state[order_id] = total
            elif op == "delete_all":
                state.clear()
    return state


db = Database()
db.insert(100, 1001, 672)
db.insert(200, 1002, 450)
db.snapshot(300)                          # nightly snapshot
db.insert(400, 1003, 229)                 # orders keep coming in after the snapshot
db.insert(500, 1004, 1320)
db.delete_all(514)                        # 💥 2:14 PM: the wrong script
db.insert(520, 1005, 380)                 # a new order after the incident

print("Live database now:     ", db.orders)
print("Snapshot only (RPO bad):", restore_to(db, 300))
print("PITR to t=513:          ", restore_to(db, 513))
```

```output
Live database now:      {1005: 380}
Snapshot only (RPO bad): {1001: 672, 1002: 450}
PITR to t=513:           {1001: 672, 1002: 450, 1003: 229, 1004: 1320}
```

Restoring only the snapshot would have lost orders 1003 and 1004. **PITR** to one second before the mistake brings back everything. Order 1005 arrived *after* the incident, so it's merged back in from the live database once the restore is done.

### Choosing a DR strategy for each service

Not every service needs the same protection. Here's the team's decision helper:

```python
STRATEGIES = [   # (name, worst RPO in minutes, worst RTO in minutes, relative monthly cost)
    ("multi-site active–active", 0, 1, "₹₹₹₹"),
    ("warm standby", 1, 15, "₹₹₹"),
    ("pilot light", 15, 60, "₹₹"),
    ("backup & restore", 24 * 60, 24 * 60, "₹"),
]


def cheapest_strategy(rpo_min: int, rto_min: int) -> str:
    for name, rpo, rto, cost in reversed(STRATEGIES):          # try the cheapest first
        if rpo <= rpo_min and rto <= rto_min:
            return f"{name} ({cost})"
    return "multi-site active–active (₹₹₹₹)"


needs = {"Wallet & payments": (0, 5), "Ordering": (1, 15), "Menus": (60, 120),
         "Analytics warehouse": (24 * 60, 48 * 60)}
for service, (rpo, rto) in needs.items():
    print(f"{service:<20} RPO {rpo:>4} min, RTO {rto:>4} min → {cheapest_strategy(rpo, rto)}")
```

```output
Wallet & payments    RPO    0 min, RTO    5 min → multi-site active–active (₹₹₹₹)
Ordering             RPO    1 min, RTO   15 min → warm standby (₹₹₹)
Menus                RPO   60 min, RTO  120 min → pilot light (₹₹)
Analytics warehouse  RPO 1440 min, RTO 2880 min → backup & restore (₹)
```

Paying for active–active everywhere would have tripled the bill. Matching the strategy to each service's RPO and RTO puts the money where losing data actually hurts.

## 🌍 Where you've seen it

- **PostgreSQL PITR** (base backup + archived WAL), **AWS RDS automated backups**, **MySQL binlog replay**.
- **RBI guidelines** require Indian banks and payment companies to run DR sites and regular drills.
- The **GitLab database incident of 2017** is a famous public postmortem: several backup methods had silently failed, and a restore had never been tested.

## ⚠️ When NOT to use it

There's no "not using" DR, but there is over-engineering it. A side project needs nightly backups to another region and one tested restore, not a warm standby. Set RPO and RTO with the business first, then pick the cheapest strategy that meets them.

## 🧠 Quick check

You have database replicas in two zones with synchronous replication. Do you still need backups?

<details><summary>Show answer</summary>
Yes. Replication copies <strong>every change</strong>, including the bad ones: a <code>DELETE</code>, a buggy migration, or ransomware encrypting rows, all replicated within milliseconds. Only backups and logs let you go <em>back in time</em> to before the mistake. Replication is for availability. Backups are for recovery.
</details>

## 🏋️ Try it yourself

Run a **DR drill** on the code above: add a function that restores to a target time, compares the result with a known-good checksum of the orders, and reports the "restore time" by counting how many log entries had to be replayed. Then add a snapshot every 100 time units and see how the replay work changes.

> **Today's takeaway:** Agree RPO and RTO for each service, keep 3-2-1 backups plus continuous logs for point-in-time recovery, and practise restoring. Redundancy copies your mistakes instantly. Only backups let you undo them.
