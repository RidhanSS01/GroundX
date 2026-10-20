---
domain: databases
topic: nosql-overview
title: "NoSQL Database Overview"
level: intermediate
tags: [nosql, document-stores, key-value, graph-databases, cap-theorem]
related: [databases/relational-model, databases/replication, databases/partitioning]
references:
  - https://en.wikipedia.org/wiki/NoSQL
  - https://en.wikipedia.org/wiki/CAP_theorem
reviewed: false
last_reviewed: null
---

# NoSQL Database Overview

NoSQL ("Not Only SQL") databases emerged as alternatives to relational databases for workloads where rigid schemas, complex joins, or single-server architectures are limiting. Rather than a single technology, NoSQL is an umbrella term for several distinct data model families, each optimized for different access patterns. Understanding when to use each type, and when a relational database remains the better choice, is essential for good architecture decisions.

## Document Stores

Document stores organize data as semi-structured documents, typically JSON (or BSON). Each document is self-contained, holding all the data needed to represent an entity, including nested objects and arrays.

**Examples**: MongoDB, CouchDB, Amazon DocumentDB, Firestore.

### Data Model

```json
{
  "_id": "order_12345",
  "customer": {
    "name": "Alice Chen",
    "email": "alice@example.com"
  },
  "items": [
    {"product": "Widget", "quantity": 3, "price": 9.99},
    {"product": "Gadget", "quantity": 1, "price": 24.99}
  ],
  "total": 54.96,
  "status": "shipped",
  "created_at": "2024-03-15T10:30:00Z"
}
```

### Strengths

- **Flexible schema**: Documents in the same collection can have different fields. Schema evolution is easier than ALTER TABLE migrations.
- **Natural mapping to objects**: Documents map directly to application objects, reducing the impedance mismatch between code and storage.
- **Embedded data eliminates joins**: Related data is often nested within the document, so reads fetch everything in a single operation.

### Weaknesses

