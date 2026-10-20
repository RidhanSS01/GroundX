---
domain: messaging
topic: message-serialization
title: "Message Serialization Formats"
level: intermediate
tags: [serialization, protobuf, avro, json, schema-evolution, schema-registry]
related: [messaging/kafka-fundamentals, messaging/delivery-guarantees, messaging/message-queues-intro]
references:
  - https://en.wikipedia.org/wiki/Serialization
reviewed: false
last_reviewed: null
---

# Message Serialization Formats

Every message passing through a queue or event stream must be converted from in-memory data structures to bytes for transmission and storage, then converted back by the consumer. This process, serialization and deserialization, seems mundane but has deep implications for system performance, interoperability, and long-term maintainability. Choosing the right serialization format and managing schema changes over time are critical decisions in any messaging architecture.

## Why Serialization Matters

In a monolithic application, data structures are shared at compile time. When Service A calls a function in Service B, they agree on types at build time. In a distributed system communicating through messages, the producer and consumer are separate processes (often written by separate teams, deployed on separate schedules). The serialization format is the contract between them.

A poor choice of serialization format leads to bloated messages that waste bandwidth and storage, brittle systems that break when fields are added or removed, slow encoding and decoding that limits throughput, and interoperability problems between services written in different languages.

## JSON

JSON is the most ubiquitous serialization format on the web. It is human-readable, self-describing (field names are included in every message), and supported natively by virtually every programming language.

```json
{
    "order_id": "abc-123",
    "customer_id": 42,
    "items": [
        {"sku": "WIDGET-01", "quantity": 3, "price": 9.99}
    ],
    "created_at": "2024-01-15T10:30:00Z"
}
```

**Advantages**: Human-readable and debuggable. Universally supported. No schema needed to read or write. Flexible and forgiving (new fields can be added without breaking readers that ignore unknown fields).

**Disadvantages**: Verbose. Field names are repeated in every message, typically accounting for 30-50% of message size. No native binary data support (must base64-encode). No standard schema enforcement (JSON Schema exists but is not universally adopted). Parsing is slower than binary formats, especially for large messages.

JSON is a sensible default for systems with moderate throughput where debuggability and simplicity outweigh raw performance. For high-throughput systems (millions of messages per second), the overhead becomes significant.

## Protocol Buffers (Protobuf)

Protocol Buffers, developed by Google, is a binary serialization format with a strong schema definition language. You define message schemas in `.proto` files, and a code generator produces serialization/deserialization code for your programming language.

```protobuf
syntax = "proto3";

message Order {
    string order_id = 1;
    int64 customer_id = 2;
    repeated OrderItem items = 3;
    google.protobuf.Timestamp created_at = 4;
}

message OrderItem {
    string sku = 1;
    int32 quantity = 2;
    double price = 3;
}
```

Fields are identified by numeric tags (1, 2, 3) rather than names. This means the serialized bytes contain only tag numbers and values, not field names, making messages compact. A typical Protobuf message is 3-10x smaller than its JSON equivalent.

**Advantages**: Compact binary representation. Fast serialization and deserialization. Strong schema with code generation in many languages. Good backward and forward compatibility when following the rules (described below).

**Disadvantages**: Not human-readable (requires the schema to interpret). Requires a build step for code generation. Proto3 does not distinguish between "field is absent" and "field has the default value" for scalar types (this is a deliberate simplification that occasionally frustrates developers).

Protobuf is widely used in gRPC, Kafka ecosystems, and internal microservice communication at companies like Google, Uber, and Lyft.

## Apache Avro

Avro is a binary serialization format developed within the Apache Hadoop ecosystem. Its distinctive feature is that the writer's schema is stored alongside the data (or in a schema registry), enabling the reader to decode the data even with a different version of the schema.

```json
{
    "type": "record",
    "name": "Order",
    "namespace": "com.example.orders",
    "fields": [
        {"name": "order_id", "type": "string"},
        {"name": "customer_id", "type": "long"},
        {"name": "items", "type": {"type": "array", "items": {
            "type": "record",
            "name": "OrderItem",
            "fields": [
                {"name": "sku", "type": "string"},
                {"name": "quantity", "type": "int"},
                {"name": "price", "type": "double"}
            ]
        }}},
        {"name": "created_at", "type": {"type": "long", "logicalType": "timestamp-millis"}}
    ]
}
```

Avro schemas are defined in JSON. The serialized data does not include field names or tags; instead, fields are encoded in the order they appear in the schema, and the reader uses the schema to interpret the bytes. This makes Avro messages extremely compact but completely opaque without the schema.

**Advantages**: Very compact binary format. Schemas are defined in JSON (no special language). Schema evolution is well-supported with the schema resolution mechanism. Native support in the Hadoop ecosystem and Confluent's Kafka tools.

