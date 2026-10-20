---
domain: messaging
topic: kafka-fundamentals
title: "Apache Kafka Fundamentals"
level: intermediate
tags: [kafka, distributed-log, partitions, consumer-groups, streaming]
related: [messaging/message-queues-intro, messaging/stream-processing, messaging/delivery-guarantees]
references:
  - https://en.wikipedia.org/wiki/Apache_Kafka
reviewed: false
last_reviewed: null
---

# Apache Kafka Fundamentals

Apache Kafka is a distributed event streaming platform designed for high-throughput, fault-tolerant, and durable message handling. Unlike traditional message brokers that delete messages after delivery, Kafka stores messages in an append-only log that consumers read at their own pace. This design decision has profound consequences for how systems are built around it.

## The Distributed Log

At its core, Kafka is a distributed commit log. Every message (called a **record**) written to Kafka is appended to the end of a log and assigned a sequential number called an **offset**. Records are immutable once written. This append-only structure is what gives Kafka its performance characteristics: sequential disk writes are fast (often faster than random reads), and consumers can replay data from any offset.

This log-centric design distinguishes Kafka from traditional message brokers. In RabbitMQ, once a consumer acknowledges a message, the broker deletes it. In Kafka, messages persist according to a retention policy regardless of whether any consumer has read them. Multiple consumer groups can each independently read the entire log at different speeds without interfering with each other.

## Topics and Partitions

A **topic** is a named feed of records, analogous to a table in a database or a channel in a messaging system. You might have topics like `user-signups`, `order-events`, or `page-views`.

Each topic is divided into one or more **partitions**. A partition is an ordered, immutable sequence of records. Partitions are the unit of parallelism in Kafka: records within a single partition are strictly ordered, but there is no ordering guarantee across partitions.

```
Topic: order-events
  Partition 0: [offset 0] [offset 1] [offset 2] [offset 3] ...
  Partition 1: [offset 0] [offset 1] [offset 2] ...
  Partition 2: [offset 0] [offset 1] [offset 2] [offset 3] [offset 4] ...
```

When a producer writes a record, it chooses which partition receives it. If the record has a **key**, Kafka hashes the key and maps it to a partition (by default, `hash(key) % num_partitions`). This guarantees that all records with the same key land in the same partition and are therefore ordered relative to each other. If no key is provided, records are distributed across partitions in a round-robin or sticky fashion for load balancing.

Choosing the right partition key is critical. For an order processing system, using the order ID as the key ensures all events for a given order are processed in sequence. Using the customer ID ensures all of a customer's orders are ordered, but this risks hot partitions if one customer generates disproportionate traffic.

The number of partitions determines the maximum parallelism of consumers. If a topic has 12 partitions, at most 12 consumers in a single consumer group can read from it concurrently. Increasing partitions later is possible but changes key-to-partition mapping, which can break ordering assumptions. Plan partition counts carefully at topic creation time.

## Producers and Acknowledgments

A Kafka producer sends records to a topic. When sending, the producer can control the durability guarantee through the **acks** configuration:

- **acks=0**: The producer does not wait for any acknowledgment. Maximum throughput, but records can be lost if the broker fails before writing to disk. Suitable for metrics or logs where occasional loss is tolerable.

- **acks=1**: The producer waits for the partition leader to write the record. If the leader fails before followers replicate, the record is lost. This is a good balance of throughput and durability for many use cases.

- **acks=all** (or **acks=-1**): The producer waits for all in-sync replicas (ISR) to acknowledge. Combined with `min.insync.replicas=2`, this ensures the record survives the failure of any single broker. This is the recommended setting for data you cannot afford to lose.

```python
from kafka import KafkaProducer
import json

producer = KafkaProducer(
    bootstrap_servers=['broker1:9092', 'broker2:9092'],
    acks='all',
    retries=3,
    value_serializer=lambda v: json.dumps(v).encode('utf-8'),
    key_serializer=lambda k: k.encode('utf-8') if k else None
)

# Key ensures all events for this order go to the same partition
producer.send(
    'order-events',
    key='order-12345',
    value={'event': 'created', 'total': 99.95}
)
producer.flush()
```

Kafka also supports **idempotent producers** (enabled with `enable.idempotence=true`), which assign each producer a unique ID and sequence number. If a network glitch causes a retry, the broker detects the duplicate and silently discards it. This eliminates duplicate records from producer retries at zero cost to throughput.

## Consumer Groups and Offsets

A **consumer group** is a set of consumers that cooperate to read from a topic. Kafka assigns each partition to exactly one consumer within a group, so each record is processed by one consumer per group.

```
Topic: order-events (3 partitions)
Consumer Group: order-processors

  Consumer A  <--  Partition 0
  Consumer B  <--  Partition 1
  Consumer C  <--  Partition 2
```

