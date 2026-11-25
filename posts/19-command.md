---
title: "Command: Undo, Audit and Approval for Support Agents"
summary: A support agent credited ₹5,000 instead of ₹50 and nobody could undo it. Turning each agent action into a Command object made it undoable, logged, and subject to approval.
topic: Design Patterns
---

<p class="hook">A support agent typed ₹5000 instead of ₹50. There was no undo button, no record of who did it, and no approval step. Then the auditors arrived.</p>

## 📘 The theory

> **"Encapsulate a request as an object, thereby letting you parameterize clients with different requests, queue or log requests, and support undoable operations."** — GoF

**In plain words:** instead of *doing* an action straight away, create an **object that describes the action**. Since it's an object, you can store it, queue it, log it, send it elsewhere, or undo it.

### Key ideas

- **Command:** an object with `execute()` and, often, `undo()`, holding everything needed to perform the action (`AddWalletCredit(customer, amount)`).
- **Receiver:** the object that actually changes (the wallet balances, the rider assignments).
- **Invoker:** runs commands without knowing what they do (`SupportConsole`). It's where history, queues and approvals live.
- **Client:** creates the command and hands it to the invoker (the button click handler).
- **What becomes possible** once an action is data: **undo/redo**, **audit logs**, **approval workflows**, **retries**, **scheduling**, **macros**, and **sending work to another machine**.
- **Undo needs memory:** commands must store what they need to reverse themselves (`ReassignRider` remembers the old rider).

### Structure

```text
   button ──creates──► AddWalletCredit(C42, ₹50)
                              │
   SupportConsole (invoker) ◄─┘  run() ─► needs approval? ─► pending queue
          │                              └─► execute() ─► Wallet (receiver)
          └─ history: [cmd, cmd, cmd]  ◄── undo_last() pops and reverses
```

### Benefits and costs