- **Data duplication**: Embedding related data means the same information may exist in multiple documents. Updates to shared data require changing multiple documents.
- **Limited cross-document queries**: Joins are either unsupported or expensive. If your access patterns require combining data from different collections, a relational database is likely a better fit.
- **Unbounded document growth**: If embedded arrays grow without limit (e.g., a user's entire comment history), documents can become very large, hurting performance.

### When to Use

Document stores work well for content management, user profiles, product catalogs, event logging, and any domain where entities are naturally self-contained and queries are scoped to individual documents or simple filters.

## Key-Value Stores

Key-value stores are the simplest NoSQL model. Each record is a key-value pair where the value is opaque to the database (a blob, string, or serialized object). The only operations are get, put, and delete by key.

**Examples**: Redis, Amazon DynamoDB (also supports document queries), Memcached, etcd.

### Strengths

- **Extreme performance**: Lookups by key are O(1). Many key-value stores operate entirely in memory.
- **Simplicity**: No schema, no query language, no joins. The API is trivially simple.
- **Horizontal scalability**: Easy to shard by key.

### Weaknesses

- **No query flexibility**: You can only retrieve data by its exact key. No filtering, sorting, or aggregation.
- **No relationships**: There is no concept of references between records.

### When to Use

Key-value stores are ideal for caching (session data, API responses), rate limiting, feature flags, leaderboards, and any use case where data is accessed by a known key with predictable patterns.

Redis extends the basic model with data structures (lists, sets, sorted sets, hashes, streams) that make it useful as a message broker, job queue, and real-time analytics engine, far beyond simple caching.

## Wide-Column Stores

Wide-column stores organize data into rows and columns, but unlike relational tables, each row can have a different set of columns. Data is stored in column families, and columns are grouped by access pattern rather than entity structure.

**Examples**: Apache Cassandra, Apache HBase, Google Bigtable, ScyllaDB.

### Data Model

A wide-column store can be thought of as a two-level map: the first key is the row key (partition key), and within each row, data is organized into columns that are sorted and can be dynamically created.

```
Row Key: "user:alice"
  Column Family "profile":
    name: "Alice Chen"
    email: "alice@example.com"
  Column Family "activity":
    2024-03-15T10:30: "logged_in"
    2024-03-15T11:00: "viewed_dashboard"
    2024-03-15T11:15: "exported_report"
```

### Strengths

- **Write-optimized**: Designed for high write throughput. Cassandra, for example, uses a log-structured merge tree (LSM tree) that makes writes append-only.
- **Linear scalability**: Adding nodes increases capacity predictably.
- **Time-series friendly**: Sorting columns by timestamp is natural, making wide-column stores excellent for IoT data, metrics, and event logs.

### Weaknesses

- **Limited query patterns**: Queries are efficient only along the partition key and sort key. Ad-hoc queries on arbitrary columns are slow or impossible.
- **Denormalization required**: Data modeling in Cassandra is "query-first": you design tables around your query patterns, often duplicating data across multiple tables.
- **Operational complexity**: Running and tuning a Cassandra cluster requires significant expertise.

### When to Use

Wide-column stores are ideal for write-heavy time-series data, IoT sensor data, activity feeds, and messaging systems where access patterns are predictable and volume is massive.

## Graph Databases

Graph databases store data as nodes (entities) and edges (relationships). Both nodes and edges can have properties. They are optimized for traversing relationships, which is expensive in relational databases (requiring recursive joins).

**Examples**: Neo4j, Amazon Neptune, ArangoDB, JanusGraph.

### Data Model

```
(Alice)-[:FRIENDS_WITH {since: 2020}]->(Bob)
(Bob)-[:WORKS_AT]->(Acme Corp)
(Alice)-[:WORKS_AT]->(TechCo)
(Alice)-[:LIKES]->(Graph Databases)
```

### Query Example (Cypher, Neo4j's query language)

```cypher
// Find friends of friends who work at the same company
MATCH (me:Person {name: "Alice"})-[:FRIENDS_WITH]->(friend)-[:FRIENDS_WITH]->(fof)
WHERE (fof)-[:WORKS_AT]->(:Company)<-[:WORKS_AT]-(me)
AND NOT (me)-[:FRIENDS_WITH]->(fof)
RETURN fof.name
```

### Strengths

- **Relationship-first queries**: Traversing relationships is a first-class operation with constant-time per hop, regardless of total graph size.
- **Flexible schema**: Add new node types, edge types, and properties without migration.
- **Pattern matching**: Complex relationship patterns that would require multiple self-joins in SQL can be expressed naturally.

### Weaknesses

- **Not optimized for aggregation**: Counting, summing, and grouping across the entire graph is slower than in relational or columnar databases.
- **Scaling challenges**: Graph traversals are inherently difficult to shard because related nodes may be on different servers.
- **Smaller ecosystem**: Fewer tools, integrations, and practitioners compared to relational databases.

### When to Use

Graph databases excel at social networks, recommendation engines, fraud detection, knowledge graphs, network topology analysis, and any domain where the relationships between entities are as important as the entities themselves.

## The CAP Theorem

The CAP theorem (Brewer's theorem) states that a distributed system can provide at most two of the following three guarantees simultaneously:

- **Consistency (C)**: Every read returns the most recent write (linearizability).
- **Availability (A)**: Every request receives a response, even if some nodes are down.
- **Partition tolerance (P)**: The system continues to operate despite network partitions between nodes.

Since network partitions are unavoidable in distributed systems, the real choice is between **CP** (consistency over availability) and **AP** (availability over consistency) during a partition.

**CP systems** (e.g., HBase, etcd, ZooKeeper): During a partition, some requests may be rejected to preserve consistency. Suitable for financial transactions, configuration management, and leader election.

**AP systems** (e.g., Cassandra, CouchDB, DynamoDB in its default mode): During a partition, all nodes continue serving requests, but some may return stale data. Suitable for social media feeds, product catalogs, and analytics where temporary inconsistency is acceptable.

### Beyond CAP

The CAP theorem is often oversimplified. In practice:
- Most systems are not purely CP or AP; they make different trade-offs for different operations.
- The PACELC theorem extends CAP: even in the absence of partitions, there is a trade-off between **latency** and **consistency**.
- Eventual consistency is a spectrum, not a binary. Systems like Cassandra offer tunable consistency levels per query.

## NoSQL vs. Relational: Decision Framework

Choose a **relational database** when:
- Your data has well-defined relationships and benefits from normalization.
- You need complex queries with joins, aggregations, and filtering across multiple dimensions.
- ACID transactions are essential (financial systems, inventory management).
- You need a flexible query language for ad-hoc analysis.
- Your data volume fits on a single server or a small cluster.

Choose a **NoSQL database** when:
- Your access patterns are simple and predictable (key lookups, single-entity reads).
- You need horizontal write scalability beyond what a single server can handle.
- Your data is naturally semi-structured or hierarchical.
- Schema flexibility is important (rapidly evolving data models).
- You can accept eventual consistency for better availability and latency.

Many modern applications use **polyglot persistence**: PostgreSQL for transactional data, Redis for caching and sessions, Elasticsearch for full-text search, and a document store for content. The key is choosing the right tool for each part of the problem rather than forcing one database to serve all needs.
