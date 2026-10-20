---
domain: messaging
topic: event-driven-architecture
title: "Event-Driven Architecture"
level: intermediate
tags: [event-sourcing, cqrs, saga, eventual-consistency, architecture]
related: [messaging/kafka-fundamentals, messaging/async-communication, messaging/delivery-guarantees]
references:
  - https://en.wikipedia.org/wiki/Event-driven_architecture
reviewed: false
last_reviewed: null
---

# Event-Driven Architecture

Event-driven architecture (EDA) is a design paradigm where system components communicate by producing and consuming events rather than making direct synchronous calls to each other. An event represents something that happened: a user registered, an order was placed, a payment was processed. This shift from "tell someone to do something" to "announce that something happened" fundamentally changes how systems are designed, scaled, and evolved.

## Events vs Commands vs Queries

Understanding the distinction between events, commands, and queries is foundational.

A **command** is an instruction to do something: "Place this order." It is directed at a specific handler and expects that handler to carry out the requested action. Commands can be rejected.

A **query** is a request for information: "What are this user's recent orders?" It expects a response and should have no side effects.

An **event** is a notification that something has already happened: "Order #1234 was placed." It is broadcast to whoever is interested and cannot be rejected because it describes a fact. Events are named in the past tense: `OrderPlaced`, `PaymentProcessed`, `UserRegistered`.

In a traditional synchronous architecture, the order service calls the inventory service, then calls the payment service, then calls the notification service. Each call is a command with tight coupling. In an event-driven architecture, the order service publishes an `OrderPlaced` event. The inventory, payment, and notification services each subscribe to this event and react independently. The order service does not know (or care) who reacts to its events.

## Event Sourcing

**Event sourcing** is a pattern where state changes are stored as a sequence of events rather than as the current state. Instead of updating a row in a database to reflect that an order's status is "shipped," you append a `OrderShipped` event to the order's event stream.

The current state is derived by replaying all events for an entity from the beginning. An order with events `[OrderCreated, ItemAdded, ItemAdded, PaymentProcessed, OrderShipped]` reconstructs to a shipped order with two items.

```python
class Order:
    def __init__(self):
        self.items = []
        self.status = "draft"
        self.total = 0

    def apply(self, event):
        if event["type"] == "OrderCreated":
            self.status = "created"
        elif event["type"] == "ItemAdded":
            self.items.append(event["item"])
            self.total += event["item"]["price"]
        elif event["type"] == "PaymentProcessed":
            self.status = "paid"
        elif event["type"] == "OrderShipped":
            self.status = "shipped"

    @classmethod
    def from_events(cls, events):
        order = cls()
        for event in events:
            order.apply(event)
        return order
```

Event sourcing provides several powerful benefits. You have a complete audit trail of every state change. You can reconstruct the state at any point in time by replaying events up to that moment. You can create new projections (read models) from historical events without modifying the original data. And you can debug issues by replaying the exact sequence of events that led to a problem.

The trade-offs are real, though. Querying current state requires either replaying events (slow for long histories) or maintaining precomputed projections. Schema evolution of events is tricky since old events must remain readable. And the programming model is less intuitive than CRUD for developers accustomed to traditional databases.

**Snapshots** mitigate the replay performance problem. Periodically, you store the current state as a snapshot. To reconstruct state, load the most recent snapshot and replay only the events after it.

## Event Stores

An **event store** is the database that holds events in an event-sourced system. It must support appending events to a stream (identified by an entity ID), reading all events for a stream in order, and optimistic concurrency control to prevent conflicting writes.

Purpose-built event stores like EventStoreDB are designed for this use case. However, you can implement an event store on top of a relational database or even Kafka. A PostgreSQL-based event store might look like:

```sql
CREATE TABLE events (
    id BIGSERIAL PRIMARY KEY,
    stream_id VARCHAR(255) NOT NULL,
    version INT NOT NULL,
    event_type VARCHAR(255) NOT NULL,
    data JSONB NOT NULL,
    metadata JSONB,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE (stream_id, version)
);
```

The `UNIQUE (stream_id, version)` constraint provides optimistic concurrency: if two processes try to append an event with the same version to the same stream, one will fail with a constraint violation.

## CQRS: Command Query Responsibility Segregation

**CQRS** separates the write model (handling commands) from the read model (handling queries). Instead of a single data model serving both writes and reads, you maintain separate models optimized for each purpose.

The write side processes commands, validates business rules, and either persists state changes or emits events. The read side maintains one or more **projections** optimized for specific query patterns. These projections are updated asynchronously by consuming events from the write side.

```
Command --> Write Model --> Events --> Read Model Updater --> Read Model
                                                                |
Query <---------------------------------------------------------+
```