| ✅ You gain | ⚠️ You pay |
|---|---|
| Undo, audit, approval and queueing almost for free | A class per action |
| The invoker is decoupled from the business logic | Undo is hard for actions with outside effects (you can't un-send an SMS) |
| Foundation for CQRS and job queues | Overkill for fire-and-forget actions |

Let's replay the support team's bad week.

## 🍛 Real-time example: FoodDash

### The situation

FoodDash's support team handles 3,000 tickets a day. Agents can add wallet credit, refund orders and reassign riders. Then one week:

- An agent typed **₹5000** instead of **₹50** as wallet credit. There was no undo, so an engineer had to fix the database by hand.
- The auditors asked, *"Who gave which customer credit, and when?"* Nobody could answer.
- Finance asked that **credits over ₹1,000 need a manager's approval** before they're applied.

The console's code just did each action immediately:

```python
balances = {"C42": 0}


def on_add_credit_clicked(customer_id, amount):
    balances[customer_id] += amount           # done. no record, no undo, no approval
```

### Applying the theory

```python
from abc import ABC, abstractmethod


class Command(ABC):
    amount: int = 0

    @abstractmethod
    def execute(self) -> None: ...

    @abstractmethod
    def undo(self) -> None: ...

    @abstractmethod
    def describe(self) -> str: ...


class AddWalletCredit(Command):
    def __init__(self, balances: dict, customer_id: str, amount: int):
        self.balances, self.customer_id, self.amount = balances, customer_id, amount

    def execute(self):
        self.balances[self.customer_id] += self.amount

    def undo(self):
        self.balances[self.customer_id] -= self.amount

    def describe(self):
        return f"credit ₹{self.amount} to {self.customer_id}"


class ReassignRider(Command):
    def __init__(self, assignments: dict, order_id: int, new_rider: str):
        self.assignments, self.order_id, self.new_rider = assignments, order_id, new_rider
        self.old_rider = None

    def execute(self):
        self.old_rider = self.assignments[self.order_id]      # remember, so we can undo
        self.assignments[self.order_id] = self.new_rider

    def undo(self):
        self.assignments[self.order_id] = self.old_rider

    def describe(self):
        return f"reassign order {self.order_id} to {self.new_rider}"
```

The console (the *invoker*) doesn't know what any command does. It only knows how to run, record, queue and undo them:

```python
class SupportConsole:
    def __init__(self, approval_limit: int):
        self.approval_limit = approval_limit
        self.history: list[tuple[Command, str]] = []      # doubles as the audit log
        self.pending: list[tuple[Command, str]] = []

    def run(self, cmd: Command, agent: str) -> None:
        if cmd.amount > self.approval_limit:
            self.pending.append((cmd, agent))
            print(f"QUEUED for approval: {agent} wants to {cmd.describe()}")
            return
        cmd.execute()
        self.history.append((cmd, agent))
        print(f"{agent}: {cmd.describe()}")

    def undo_last(self, agent: str) -> None:
        cmd, original_agent = self.history.pop()
        cmd.undo()
        print(f"{agent} UNDID: {cmd.describe()} (originally by {original_agent})")

    def approve_all(self, manager: str) -> None:
        while self.pending:
            cmd, agent = self.pending.pop(0)
            cmd.execute()
            self.history.append((cmd, f"{agent}, approved by {manager}"))
            print(f"{manager} approved: {cmd.describe()}")
```

Replaying last week's bad day:

```python
balances = {"C42": 0, "C77": 0}
riders = {1001: "Ravi"}
console = SupportConsole(approval_limit=1000)

console.run(AddWalletCredit(balances, "C42", 50), "agent.priya")
console.run(AddWalletCredit(balances, "C77", 500), "agent.priya")   # meant ₹50: typo
console.undo_last("agent.priya")
console.run(ReassignRider(riders, 1001, "Imran"), "agent.sam")
console.run(AddWalletCredit(balances, "C77", 5000), "agent.sam")    # big: needs approval
console.approve_all("manager.anita")

print(balances, riders)
print("Audit log:")
for cmd, who in console.history:
    print(f"  {cmd.describe()} by {who}")
```

```output
agent.priya: credit ₹50 to C42
agent.priya: credit ₹500 to C77
agent.priya UNDID: credit ₹500 to C77 (originally by agent.priya)
agent.sam: reassign order 1001 to Imran
QUEUED for approval: agent.sam wants to credit ₹5000 to C77
manager.anita approved: credit ₹5000 to C77
{'C42': 50, 'C77': 5000} {1001: 'Imran'}
Audit log:
  credit ₹50 to C42 by agent.priya
  reassign order 1001 to Imran by agent.sam
  credit ₹5000 to C77 by agent.sam, approved by manager.anita
```

Undo, approval queues and an audit trail all came from one idea: **the action is data**.

### Where this leads

Commands are a stepping stone to two big ideas later in the series:

- **CQRS** (Day 33) is built on commands: `PlaceOrder`, `CancelOrder`, each handled by one handler.
- **Job queues** (Celery, RQ, SQS) are commands serialised and executed later on another machine.

## 🌍 Where you've seen it

- **Ctrl+Z** in every editor: each edit is a command on an undo stack.
- **Database migrations:** each migration has `upgrade()` and `downgrade()`.
- **Celery tasks:** `send_receipt.delay(order_id)` puts a command on a queue.

## ⚠️ When NOT to use it

If an action is never undone, queued, logged or retried, a plain function call is fine. Add Command when you need to **do something with the action itself** beyond running it.

## 🧠 Quick check

How would you undo a `RefundToUpi` command, now that the money has already left FoodDash's bank?

<details><summary>Show answer</summary>
You can't truly undo it. Instead you run a <strong>compensating action</strong>: a new command such as <code>ChargeBackRefund</code>, with its own audit entry. That's the general rule for actions with outside effects. The same idea comes back as "compensations" in event-driven sagas on Day 32.
</details>

## 🏋️ Try it yourself

Add a `MacroCommand` that bundles several commands ("compensate for late order" = ₹50 credit + priority flag on the customer's next order) and undoes all of them in reverse order.

> **Today's takeaway:** When you need undo, audit logs, approval queues or deferred execution, turn each action into an object. Once an action is data, you can store it, queue it, inspect it and reverse it.
