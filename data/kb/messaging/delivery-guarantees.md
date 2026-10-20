---
domain: messaging
topic: delivery-guarantees
title: "Delivery Guarantees and Exactly-Once Processing"
level: intermediate
tags: [idempotency, deduplication, outbox-pattern, exactly-once, transactional-messaging]
related: [messaging/message-queues-intro, messaging/kafka-fundamentals, messaging/dlq-and-retry]
references:
  - https://en.wikipedia.org/wiki/Exactly-once_delivery
reviewed: false
last_reviewed: null
---

# Delivery Guarantees and Exactly-Once Processing

The question "will this message be processed exactly once?" seems straightforward, but it sits at the intersection of distributed systems theory and practical engineering. True exactly-once delivery between independent systems is impossible in the general case due to fundamental limitations of distributed computing. Yet production systems routinely achieve effectively exactly-once processing through a combination of idempotency, deduplication, and transactional patterns. Understanding these techniques is essential for building reliable messaging systems.

## Why Exactly-Once Is Hard

Consider the simplest possible scenario: a producer sends a message to a broker, and a consumer processes it.

The producer sends the message. The broker receives it and writes it to disk. The broker sends an acknowledgment back to the producer. But the acknowledgment is lost due to a network partition. The producer, having received no acknowledgment, retries. The broker now has two copies of the message.

On the consumer side, the consumer reads the message, processes it (say, crediting a bank account), and sends an acknowledgment to the broker. The acknowledgment is lost. The broker redelivers the message. The consumer processes it again, crediting the account a second time.

These scenarios are not theoretical edge cases. They happen routinely in production systems, especially during network instability, broker failovers, and consumer restarts. The fundamental issue is that in a distributed system, you cannot atomically "send a message and know it was received" because the confirmation itself can be lost. This is a manifestation of the Two Generals' Problem.

## Idempotency: The Foundation

**Idempotency** means that performing an operation multiple times produces the same result as performing it once. If your consumers are idempotent, then at-least-once delivery effectively becomes exactly-once processing: duplicates are harmless.

Some operations are naturally idempotent:

- **Setting a value**: `user.email = "new@example.com"` produces the same result regardless of how many times it executes.
- **Upserting a record**: `INSERT ... ON CONFLICT DO UPDATE` is idempotent.
- **Deleting a record**: Deleting a record that is already deleted is a no-op.

Other operations are not naturally idempotent:

- **Incrementing a counter**: Each execution increases the counter.
- **Sending an email**: Each execution sends another email.
- **Charging a credit card**: Each execution creates another charge.
- **Appending to a list**: Each execution adds another entry.

For non-idempotent operations, you must add idempotency mechanisms.

## Deduplication Strategies

The most direct approach to achieving idempotency is deduplication: detecting and discarding duplicate messages before processing them.

### Message ID-Based Deduplication

Assign each message a unique ID at the producer. The consumer maintains a set of processed message IDs. Before processing a message, the consumer checks whether its ID has already been seen.

```python
def process_message(message):
    message_id = message['id']

    # Check if already processed (using database, Redis, etc.)
    if is_already_processed(message_id):
        return  # Skip duplicate

    # Process the message
    execute_business_logic(message)

    # Record that this message was processed
    mark_as_processed(message_id)
```

The challenge is making the check-and-process-and-record sequence atomic. If the consumer crashes after processing but before recording the message ID, the message will be reprocessed on redelivery. The solution is to make the deduplication record and the business logic effect part of the same transaction.

```python
def process_message(message):
    message_id = message['id']

    with database.transaction():
        # Check and record atomically
        if not database.execute(
            "INSERT INTO processed_messages (id) VALUES (%s) ON CONFLICT DO NOTHING",
            [message_id]
        ).rowcount:
            return  # Already processed

        # Business logic within the same transaction
        database.execute(
            "UPDATE accounts SET balance = balance + %s WHERE id = %s",
            [message['amount'], message['account_id']]
        )
```

### Idempotency Keys

For external API operations (like charging a credit card), many services support **idempotency keys**. The client sends a unique key with each request, and the service returns the same response for repeated requests with the same key.

```python
import stripe

charge = stripe.Charge.create(
    amount=2000,
    currency="usd",
    source="tok_visa",
    idempotency_key="order-12345-payment"  # Same key = same result
)
```

The idempotency key is typically derived from business identifiers (order ID, transaction ID) rather than random UUIDs, ensuring that retries of the same business operation use the same key.

### Deduplication Window

Maintaining a deduplication set forever is impractical. In most systems, duplicates arrive within a bounded time window (seconds to minutes after the original). A **deduplication window** limits how long message IDs are retained, using TTL-based expiration in Redis, time-partitioned database tables, or Kafka's built-in producer deduplication (which uses a configurable number of recent producer requests).

