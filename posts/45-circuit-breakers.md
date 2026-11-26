---
title: "Circuit Breakers: How a Slow Maps API Took Down Checkout"
summary: The maps ETA service started hanging for 30 seconds per call. Checkout threads piled up waiting, and the whole app went down with it. Circuit breakers, timeouts, fallbacks and retries with backoff stop one failure from spreading.
topic: Resilience
---

<p class="hook">The maps vendor didn't go down. It got <em>slow</em>: 30 seconds per call instead of 200 ms. Every checkout waited for an ETA. Within four minutes, every app-server thread was stuck waiting on maps, and FoodDash returned errors for everything, including pages that never needed a map.</p>

## 📘 The theory

> **"Once the failures reach a certain threshold, the circuit breaker trips, and all further calls to the circuit breaker return with an error, without the protected call being made at all."** — Martin Fowler (from Michael Nygard's *Release It!*)

**In plain words:** like the circuit breaker in your home's electrical panel. When something downstream misbehaves, stop sending it requests for a while, instead of letting it drag the whole house down. Then carefully test whether it has recovered.

### Key ideas

- **Cascading failure:** a slow dependency is often worse than a dead one. Requests wait, threads and connections run out, and callers fail too, and *their* callers after them.
- **The three states** (this is the State pattern from Day 20):
  - **CLOSED:** normal. Calls go through, and failures are counted.
  - **OPEN:** after N failures, calls fail **immediately** (or use a fallback) without touching the dependency. This protects both you and the struggling service.
  - **HALF-OPEN:** after a cool-down period, let **one** trial call through. Success → CLOSED. Failure → OPEN again.
- **Timeouts:** every remote call needs one. Without a timeout, a breaker can't even notice a failure, because a hung call never fails.
- **Fallbacks:** what to do while the circuit is open: a cached value, a simpler estimate, a default, or hiding the feature ("ETA unavailable").
- **Retries, done carefully:** retry only transient errors, with **exponential backoff** (1 s, 2 s, 4 s...) plus **jitter** (randomness), so thousands of clients don't retry in sync. Retries without a breaker turn a struggling service into a dead one.
- **Bulkheads:** separate pools of threads or connections per dependency, like a ship's watertight compartments, so maps calls can't use up the threads checkout needs.

### Structure

```text
                 failures ≥ 3
        ┌────────┐ ────────────► ┌────────┐
        │ CLOSED │               │  OPEN  │ ── calls fail fast → fallback
        └────────┘ ◄──────┐      └────────┘
             ▲      trial │           │ after 30 s cool-down
             │   succeeds │           ▼
             │            └──── ┌───────────┐
             └───────────────── │ HALF-OPEN │ ── one trial call
                trial fails → OPEN again
```

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| One failing dependency can't take everything down | Thresholds and timeouts must be tuned |
| Fast failures instead of hanging users | Fallbacks must be designed per feature |
| Struggling services get room to recover | Some requests fail that might have succeeded |

## 🍛 Real-time example: FoodDash

### The situation

Checkout calls the maps service for a delivery ETA. From t = 10 s to t = 60 s, the maps vendor times out on every call. We'll make one checkout call every 5 seconds and compare what happens with a circuit breaker and a fallback.

### Applying the theory

```python
class MapsEtaService:
    """The vendor is broken between t=10 and t=60 (every call times out)."""

    def __init__(self):
        self.calls_received = 0

    def eta_minutes(self, km: float, now: int) -> int:
        self.calls_received += 1
        if 10 <= now < 60:
            raise TimeoutError("maps API timed out after 2 s")
        return round(8 + km * 3)


class CircuitOpenError(Exception):
    pass


class CircuitBreaker:
    def __init__(self, failure_threshold: int = 3, reset_timeout: int = 30):
        self.threshold, self.reset_timeout = failure_threshold, reset_timeout
        self.state, self.failures, self.opened_at = "CLOSED", 0, None

    def call(self, fn, now: int, *args):
        if self.state == "OPEN":
            if now - self.opened_at < self.reset_timeout:
                raise CircuitOpenError("circuit open")
            self.state = "HALF_OPEN"                       # cool-down over: allow one trial
        try:
            result = fn(*args, now)
        except TimeoutError:
            self.failures += 1
            if self.state == "HALF_OPEN" or self.failures >= self.threshold:
                self.state, self.opened_at = "OPEN", now
            raise
        self.state, self.failures = "CLOSED", 0
        return result


def fallback_eta(km: float) -> int:
    return round(10 + km * 4)                            # a cautious estimate from distance alone
```

Checkout uses the breaker and falls back when maps is unavailable:

```python
maps, breaker = MapsEtaService(), CircuitBreaker(failure_threshold=3, reset_timeout=30)


def checkout_eta(km: float, now: int) -> str:
    try:
        return f"{breaker.call(maps.eta_minutes, now, km)} min (maps)"
    except CircuitOpenError:
        return f"~{fallback_eta(km)} min (estimate, fast)"
    except TimeoutError:
        return f"~{fallback_eta(km)} min (estimate, after 2 s timeout)"


for now in range(0, 95, 5):
    result = checkout_eta(3.0, now)
    print(f"t={now:>2}s  {result:<38} circuit now: {breaker.state}")
print("Calls that reached the broken maps API:", maps.calls_received, "of", len(range(0, 95, 5)))
```

```output
t= 0s  17 min (maps)                          circuit now: CLOSED
t= 5s  17 min (maps)                          circuit now: CLOSED
t=10s  ~22 min (estimate, after 2 s timeout)  circuit now: CLOSED
t=15s  ~22 min (estimate, after 2 s timeout)  circuit now: CLOSED
t=20s  ~22 min (estimate, after 2 s timeout)  circuit now: OPEN
t=25s  ~22 min (estimate, fast)               circuit now: OPEN
t=30s  ~22 min (estimate, fast)               circuit now: OPEN
t=35s  ~22 min (estimate, fast)               circuit now: OPEN
t=40s  ~22 min (estimate, fast)               circuit now: OPEN
t=45s  ~22 min (estimate, fast)               circuit now: OPEN
t=50s  ~22 min (estimate, after 2 s timeout)  circuit now: OPEN
t=55s  ~22 min (estimate, fast)               circuit now: OPEN
t=60s  ~22 min (estimate, fast)               circuit now: OPEN
t=65s  ~22 min (estimate, fast)               circuit now: OPEN
t=70s  ~22 min (estimate, fast)               circuit now: OPEN
t=75s  ~22 min (estimate, fast)               circuit now: OPEN
t=80s  17 min (maps)                          circuit now: CLOSED
t=85s  17 min (maps)                          circuit now: CLOSED
t=90s  17 min (maps)                          circuit now: CLOSED
Calls that reached the broken maps API: 9 of 19
```

Follow the states: three timeouts (each making a customer wait 2 seconds), then the circuit **opens**, and for 30 seconds checkout answers **instantly** with an estimate, while maps gets no traffic. At the end of the cool-down, one trial call goes through. Maps is still broken, so the circuit opens again. Once maps recovers, the next trial succeeds and the circuit closes. Checkout never went down, and customers saw an ETA the whole time.

### Retries with exponential backoff and jitter

When a call *is* worth retrying, space the retries out, and randomise them so thousands of clients don't all retry at the same moment:

```python
import random


def backoff_delays(attempts: int, base: float = 0.5, cap: float = 8.0, seed: int = 7) -> list[float]:
    rng = random.Random(seed)                                   # seeded, so the output is repeatable
    return [round(rng.uniform(0, min(cap, base * 2 ** n)), 2) for n in range(attempts)]  # "full jitter"


print("Retry delays (s):", backoff_delays(5))
```

```output
Retry delays (s): [0.16, 0.15, 1.3, 0.29, 4.29]
```

## 🌍 Where you've seen it

- **Netflix Hystrix** made circuit breakers famous. Today: **resilience4j** (Java), **Polly** (.NET), **pybreaker** (Python), and **Envoy / Istio outlier detection** in service meshes.
- **AWS SDKs** retry with exponential backoff and jitter by default.
- **The electrical breaker in your home**, the original circuit breaker.

## ⚠️ When NOT to use it

Don't wrap calls to local, in-process code, or a dependency without which the request is pointless and fails fast anyway. Circuit breakers are for **remote** calls that can be slow or flaky, where failing fast or falling back beats waiting.

## 🧠 Quick check

The maps call has no timeout. Can the circuit breaker still protect checkout?

<details><summary>Show answer</summary>
No. A hung call never <em>fails</em>, it just waits, so the breaker never counts a failure and never opens. Threads pile up exactly as in the incident. <strong>Timeouts come first</strong>: they turn slowness into failures the breaker can see. Set them from real latency data (for example, a bit above the 99th percentile).
</details>

## 🏋️ Try it yourself

Change the breaker to trip on **failure rate** instead of a count: open when more than 50% of the last 10 calls failed (with at least 5 calls). Why is a rate better for a busy service than "3 failures in a row"?

> **Today's takeaway:** Give every remote call a timeout, wrap flaky dependencies in a circuit breaker, and have a fallback ready. Failing fast for a while beats letting one slow service drag the whole system down.
