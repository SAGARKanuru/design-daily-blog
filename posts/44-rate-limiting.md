---
title: "Rate Limiting: The Bot That Ran Up a ₹2 Lakh SMS Bill Overnight"
summary: A bot hammered the "send OTP" endpoint all night, and FoodDash paid for every SMS. Rate limiting stops abuse and protects capacity. Fixed windows, token buckets, and the edge case that lets bursts through.
topic: Resilience
---

<p class="hook">The finance team's Monday message: "Why did we send 8 lakh OTP SMSes on Sunday night?" A bot had found the login endpoint and was requesting OTPs for random numbers, 900 a minute. Each SMS cost FoodDash 25 paise, and nothing told the bot to slow down.</p>

## 📘 The theory

> **Rate limiting controls how many requests a client can make in a period of time. Requests over the limit are rejected (usually with HTTP 429 Too Many Requests) or delayed.**

**In plain words:** a bouncer with a counter. Everyone gets in, but nobody gets to walk in 900 times a minute.

### Why rate limit?

- **Stop abuse:** OTP flooding, password and coupon brute-forcing, scraping.
- **Protect capacity:** one runaway client (or a buggy retry loop) shouldn't starve everyone else.
- **Control costs:** SMS, maps and payment APIs charge per call.
- **Fair use and business tiers:** a free API plan gets 100 calls a minute, a paid plan gets 10,000.

### The main algorithms

| Algorithm | How it works | ✅ | ⚠️ |
|---|---|---|---|
| **Fixed window** | Count requests per clock minute; reset at :00 | Simple, cheap | **Boundary burst**: 2× the limit across a window edge |
| **Sliding window log** | Keep timestamps of recent requests; count those within the last 60 s | Exact | Memory per request |
| **Sliding window counter** | Blend the current and previous window counts | Cheap and smooth | Approximate |
| **Token bucket** | A bucket holds N tokens and refills at a steady rate; each request spends one | Allows short bursts, enforces the average rate | Two parameters to tune |
| **Leaky bucket** | Requests queue and drain at a fixed rate | Perfectly smooth output | Adds delay; queue can fill |

### Key ideas

- **What to limit by:** user id, API key, phone number, IP address, or a combination. For OTP, limit **per phone number and per IP**, because bots rotate both.
- **Where to limit:** at the **API gateway** (Day 38) for broad protection, and inside services for business limits ("3 OTPs per number per 10 minutes").
- **Tell clients what happened:** return `429`, a `Retry-After` header, and ideally `X-RateLimit-Remaining`, so well-behaved clients back off.
- **Distributed limits:** with 20 gateway servers, counters must be shared. That usually means **Redis** (`INCR` + `EXPIRE`, or a small Lua script for token buckets), so every server sees the same count.

### Structure

```text
   request ──► gateway ──► limiter: key = "otp:" + phone
                               │
               ┌───────────────┴────────────────┐
           tokens left?                    bucket empty?
               │ yes                            │
               ▼                                ▼
        forward to service            429 Too Many Requests
                                      Retry-After: 12
```

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| Abuse and runaway costs capped | Legitimate bursts can be rejected if limits are too tight |
| Fair sharing of capacity | Shared counters (Redis) on the hot path |
| Predictable load on backends | Tuning: limits need data, not guesses |

## 🍛 Real-time example: FoodDash

### The situation

The OTP endpoint had no limit. The first fix was "5 OTP requests per phone per minute", using a fixed window. The bot adapted within an hour.

### Step 1: fixed window, and its boundary problem

```python
class FixedWindowLimiter:
    def __init__(self, limit: int, window_seconds: int):
        self.limit, self.window = limit, window_seconds
        self.counts: dict[tuple[str, int], int] = {}

    def allow(self, key: str, now: float) -> bool:
        bucket = (key, int(now // self.window))          # which clock minute are we in?
        self.counts[bucket] = self.counts.get(bucket, 0) + 1
        return self.counts[bucket] <= self.limit


fixed = FixedWindowLimiter(limit=5, window_seconds=60)
bot_times = [57, 57.5, 58, 58.5, 59, 60, 60.5, 61, 61.5, 62]        # 10 requests in 5 seconds
allowed = sum(fixed.allow("otp:98450xxxxx", t) for t in bot_times)
print(f"Fixed window: {allowed} of {len(bot_times)} OTPs sent in 5 seconds (limit is 5/minute)")
```

```output
Fixed window: 10 of 10 OTPs sent in 5 seconds (limit is 5/minute)
```

The bot learned to send 5 requests just before the minute changed and 5 just after: **double** the limit, in five seconds.

### Step 2: token bucket