CQRS shines when read and write patterns are dramatically different. An e-commerce system might accept orders through a carefully validated command model but serve product listings through a denormalized read model backed by Elasticsearch. The write database might be a normalized relational store optimized for consistency, while the read databases are denormalized stores optimized for specific query patterns.

CQRS is often paired with event sourcing but does not require it. You can use CQRS with a traditional CRUD write model that emits events after persisting state changes. And you can use event sourcing without CQRS, though the combination is natural because event sourcing already separates the way data is written (as events) from how it is read (through projections).

The primary trade-off of CQRS is complexity. You maintain multiple data models that must stay synchronized. The read model is **eventually consistent** with the write model because the projection update is asynchronous. For many applications, a single data model is simpler and sufficient.

## Eventual Consistency

In event-driven systems, different components update at different times. After the write model processes a command and emits an event, the read models are briefly stale until they consume and process that event. This is **eventual consistency**: all models will converge to the same state, but not instantaneously.

Eventual consistency requires careful UX design. If a user creates an order and immediately views their order list, the new order might not appear yet. Common strategies include:

- **Read-your-writes consistency**: After a write, route that user's reads to the write model or wait for the projection to catch up.
- **Optimistic UI**: The client locally adds the new order to the displayed list before the server confirms it.
- **Polling with timeout**: The client polls until the read model reflects the change or a timeout expires.

Eventual consistency is not a bug; it is a deliberate trade-off for scalability and decoupling. Many real-world processes are naturally eventually consistent (a bank transfer takes time to settle), and users often tolerate brief delays when the UX handles them gracefully.

## The Saga Pattern

A **saga** is a pattern for managing distributed transactions across multiple services without using a traditional two-phase commit. It coordinates a sequence of local transactions, where each step either succeeds and triggers the next step, or fails and triggers **compensating transactions** to undo the effects of previous steps.

Consider an order process spanning three services: Order, Payment, and Inventory.

```
Happy path:
  Order Service: Create order (pending)
  Payment Service: Charge customer
  Inventory Service: Reserve items
  Order Service: Confirm order

Failure at step 3:
  Inventory Service: Reserve items --> FAILS (out of stock)
  Payment Service: Refund customer  (compensating transaction)
  Order Service: Cancel order       (compensating transaction)
```

There are two saga coordination approaches:

### Choreography

Each service listens for events and decides independently what to do. The Order Service publishes `OrderCreated`. The Payment Service hears it and charges the customer, then publishes `PaymentProcessed`. The Inventory Service hears that and reserves items, publishing `ItemsReserved`. If any service fails, it publishes a failure event, and the preceding services hear it and compensate.

Choreography is decentralized and avoids a single point of control, but as the number of steps grows, the flow becomes difficult to understand and debug because no single place defines the complete business process.

### Orchestration

A central **saga orchestrator** defines the sequence of steps and tells each service what to do. The orchestrator sends commands ("charge this customer," "reserve these items") and handles responses. On failure, it explicitly triggers compensating transactions.

Orchestration is easier to understand and debug because the flow is defined in one place, but the orchestrator becomes a potential single point of failure and can become a bottleneck.

## Compensating Transactions

A **compensating transaction** undoes the effect of a previously committed transaction. Unlike a database rollback, which prevents a transaction from ever taking effect, a compensating transaction is itself a new transaction that semantically reverses the original.

Designing compensating transactions requires careful thought. Not every operation is easily reversible. Sending an email cannot be unsent (but you could send a correction email). Charging a credit card can be refunded, but the refund is a separate transaction with its own failure modes. Some operations might partially complete, requiring partial compensation.

Compensating transactions should be **idempotent** because they may be retried if the compensation itself fails. They should also be carefully tested because they execute in failure scenarios, which are inherently harder to reason about and less frequently exercised than the happy path.

## Practical Guidance

Event-driven architecture is not all-or-nothing. Many successful systems use EDA selectively. Start with a specific bounded context where the benefits are clear: a domain with multiple independent consumers of the same events, a need for audit trails, or a significant mismatch between read and write patterns.

Avoid event-driven architecture when synchronous request-response is simpler and sufficient. Not every service interaction benefits from being asynchronous. Direct API calls between services are perfectly appropriate for simple, low-latency operations within a single bounded context.

When adopting EDA, invest heavily in observability. Distributed event flows are harder to trace than synchronous call chains. Correlation IDs, distributed tracing, and event flow visualization tools are essential for debugging production issues in event-driven systems.

Schema management for events deserves early attention. Events are a contract between producers and consumers. Breaking changes to event schemas disrupt all consumers. Use a schema registry, version your events, and follow backward-compatible evolution strategies from the start.
