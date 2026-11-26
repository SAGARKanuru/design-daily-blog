---
title: "Replication: “I Changed My Address, Why Is the Rider Going to My Old One?”"
summary: FoodDash added read replicas to spread database load. Then customers saw their own changes disappear for a few seconds. Replication, lag, and the read-your-writes fix.
topic: Databases
---

<p class="hook">Ravi updated his delivery address, tapped "Place order", and the order went to his <em>old</em> address. The update had saved. The order was placed by reading a replica that was 3 seconds behind.</p>

## 📘 The theory

> **Replication means keeping copies of the same data on several machines, connected by a network.** — Martin Kleppmann, *Designing Data-Intensive Applications*

**In plain words:** one database is a bottleneck for reads and a single point of failure. Keep several copies. The catch is that copies take time to catch up, and your app must cope with that.

### Why replicate?

1. **Scale reads:** spread the queries across replicas. Food-delivery apps read far more than they write.
2. **High availability:** if the primary dies, promote a replica (Day 42).
3. **Lower latency:** a replica close to users, in another region.

### Key ideas

- **Leader–follower (primary–replica):** all writes go to the **leader**. It streams changes (its write-ahead log) to **followers**, and reads can go to any follower. This is the most common setup (PostgreSQL, MySQL, MongoDB replica sets).
- **Synchronous vs. asynchronous replication:**
  - **Sync:** the write only succeeds once a follower confirms it. No data loss on failover, but slower, and a stuck follower blocks writes.
  - **Async:** the leader confirms immediately and followers catch up later. Fast, but followers **lag**, and the last few writes can be lost if the leader dies.
  - **Semi-sync:** at least one follower is synchronous, and the rest are async. A common compromise.
- **Replication lag:** how far behind a follower is. Usually milliseconds, but under load it can be seconds, and that's when bugs appear.
- **Consistency guarantees you might need:**
  - **Read-your-writes:** after *I* change something, *I* must see it.
  - **Monotonic reads:** I shouldn't see newer data and then older data on the next refresh.
- **Multi-leader and leaderless** (Cassandra, DynamoDB-style) setups accept writes in several places, using **quorums**: with N copies, write to W and read from R, where **W + R > N** guarantees that a read overlaps the latest write.

### Structure

```text
                writes ──► LEADER (primary) ── WAL stream ──┬──► follower-1  (lag 20 ms)
   app ─┤                                                    ├──► follower-2  (lag 3 s ⚠️)
                reads  ──► any follower (load spread)  ◄─────┘
```

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| Read capacity grows with each replica | **Stale reads** because of lag |
| A ready copy for failover | Async: recent writes can be lost on failover |
| Geographic reads close to users | More complex routing and monitoring |

## 🍛 Real-time example: FoodDash

### The situation

FoodDash routes **all reads** to replicas and **all writes** to the primary. Normally the replicas are milliseconds behind. Under dinner-rush load, replica-2 falls 3 seconds behind.

### Applying the theory

A small model of async replication, with a controllable clock and a per-replica lag:

```python
class Primary:
    def __init__(self):
        self.data, self.log, self.lsn = {}, [], 0     # LSN = log sequence number

    def write(self, key, value, now):
        self.lsn += 1
        self.data[key] = value
        self.log.append((self.lsn, now, key, value))
        return self.lsn


class Replica:
    def __init__(self, name, primary, lag_seconds):
        self.name, self.primary, self.lag = name, primary, lag_seconds
        self.data, self.applied_lsn = {}, 0

    def catch_up(self, now):
        for lsn, written_at, key, value in self.primary.log:
            if lsn > self.applied_lsn and written_at + self.lag <= now:
                self.data[key] = value
                self.applied_lsn = lsn

    def read(self, key, now):
        self.catch_up(now)
        return self.data.get(key)


primary = Primary()
replica = Replica("replica-2", primary, lag_seconds=3)

primary.write("address:ravi", "Indiranagar 12th Main", now=0)
replica.catch_up(now=10)                                   # an old address, fully replicated

primary.write("address:ravi", "Whitefield, ITPL Road", now=100)   # Ravi moves
print("Order placed at t=101 reads:", replica.read("address:ravi", now=101))
print("Same read at t=104:        ", replica.read("address:ravi", now=104))
```