The risk is that a duplicate arriving after the window has expired will be processed again. For critical operations, the window should be generously sized, and additional business-level idempotency (like checking the order status before charging) provides defense in depth.

## The Outbox Pattern

One of the most treacherous patterns in messaging is the dual write: updating a database and sending a message as two separate operations. If the database write succeeds but the message send fails, the system state and the message stream diverge. If the message send succeeds but the database write fails (or is rolled back), a message about something that did not happen is in the wild.

The **outbox pattern** solves this by writing the message to an "outbox" table in the same database transaction as the business data change. A separate process reads the outbox table and publishes the messages to the message broker.

```sql
-- Within a single database transaction:
BEGIN;

-- Business logic
INSERT INTO orders (id, customer_id, total, status)
VALUES ('order-123', 42, 99.95, 'created');

-- Write the event to the outbox
INSERT INTO outbox (id, aggregate_type, aggregate_id, event_type, payload)
VALUES (
    gen_random_uuid(),
    'Order',
    'order-123',
    'OrderCreated',
    '{"order_id": "order-123", "customer_id": 42, "total": 99.95}'
);

COMMIT;
```

A separate **relay process** (or a CDC connector like Debezium) reads new outbox entries and publishes them to Kafka or RabbitMQ. The relay can use polling, database triggers, or change data capture (CDC) on the outbox table.

```python
# Outbox relay: poll and publish
while True:
    with database.transaction():
        entries = database.execute(
            "SELECT * FROM outbox WHERE published = FALSE ORDER BY id LIMIT 100"
        )
        for entry in entries:
            broker.publish(topic=entry.event_type, message=entry.payload)
            database.execute(
                "UPDATE outbox SET published = TRUE WHERE id = %s", [entry.id]
            )
    time.sleep(1)
```

The outbox pattern guarantees that the database state and the published messages are consistent: every committed business change produces exactly one outbox entry, and the relay ensures every outbox entry is eventually published. If the relay crashes mid-batch, it simply retries on restart (the outbox entries are still in the database). The relay itself should be idempotent (publishing the same message twice is safe if consumers are idempotent).

## Transactional Messaging in Kafka

Kafka provides built-in support for exactly-once semantics (EOS) through **idempotent producers** and **transactions**.

**Idempotent producers** eliminate duplicates caused by producer retries. Each producer instance is assigned a unique Producer ID, and each message is assigned a sequence number. If the broker receives a message with a sequence number it has already seen from that producer, it discards the duplicate. This is enabled with `enable.idempotence=true` and is automatic and transparent.

**Kafka transactions** allow a producer to atomically write to multiple partitions and commit consumer offsets together. This is the mechanism for exactly-once stream processing: read from input topic, process, write to output topic, and commit the input offset, all atomically.

```python
producer = KafkaProducer(
    transactional_id='order-processor-1',
    enable_idempotence=True
)
producer.init_transactions()

try:
    producer.begin_transaction()

    # Consume from input topic
    records = consumer.poll()
    for record in records:
        result = process(record)
        # Produce to output topic
        producer.send('output-topic', value=result)

    # Commit consumer offsets and produced messages atomically
    producer.send_offsets_to_transaction(
        consumer.position(), consumer.group_metadata()
    )
    producer.commit_transaction()
except Exception:
    producer.abort_transaction()
```

Kafka's EOS works within the Kafka ecosystem: it guarantees that consuming from Kafka, processing, and producing back to Kafka happens exactly once. It does not extend to external systems. If your processing involves calling an external API or writing to a non-Kafka database, you are back to needing application-level idempotency.

## The Exactly-Once Spectrum

In practice, "exactly-once" exists on a spectrum:

**Broker-level deduplication**: Kafka's idempotent producer prevents duplicates at the broker. This is "exactly-once produce" but says nothing about consumption.

**Stream processing EOS**: Kafka transactions provide exactly-once consume-process-produce within Kafka. Flink provides similar guarantees with its checkpointing mechanism.

**End-to-end exactly-once**: From the original source (e.g., user action) through all processing stages to the final sink (e.g., database). This requires idempotency at every stage and is the hardest to achieve.

The pragmatic approach is to combine broker-level guarantees where available with application-level idempotency everywhere. Design every consumer to be idempotent, use the outbox pattern for dual writes, leverage Kafka transactions for stream processing, and add deduplication at critical business boundaries.

## Testing Delivery Guarantees

Delivery guarantees should be tested explicitly. Chaos engineering techniques like killing broker nodes, introducing network partitions, and crashing consumers mid-processing reveal whether your system actually achieves the guarantees you expect. Tools like Toxiproxy can simulate network failures in test environments.

A simple but effective test: send 10,000 messages with known content, kill and restart consumers at random intervals during processing, and verify that the final result matches what it would be if every message were processed exactly once. If you find duplicates or missing messages, your idempotency or retry mechanisms need strengthening.
