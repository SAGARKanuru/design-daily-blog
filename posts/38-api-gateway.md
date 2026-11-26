---
title: "API Gateway: One Front Door Instead of Nine"
summary: The mobile app called 9 microservices directly, and each one handled auth its own way. An API gateway gives clients one entry point that handles routing, authentication, rate limits and response aggregation.
topic: API Gateway
---

<p class="hook">Opening the FoodDash home screen made 9 network calls from the phone, to 9 different services, each with its own auth check. On a patchy 4G connection in a lift, the home screen took 11 seconds. Two of those services had forgotten to check auth at all.</p>

## 📘 The theory

> **An API gateway is a single entry point for all clients. It routes requests to the right backend service and handles cross-cutting concerns such as authentication, rate limiting, logging and response aggregation.**

**In plain words:** it's the reception desk of a big office. Visitors don't wander the corridors looking for the right team. They check in once, get verified, and reception sends them to the right place, or brings them what they need.

### Key ideas

- **Routing:** `/menu/*` goes to the Menu service and `/orders/*` to the Ordering service. Clients only know one address.
- **Cross-cutting concerns, done once:**
  - **Authentication:** verify the token at the edge and pass a trusted user id to the services.
  - **Rate limiting** (Day 44), **TLS termination**, **CORS**, **request logging and tracing**.
- **Aggregation / composition:** one client call fans out to several services, and the gateway combines the results. This saves round trips on slow mobile networks.
- **Backend for Frontend (BFF):** a separate gateway per client type (mobile app, web, restaurant tablet), each shaped to its client's needs.
- **Protocol translation:** for example, public REST/JSON outside, gRPC between internal services.
- **Gateway vs. load balancer:** a load balancer spreads traffic across *copies of one service*. A gateway routes across *different services* and adds API-level features. Most systems use both: gateway → load balancer → service instances.
- **Danger: the "smart gateway".** Business logic doesn't belong in the gateway. It should route and protect, not decide refund policies.

### Structure

```text
                         ┌──────────── API GATEWAY ────────────┐
   Mobile app ──────────►│ 1. TLS, logging, trace id           │──► Menu service
   Web app ─────────────►│ 2. authenticate (once!)             │──► Ordering service
   Restaurant tablet ───►│ 3. rate limit                       │──► Offers service
                         │ 4. route by path / aggregate        │──► Delivery service
                         └─────────────────────────────────────┘
```

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| One stable address and contract for clients | A critical component that must be highly available |
| Auth and rate limits enforced consistently | An extra network hop |
| Fewer round trips for mobile (aggregation) | Risk of becoming a bottleneck or a "God service" |
| Services can be split or moved without breaking clients | Gateway config needs ownership and review |

## 🍛 Real-time example: FoodDash

### The situation

Each backend service exposed itself to the internet and checked tokens in its own way, and the app made separate calls for the home screen: profile, nearby restaurants, offers, active order.

### Applying the theory

The backend services, which now trust the gateway and receive a verified `user_id`:

```python
def profile_service(path: str, user_id: str) -> dict:
    return {"name": "Asha", "gold": True}


def restaurants_service(path: str, user_id: str) -> dict:
    return {"nearby": ["Biryani Junction", "Udupi Grand", "Chai Point"]}


def offers_service(path: str, user_id: str) -> dict:
    return {"offers": ["FIRST50", "GOLD-FREE-DELIVERY"]}


def orders_service(path: str, user_id: str) -> dict:
    return {"active_order": {"id": 1001, "status": "OUT_FOR_DELIVERY", "eta_min": 7}}
```

The gateway: authentication once, routing by prefix, and a `/home` endpoint that aggregates four services into one response:

```python
class ApiGateway:
    def __init__(self, tokens: dict[str, str]):
        self.tokens = tokens                       # in production: verify a signed JWT
        self.routes: dict[str, callable] = {}
        self.log: list[str] = []

    def route(self, prefix: str, service) -> None:
        self.routes[prefix] = service

    def handle(self, path: str, headers: dict) -> tuple[int, dict]:
        token = headers.get("Authorization", "").removeprefix("Bearer ")
        user_id = self.tokens.get(token)
        if user_id is None:
            self.log.append(f"401 {path}")
            return 401, {"error": "invalid or missing token"}

        if path == "/home":                        # aggregation for the mobile home screen
            body = {}
            for prefix in ("/profile", "/restaurants", "/offers", "/orders"):
                body |= self.routes[prefix](path, user_id)
            self.log.append(f"200 {path} (4 services, 1 round trip)")
            return 200, body

        for prefix, service in self.routes.items():
            if path.startswith(prefix):
                self.log.append(f"200 {path} → {service.__name__}")
                return 200, service(path, user_id)
        self.log.append(f"404 {path}")
        return 404, {"error": "no such route"}


gateway = ApiGateway(tokens={"tok-asha": "C42"})
gateway.route("/profile", profile_service)
gateway.route("/restaurants", restaurants_service)
gateway.route("/offers", offers_service)
gateway.route("/orders", orders_service)

status, body = gateway.handle("/home", {"Authorization": "Bearer tok-asha"})
print(status, body)
print(gateway.handle("/offers", {"Authorization": "Bearer stolen-token"}))
print(gateway.handle("/payouts", {"Authorization": "Bearer tok-asha"}))
print("Access log:", *gateway.log, sep="\n  ")
```

```output
200 {'name': 'Asha', 'gold': True, 'nearby': ['Biryani Junction', 'Udupi Grand', 'Chai Point'], 'offers': ['FIRST50', 'GOLD-FREE-DELIVERY'], 'active_order': {'id': 1001, 'status': 'OUT_FOR_DELIVERY', 'eta_min': 7}}
(401, {'error': 'invalid or missing token'})
(404, {'error': 'no such route'})
Access log:
  200 /home (4 services, 1 round trip)
  401 /offers
  404 /payouts
```

The home screen is now **one** round trip instead of nine. The forgotten auth checks can't happen any more, because no service is reachable without passing the gateway. Every request lands in one access log.

## 🌍 Where you've seen it

- **Kong, Apigee, AWS API Gateway, Azure API Management, Traefik, Envoy-based gateways.**
- **Netflix's Zuul** popularised the API gateway for microservices, and **BFFs** for each device type.
- **Government API stacks** like India's Account Aggregator and UPI switches also use central gateways for routing, auth and limits.

## ⚠️ When NOT to use it

A single monolith with one client doesn't need a gateway: the app itself is the front door. And keep the gateway thin. If you find yourself writing `if order.total > 500` in gateway config, that logic belongs in a service.

## 🧠 Quick check

The gateway verifies the token. Should each backend service still check that `user_id` C42 owns order 1001 before returning it?

<details><summary>Show answer</summary>
Yes. The gateway handles <strong>authentication</strong> (who are you?). <strong>Authorisation</strong> for business data (may C42 see order 1001?) needs domain knowledge, so it belongs in the Ordering service. Without it, a logged-in user could read other people's orders just by changing the id in the URL.
</details>

## 🏋️ Try it yourself

Make `/home` **resilient**: if the Offers service raises an exception, the gateway should still return the other three sections, plus `"offers": []`. Which other sections could also be optional, and which must fail the whole request?

> **Today's takeaway:** Give clients one front door that authenticates, protects, routes and aggregates. Keep it thin, keep it highly available, and keep business rules in the services behind it.