```output
Order placed at t=101 reads: Indiranagar 12th Main
Same read at t=104:         Whitefield, ITPL Road
```

The write succeeded. The replica just hadn't caught up yet, and the order was placed with the old address.

### Fix: read-your-writes

When a user writes, remember the primary's **LSN** for that user. For their next reads, use a replica only if it has applied at least that LSN; otherwise read from the primary:

```python
class ReadRouter:
    def __init__(self, primary, replicas):
        self.primary, self.replicas = primary, replicas
        self.last_write_lsn: dict[str, int] = {}          # per user (in production: in their session)

    def write(self, user, key, value, now):
        self.last_write_lsn[user] = self.primary.write(key, value, now)

    def read(self, user, key, now):
        needed = self.last_write_lsn.get(user, 0)
        for r in self.replicas:
            r.catch_up(now)
            if r.applied_lsn >= needed:
                return r.data.get(key), r.name
        return self.primary.data.get(key), "primary"      # no replica is fresh enough


primary = Primary()
replicas = [Replica("replica-1", primary, 3), Replica("replica-2", primary, 3)]
router = ReadRouter(primary, replicas)

router.write("ravi", "address:ravi", "Indiranagar 12th Main", now=0)     # old address
router.write("ravi", "address:ravi", "Whitefield, ITPL Road", now=100)   # Ravi moves
print("Ravi at t=101:", router.read("ravi", "address:ravi", now=101))
print("Asha at t=101:", router.read("asha", "address:ravi", now=101))
print("Ravi at t=104:", router.read("ravi", "address:ravi", now=104))
```

```output
Ravi at t=101: ('Whitefield, ITPL Road', 'primary')
Asha at t=101: ('Indiranagar 12th Main', 'replica-1')
Ravi at t=104: ('Whitefield, ITPL Road', 'replica-1')
```

Ravi always sees his own change: from the primary while the replicas lag, then from a replica once they've caught up. Other users still read from replicas (seeing the old value for a moment, which is fine for them), so the primary isn't flooded.

### Quorums in one line

With 3 copies, writing to 2 and reading from 2 means every read overlaps at least one copy with the latest write:

```python
N, W, R = 3, 2, 2
print(f"N={N}, W={W}, R={R}: always read the latest write? {W + R > N}")
print(f"N={N}, W=1, R=1: always read the latest write? {1 + 1 > N}")
```

```output
N=3, W=2, R=2: always read the latest write? True
N=3, W=1, R=1: always read the latest write? False
```

## 🌍 Where you've seen it

- **PostgreSQL streaming replication**, **MySQL replicas** and **AWS RDS read replicas**: the setup in this post.
- **Cassandra and DynamoDB** let you choose consistency levels per query (`QUORUM`, `ONE`).
- **Social media:** you sometimes see your own post, but a friend sees it a few seconds later. That's read-your-writes for you, eventual consistency for them.

## ⚠️ When NOT to use it

If your database is nowhere near its read limit, replicas add cost and consistency bugs for no benefit. And never send reads that **must** be current (payment status right after paying, wallet balance before a debit) to an async replica.

## 🧠 Quick check

The primary crashes. The team promotes replica-2, which was 3 seconds behind, using async replication. What happened to orders placed in those 3 seconds?

<details><summary>Show answer</summary>
They're <strong>lost</strong> from the new primary: they existed only on the crashed machine. That's the trade-off of async replication. To avoid it, use synchronous or semi-synchronous replication for at least one replica, so a confirmed write always exists on two machines, and promote that replica. Day 42 covers failover in detail.
</details>

## 🏋️ Try it yourself

Implement **monotonic reads**: pin each user to one replica (hash their user id) so a refresh never jumps from a fresher replica to a staler one. Show a sequence of reads that goes backwards in time without pinning, and doesn't with it.

> **Today's takeaway:** Replicas scale reads and give you a standby, but they lag. Route a user's reads after their own writes to a copy that's caught up, and keep must-be-current reads on the primary.