If Consumer B crashes, Kafka triggers a **rebalance**: it reassigns Partition 1 to one of the remaining consumers (say, Consumer A). Consumer A then handles both Partition 0 and Partition 1. When a new consumer joins, another rebalance redistributes partitions.

Each consumer tracks its position in each assigned partition using **offsets**. After processing a batch of records, the consumer commits its offset, telling Kafka "I have successfully processed up to offset N." If the consumer crashes and restarts, it resumes from the last committed offset.

Offset management has major implications for delivery semantics. If you commit offsets before processing (auto-commit), you get at-most-once semantics: a crash after commit but before processing means lost records. If you commit offsets after processing (manual commit), you get at-least-once semantics: a crash after processing but before commit means re-processing. Exactly-once requires transactional consumers that atomically commit offsets and output together.

```python
from kafka import KafkaConsumer

consumer = KafkaConsumer(
    'order-events',
    group_id='order-processors',
    bootstrap_servers=['broker1:9092'],
    enable_auto_commit=False,  # Manual offset control
    auto_offset_reset='earliest',
    value_deserializer=lambda m: json.loads(m.decode('utf-8'))
)

for message in consumer:
    process_order(message.value)
    # Commit only after successful processing
    consumer.commit()
```

Multiple consumer groups reading from the same topic each get every record independently. This is how Kafka supports the pub/sub pattern: the `order-processors` group and the `analytics-pipeline` group both consume from `order-events`, each maintaining independent offsets.

## Replication and Fault Tolerance

Each partition is replicated across multiple brokers. One replica is the **leader** and handles all reads and writes. The other replicas are **followers** that passively replicate from the leader. The set of replicas that are fully caught up with the leader is called the **in-sync replica set (ISR)**.

If the leader broker fails, Kafka elects a new leader from the ISR. With `acks=all` and `min.insync.replicas=2` on a topic with replication factor 3, the system tolerates the failure of any single broker without data loss or downtime beyond the brief leader election window.

The replication factor should be at least 3 for production topics, and `min.insync.replicas` should be set to `replication_factor - 1` (typically 2). This ensures you can lose one broker and still accept writes.

## Log Compaction

Kafka supports two retention modes for topics: **time/size-based deletion** and **log compaction**.

With time-based retention (the default), records older than the configured retention period are deleted. A seven-day retention means you can replay the last week of data. With size-based retention, records are deleted when the log exceeds a configured size.

**Log compaction** is fundamentally different. Instead of deleting old records, Kafka periodically scans the log and removes older records that have the same key as a newer record. The result is that the log contains at least the most recent value for every key that has ever been written.

This is powerful for modeling state. Consider a topic `user-profiles` where each record's key is a user ID and its value is the user's current profile. With log compaction, the topic always contains the latest profile for every user, even if the user signed up years ago. New consumers can read the compacted topic from the beginning to reconstruct the full current state.

Setting a record's value to `null` (a **tombstone**) signals that the key should be deleted after a configurable delay. This is how you delete entries from a compacted topic.

## Kafka's Role in Modern Architecture

Kafka occupies a unique position in system architecture. It is not just a message queue; it is a durable, replayable event log that serves as the system of record for events. This enables patterns like:

- **Event sourcing**: Store every state change as an event in Kafka. Reconstruct current state by replaying the log.
- **Stream processing**: Use Kafka Streams or Apache Flink to transform, aggregate, and join streams in real time.
- **Change data capture (CDC)**: Tools like Debezium capture database changes and publish them to Kafka, enabling real-time data pipelines without polling.
- **Microservice integration**: Kafka serves as the central nervous system, decoupling services through asynchronous event-driven communication.

## Operational Considerations

Running Kafka well requires attention to several operational aspects. **Partition reassignment** is needed when adding brokers; Kafka does not automatically rebalance data. **Consumer lag monitoring** (the gap between the latest offset and a consumer group's committed offset) is the primary health indicator for consumers. Tools like Burrow, Kafka Lag Exporter, or built-in JMX metrics track this.

Kafka historically depended on **ZooKeeper** for metadata management and leader election, but the newer **KRaft** (Kafka Raft) mode eliminates this dependency, simplifying deployment and reducing operational complexity. New clusters should use KRaft; existing clusters can migrate.

Memory tuning centers on the OS page cache rather than JVM heap. Kafka relies heavily on the operating system's page cache for read performance, so brokers benefit from having substantial free memory beyond the JVM heap.

## Summary

Kafka's append-only distributed log, partitioned topics, consumer group coordination, and configurable durability make it a versatile platform for event streaming, data integration, and real-time processing. Its combination of high throughput, strong durability guarantees, and message replayability distinguishes it from traditional message brokers and makes it a natural backbone for event-driven architectures at scale.