**Disadvantages**: Requires schema to read data (cannot inspect raw bytes meaningfully). The schema-resolution mechanism, while powerful, adds complexity. Less widespread outside the Kafka/Hadoop ecosystem than Protobuf.

Avro is the default serialization format for Confluent Platform and is widely used in Kafka-based data pipelines.

## MessagePack

MessagePack is a binary format that is essentially "binary JSON." It preserves JSON's data model (maps, arrays, strings, numbers, booleans, null) but encodes them in a compact binary representation. No schema is needed; like JSON, field names are included in every message.

```python
import msgpack

data = {"order_id": "abc-123", "customer_id": 42, "total": 29.97}
packed = msgpack.packb(data)   # Compact binary bytes
unpacked = msgpack.unpackb(packed)  # Original dict
```

MessagePack messages are typically 30-50% smaller than JSON and encode/decode 2-5x faster. It is a good "upgrade from JSON" when you want better performance without introducing schema management complexity. The downside is that, like JSON, field names are repeated in every message, so it is still less compact than Protobuf or Avro. And unlike those formats, there is no schema to enforce structure or guide evolution.

## Schema Evolution

In any long-lived system, message schemas change over time. New fields are added, old fields are deprecated, types are modified. **Schema evolution** is the ability to change the schema while maintaining compatibility between producers and consumers that may be running different versions of the schema.

There are three types of compatibility:

### Backward Compatibility

A new schema can read data written by the old schema. This means consumers can be upgraded before producers. The most common requirement.

Rules for backward compatibility:
- You can add new fields, but they must have default values (so old messages without the field can still be read).
- You can remove fields (old messages with the field are simply ignored).
- You cannot change a field's type incompatibly.

### Forward Compatibility

An old schema can read data written by the new schema. This means producers can be upgraded before consumers. Useful when you cannot control consumer upgrade timing.

Rules for forward compatibility:
- You can add new fields (old readers ignore unknown fields).
- You can remove fields, but only if they had default values (old readers use the default).

### Full Compatibility

Both backward and forward compatible. This is the safest mode but also the most restrictive. New fields must have defaults, and removed fields must have had defaults. It allows producers and consumers to be upgraded in any order.

## Schema Registries

A **schema registry** is a centralized service that stores and validates schemas for messages. When a producer serializes a message, it registers the schema with the registry (if not already registered) and includes a schema ID in the message. When a consumer deserializes, it fetches the schema by ID from the registry.

The Confluent Schema Registry is the most widely used, supporting Avro, Protobuf, and JSON Schema. It provides:

- **Schema storage**: A versioned history of schemas per subject (typically per topic).
- **Compatibility checking**: When a new schema version is registered, the registry validates that it is compatible with previous versions according to the configured compatibility level.
- **Schema resolution**: Consumers can fetch the exact schema that was used to write a given message, enabling accurate deserialization even across schema changes.

```
Producer                         Schema Registry              Kafka            Consumer
   |-- Register schema v2 -------->|                           |                  |
   |<- Schema ID: 7 ---------------|                           |                  |
   |-- Produce [ID=7, data] ------>|                           |-- Partition -->  |
   |                                |                           |                  |
   |                                |<-- Fetch schema ID 7 ----|                  |
   |                                |--- Schema v2 definition->|-- Deserialize -->|
```

Without a schema registry, schema management becomes ad-hoc: teams share `.proto` files through version control, and compatibility is validated in code review (or not at all). A schema registry automates this and prevents incompatible changes from reaching production.

## Choosing a Format

**Use JSON** when human readability matters, throughput is moderate, you want maximum ecosystem compatibility, or you are building a public API where schema tooling cannot be assumed.

**Use Protobuf** when performance and message size matter, you already use gRPC, you work in a polyglot environment and want strong code generation, or you need clear field presence semantics (proto3 with optional keyword).

**Use Avro** when you are in the Kafka/Confluent ecosystem, you need dynamic schema resolution (reader does not need the exact writer schema at compile time), or you want the schema registry's compatibility enforcement.

**Use MessagePack** when you want a drop-in binary replacement for JSON with minimal code changes, schema management is not justified, or you need binary efficiency without a build step.

## Practical Tips

Include a schema version or message type field in your messages regardless of format. Even with a schema registry, having `{"schema_version": 3, "type": "OrderCreated", ...}` in the message makes debugging and routing easier.

Avoid deeply nested message structures. Flat or shallow messages are easier to evolve, faster to serialize, and simpler to process in stream processing frameworks.

Test schema evolution explicitly. Before deploying a schema change, verify that the new schema can read old messages and (if needed) that old schemas can read new messages. Automated compatibility tests in CI prevent accidental breaking changes.

Never remove or reuse field tags in Protobuf, and never reorder fields in Avro. These actions break deserialization for messages written with older schemas. In Protobuf, mark deprecated fields as `reserved` to prevent future reuse of their tag numbers.