A bucket starts full with 5 tokens and refills at 5 per minute (one every 12 seconds). Bursts can't exceed the bucket size, and the long-run rate can't exceed the refill rate:

```python
class TokenBucketLimiter:
    def __init__(self, capacity: int, refill_per_second: float):
        self.capacity, self.rate = capacity, refill_per_second
        self.buckets: dict[str, tuple[float, float]] = {}      # key → (tokens, last_refill)

    def allow(self, key: str, now: float) -> tuple[bool, int]:
        tokens, last = self.buckets.get(key, (self.capacity, now))
        tokens = min(self.capacity, tokens + (now - last) * self.rate)
        if tokens >= 1:
            self.buckets[key] = (tokens - 1, now)
            return True, 0
        self.buckets[key] = (tokens, now)
        retry_after = round((1 - tokens) / self.rate)          # seconds until the next token
        return False, retry_after


bucket = TokenBucketLimiter(capacity=5, refill_per_second=5 / 60)
results = [bucket.allow("otp:98450xxxxx", t) for t in bot_times]
print(f"Token bucket: {sum(ok for ok, _ in results)} of {len(bot_times)} OTPs sent in 5 seconds")
print(f"6th request → 429, Retry-After: {results[5][1]}s")

later = bucket.allow("otp:98450xxxxx", 62 + 12)
print("A real user retrying 12 s later:", "sent" if later[0] else "blocked")
```

```output
Token bucket: 5 of 10 OTPs sent in 5 seconds
6th request → 429, Retry-After: 9s
A real user retrying 12 s later: sent
```

The burst stops at 5, the bot is told exactly when to come back, and a genuine user who waits as told gets their OTP.

### Step 3: what the gateway returns

```python
def otp_endpoint(phone: str, now: float, limiter: TokenBucketLimiter) -> tuple[int, dict, str]:
    ok, retry_after = limiter.allow(f"otp:{phone}", now)
    if not ok:
        return 429, {"Retry-After": str(retry_after)}, "Too many OTP requests. Please wait."
    return 200, {}, "OTP sent"


limiter = TokenBucketLimiter(capacity=3, refill_per_second=3 / 600)    # 3 per 10 minutes
for t in (0, 1, 2, 3):
    print(otp_endpoint("98450xxxxx", t, limiter))
```

```output
(200, {}, 'OTP sent')
(200, {}, 'OTP sent')
(200, {}, 'OTP sent')
(429, {'Retry-After': '197'}, 'Too many OTP requests. Please wait.')
```

After the fix, Sunday-night SMS spend dropped by more than 99%. The same limiter now protects the coupon endpoint from brute-forcing.

### In production, with Redis

With 20 gateway servers, the counter must be shared. A fixed-window version takes two Redis commands (shown for reference, not run by the checker):

```py
def allow(r, key, limit, window):
    count = r.incr(key)              # atomic across all gateway servers
    if count == 1:
        r.expire(key, window)        # first request in this window starts the clock
    return count <= limit
```

Token buckets in Redis are usually written as a short Lua script, so the read-refill-spend steps happen atomically.

## 🌍 Where you've seen it

- **"Too many attempts, try again in 30 seconds"** on banking apps and OTP screens.
- **GitHub's API** sends `X-RateLimit-Limit`, `X-RateLimit-Remaining` and `X-RateLimit-Reset` with every response.
- **Nginx `limit_req`** (a leaky bucket), **Cloudflare rate limiting**, **AWS API Gateway throttling** (token bucket).

## ⚠️ When NOT to use it

Don't put tight limits on internal service-to-service calls that are already capacity-planned. Use backpressure and circuit breakers (tomorrow) instead. And don't set limits by guessing: measure normal usage first, then set the limit comfortably above the 99th percentile of real users.

## 🧠 Quick check

The bot switches to a new phone number for every request. Your limit is per phone number. What now?

<details><summary>Show answer</summary>
Layer the limits. Add a per-<strong>IP</strong> limit and a per-<strong>device fingerprint</strong> limit, plus a <strong>global</strong> limit on OTPs to numbers that have never logged in before. Add a CAPTCHA once suspicious patterns appear. Abuse prevention is defence in depth: each limit closes one loophole.
</details>

## 🏋️ Try it yourself

Implement a **sliding window log** limiter (keep a deque of timestamps per key and drop those older than 60 seconds). Run `bot_times` through it. Does it stop the boundary burst? What's its memory cost per key compared with the token bucket?

> **Today's takeaway:** Limit how often each client can call you, at the gateway and for each expensive action. Prefer token buckets to fixed windows so bursts across window edges can't double your limit, and always tell clients when to retry.
