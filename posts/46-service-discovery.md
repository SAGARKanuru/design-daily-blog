---
title: "Service Discovery: “Which IP Is the ETA Service on Today?”"
summary: Autoscaling added and removed servers every few minutes, but service addresses were hard-coded in config files. Service discovery lets services find each other, and stop calling the dead ones.
topic: Resilience
---

<p class="hook">The autoscaler did its job on IPL night: it added 12 new ETA-service instances. Nothing used them. The ordering service still had the three original IP addresses in a config file, and one of those servers had already been shut down. One in three ETA calls went to a machine that no longer existed.</p>

## 📘 The theory

> **Service discovery is how services find the current network locations of the other services they depend on, in an environment where instances come and go all the time.**

**In plain words:** a live phone directory for your system. Instances add themselves when they start, keep confirming "I'm still here", and disappear from the directory when they stop. Callers look up the directory instead of remembering phone numbers.

### Key ideas

- **Why it's needed:** with autoscaling, containers and rolling deploys, instance addresses change constantly. Hard-coded IP lists go stale within hours.
- **Service registry:** the directory itself (**Consul**, **etcd**, **ZooKeeper**, **Eureka**, or Kubernetes' own API). It must be highly available, because everything depends on it.
- **Registration:**
  - **Self-registration:** each instance registers itself on start-up and deregisters on clean shutdown.
  - **Third-party registration:** the platform (Kubernetes, a sidecar, the autoscaler) registers instances for them.
- **Health and liveness:** registrations carry a **TTL**. Instances must **heartbeat** to renew it, and instances that crash without deregistering simply expire.
- **Client-side vs. server-side discovery:**
  - **Client-side:** the caller asks the registry and load-balances across the instances itself (Netflix Eureka + Ribbon). Fewer hops, but each client needs discovery logic.
  - **Server-side:** the caller sends requests to a fixed address (a load balancer or a Kubernetes Service), and *it* looks up the healthy instances. Clients stay simple.
- **DNS-based discovery:** service names resolve to the current instances (`eta.service.consul`, `eta.default.svc.cluster.local`). It works with any client, but watch DNS caching TTLs.

### Structure

```text
   eta-1 ──register + heartbeat──┐
   eta-2 ──register + heartbeat──┤      ┌──────────────────────┐
   eta-3 ✖ (crashed, no beats) ──┼────► │  SERVICE REGISTRY    │  eta: [eta-1, eta-2, eta-4]
   eta-4 ──register (autoscaled)─┘      │  TTL 15 s per entry  │  (eta-3 expired)
                                        └──────────▲───────────┘
   ordering service ──── lookup("eta") ────────────┘ ──► call a healthy instance
```

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| Autoscaling and deploys just work | The registry is critical infrastructure (run it HA) |
| Dead instances disappear automatically | Brief windows where a dead instance is still listed (until its TTL expires) |
| No config changes when instances move | Clients must cache lookups and handle failures |

## 🍛 Real-time example: FoodDash

### The situation

The ordering service calls the ETA service. Over 40 seconds: three instances start, eta-3 crashes without deregistering, the autoscaler adds eta-4, and eta-2 is shut down cleanly during a deploy.

### Applying the theory

A registry with TTLs and heartbeats, and a client that does client-side round-robin over the healthy instances:

```python
class ServiceRegistry:
    def __init__(self, ttl_seconds: int = 15):
        self.ttl = ttl_seconds
        self.entries: dict[str, dict[str, tuple[str, int]]] = {}   # service → id → (address, expires)

    def register(self, service: str, instance_id: str, address: str, now: int) -> None:
        self.entries.setdefault(service, {})[instance_id] = (address, now + self.ttl)

    def heartbeat(self, service: str, instance_id: str, now: int) -> None:
        address, _ = self.entries[service][instance_id]
        self.entries[service][instance_id] = (address, now + self.ttl)

    def deregister(self, service: str, instance_id: str) -> None:
        self.entries[service].pop(instance_id, None)

    def lookup(self, service: str, now: int) -> list[tuple[str, str]]:
        alive = {i: e for i, e in self.entries.get(service, {}).items() if e[1] > now}
        self.entries[service] = alive                       # forget expired instances
        return sorted((i, addr) for i, (addr, _) in alive.items())


class DiscoveryClient:
    def __init__(self, registry: ServiceRegistry):
        self.registry, self.counter = registry, 0

    def call(self, service: str, now: int) -> str:
        instances = self.registry.lookup(service, now)
        if not instances:
            return "no healthy instances!"
        instance_id, address = instances[self.counter % len(instances)]
        self.counter += 1
        return f"{instance_id} ({address})"
```

Now replay the 40 seconds:

```python
registry = ServiceRegistry(ttl_seconds=15)
client = DiscoveryClient(registry)

for i, ip in enumerate(["10.0.1.11", "10.0.1.12", "10.0.1.13"], start=1):
    registry.register("eta", f"eta-{i}", f"{ip}:8080", now=0)

timeline = {
    0: "3 instances start",
    10: "eta-3 crashes (no more heartbeats)",
    20: "autoscaler adds eta-4",
    30: "eta-2 shut down cleanly for a deploy",
}
for now in range(0, 41, 5):
    for inst in ("eta-1", "eta-2", "eta-4"):                 # live instances heartbeat every 5 s
        alive = inst in registry.entries.get("eta", {})
        if alive and not (inst == "eta-2" and now >= 30):
            registry.heartbeat("eta", inst, now)
    if now < 10:
        registry.heartbeat("eta", "eta-3", now)
    if now == 20:
        registry.register("eta", "eta-4", "10.0.2.21:8080", now)
    if now == 30:
        registry.deregister("eta", "eta-2")

    healthy = [i for i, _ in registry.lookup("eta", now)]
    note = f"  ← {timeline[now]}" if now in timeline else ""
    print(f"t={now:>2}s registry: {', '.join(healthy):<22} call → {client.call('eta', now)}{note}")
```

```output
t= 0s registry: eta-1, eta-2, eta-3    call → eta-1 (10.0.1.11:8080)  ← 3 instances start
t= 5s registry: eta-1, eta-2, eta-3    call → eta-2 (10.0.1.12:8080)
t=10s registry: eta-1, eta-2, eta-3    call → eta-3 (10.0.1.13:8080)  ← eta-3 crashes (no more heartbeats)
t=15s registry: eta-1, eta-2, eta-3    call → eta-1 (10.0.1.11:8080)
t=20s registry: eta-1, eta-2, eta-4    call → eta-2 (10.0.1.12:8080)  ← autoscaler adds eta-4
t=25s registry: eta-1, eta-2, eta-4    call → eta-4 (10.0.2.21:8080)
t=30s registry: eta-1, eta-4           call → eta-1 (10.0.1.11:8080)  ← eta-2 shut down cleanly for a deploy
t=35s registry: eta-1, eta-4           call → eta-4 (10.0.2.21:8080)
t=40s registry: eta-1, eta-4           call → eta-1 (10.0.1.11:8080)
```

eta-3 crashed at t = 10, but it stays listed until its last heartbeat's TTL runs out (15 seconds). That's the window where a caller can still hit a dead instance, which is why **retries and circuit breakers** (yesterday) go hand in hand with discovery. eta-4 starts receiving traffic the moment it registers, and eta-2 disappears **immediately** because it deregistered cleanly.

## 🌍 Where you've seen it

- **Kubernetes:** every `Service` gets a DNS name, and kube-proxy (server-side discovery) routes to pods that pass their **readiness probes**.
- **HashiCorp Consul** (DNS and HTTP APIs, health checks), **Netflix Eureka**, **etcd** (also Kubernetes' own data store).
- **Service meshes** (Istio, Linkerd) handle discovery, load balancing, retries and circuit breaking in a sidecar next to each service.

## ⚠️ When NOT to use it

If you have a handful of services on fixed servers that rarely change, a config file or plain DNS records are simpler. If you run on Kubernetes, use its built-in Services rather than adding a separate registry, unless you need features it doesn't have.

## 🧠 Quick check

The registry cluster goes down for two minutes. Should every service immediately stop calling its dependencies?

<details><summary>Show answer</summary>
No. Clients should <strong>cache</strong> the last known list of instances and keep using it (with retries and circuit breakers to skip dead ones) until the registry is back. Discovery data changes slowly compared with request rates, so a slightly stale list is far better than no list. That's also why the registry itself must be run in HA mode.
</details>

## 🏋️ Try it yourself

Add **graceful shutdown**: when an instance receives a shutdown signal, it should deregister first, wait a few seconds for in-flight requests to finish, and only then exit. Simulate requests in flight at the moment eta-2 is shut down, and show none of them fail.

> **Today's takeaway:** Let instances register themselves and heartbeat, let a registry expire the silent ones, and have callers look up healthy instances instead of hard-coding addresses. Then autoscaling and deploys stop breaking your calls.
