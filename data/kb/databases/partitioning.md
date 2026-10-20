---
domain: databases
topic: partitioning
title: "Database Partitioning and Sharding"
level: intermediate
tags: [partitioning, sharding, scalability, distributed-systems]
related: [databases/replication, databases/indexing, databases/nosql-overview]
references:
  - https://en.wikipedia.org/wiki/Partition_(database)
  - https://en.wikipedia.org/wiki/Shard_(database_architecture)
reviewed: false
last_reviewed: null
---

# Database Partitioning and Sharding

As datasets grow beyond what a single server can handle efficiently, partitioning becomes necessary. Partitioning divides a large table into smaller, more manageable pieces. When those pieces are distributed across multiple servers, this is commonly called **sharding**. Partitioning improves query performance, enables horizontal scaling, and makes maintenance operations more manageable.

## Horizontal vs. Vertical Partitioning

### Horizontal Partitioning

Horizontal partitioning (also called row-based partitioning) splits a table's rows across multiple partitions. Each partition has the same schema but contains a different subset of rows.

For example, an `orders` table with 100 million rows might be split into monthly partitions, each containing roughly 8 million rows.

```sql
-- PostgreSQL declarative partitioning
CREATE TABLE orders (
    id          BIGSERIAL,
    customer_id INTEGER NOT NULL,
    total       NUMERIC(10,2),
    created_at  TIMESTAMP NOT NULL
) PARTITION BY RANGE (created_at);

CREATE TABLE orders_2024_q1 PARTITION OF orders
    FOR VALUES FROM ('2024-01-01') TO ('2024-04-01');
CREATE TABLE orders_2024_q2 PARTITION OF orders
    FOR VALUES FROM ('2024-04-01') TO ('2024-07-01');
```

### Vertical Partitioning

Vertical partitioning (also called column-based partitioning) splits a table's columns across multiple tables. Frequently accessed columns stay together, while rarely used or large columns are separated.

```sql
-- Original wide table
-- users(id, name, email, bio, avatar_url, preferences_json, ...)

-- Split into:
-- users_core(id, name, email)              -- hot, read often
-- users_profile(user_id, bio, avatar_url)  -- warm, read sometimes
-- users_preferences(user_id, preferences_json)  -- cold, read rarely
```

This approach reduces I/O for queries that only need the core columns and allows different storage or caching strategies for each partition.

## Partitioning Strategies

### Range Partitioning

Rows are assigned to partitions based on a range of values in the partition key. This is the most common strategy for time-series data.

```sql
-- Partition by date range
CREATE TABLE logs PARTITION BY RANGE (created_at);
CREATE TABLE logs_2024_01 PARTITION OF logs
    FOR VALUES FROM ('2024-01-01') TO ('2024-02-01');
```

**Advantages**: Efficient for range queries on the partition key. Old data can be easily archived by dropping old partitions. Partition pruning is very effective.

**Disadvantages**: Can lead to **hot partitions** where the current time range receives all writes while older partitions are idle. Not suitable when the access pattern does not align with ranges.

### Hash Partitioning

A hash function is applied to the partition key, and the result determines which partition the row belongs to. This distributes data evenly across partitions.

```sql
CREATE TABLE orders PARTITION BY HASH (customer_id);
CREATE TABLE orders_p0 PARTITION OF orders
    FOR VALUES WITH (MODULUS 4, REMAINDER 0);
CREATE TABLE orders_p1 PARTITION OF orders
    FOR VALUES WITH (MODULUS 4, REMAINDER 1);
CREATE TABLE orders_p2 PARTITION OF orders
    FOR VALUES WITH (MODULUS 4, REMAINDER 2);
CREATE TABLE orders_p3 PARTITION OF orders
    FOR VALUES WITH (MODULUS 4, REMAINDER 3);
```

**Advantages**: Even data distribution prevents hot partitions. Good for high-throughput OLTP workloads.

**Disadvantages**: Range queries on the partition key are inefficient because they must scan all partitions. Changing the number of partitions (rebalancing) requires rehashing and moving data.

### List Partitioning

Rows are assigned to partitions based on specific values of the partition key.

```sql
CREATE TABLE customers PARTITION BY LIST (region);
CREATE TABLE customers_us PARTITION OF customers
    FOR VALUES IN ('US', 'CA');
CREATE TABLE customers_eu PARTITION OF customers
    FOR VALUES IN ('UK', 'DE', 'FR');
CREATE TABLE customers_apac PARTITION OF customers
    FOR VALUES IN ('JP', 'AU', 'SG');
```

**Advantages**: Full control over data placement. Useful when the partition key has a limited set of known values.

**Disadvantages**: Uneven partition sizes if some values are much more common. Adding new values requires creating new partitions.

### Composite Partitioning

Combines multiple strategies. For example, first partition by range (month), then sub-partition by hash (customer_id). This can optimize for both time-range queries and even write distribution.

## Sharding: Distributed Partitioning

When partitions are spread across multiple database servers, this is called **sharding**. Each server (shard) holds a subset of the data and handles queries for that subset independently.

### Shard Key Selection

Choosing the right shard key is the most critical decision in a sharded system. The shard key determines which server a row lives on.

**Good shard key properties**:
- **High cardinality**: Many distinct values to distribute data evenly.
- **Even distribution**: No single value should contain a disproportionate amount of data.
- **Query alignment**: Most queries should be able to target a single shard.

For an e-commerce application, `customer_id` might be a good shard key if most queries are scoped to a single customer. A `timestamp` would be poor because all writes hit the current time shard.

### Shard Routing

Clients need to know which shard to query. Common approaches:

**Application-level routing**: The application computes the shard from the shard key (e.g., `shard = hash(customer_id) % num_shards`).

**Proxy-level routing**: A database proxy (like Vitess for MySQL or Citus for PostgreSQL) handles routing transparently.

**Directory-based routing**: A lookup service maps shard keys to shards. More flexible but adds a network hop and a single point of failure.

## Rebalancing Strategies

As data grows or servers are added/removed, data must be redistributed across partitions. This process is called rebalancing.

### Fixed Number of Partitions

Create many more partitions than servers upfront (e.g., 1000 partitions for 10 servers). Each server handles ~100 partitions. When a server is added, some partitions are moved to it. The partition assignment changes, but no data is rehashed.

This is the approach used by Elasticsearch, Riak, and CouchDB.

### Dynamic Partitioning

Partitions split when they exceed a size threshold and merge when they shrink below one. The database handles this automatically, adapting to data growth.

Used by HBase, RethinkDB, and MongoDB.

### Consistent Hashing

A hash ring minimizes data movement when nodes are added or removed. Each node is assigned multiple points on the ring, and each key maps to the nearest clockwise node. When a node is added, it takes responsibility for a portion of the ring, moving only the keys in that portion.

This approach is used by Dynamo, Cassandra, and similar systems.

## Cross-Partition Queries

The biggest challenge with partitioning is queries that span multiple partitions.

### Scatter-Gather

The query is sent to all relevant partitions (scatter), their results are collected and merged (gather). This works but has latency equal to the slowest partition and consumes resources on all shards.

```sql
-- If orders are sharded by customer_id, this query hits all shards:
SELECT COUNT(*) FROM orders WHERE created_at >= '2024-01-01';

-- This query hits only one shard:
SELECT * FROM orders WHERE customer_id = 42;
```

### Cross-Shard Joins

Joining data across shards is expensive and complex. Strategies include:
- **Denormalize**: Store the joined data on the same shard. For instance, store the customer's name directly on the order row.
- **Broadcast table**: Replicate small reference tables (like countries or product categories) to all shards.
- **Application-level joins**: Fetch data from each shard separately and join in application code.

### Cross-Shard Transactions

Distributed transactions across shards are notoriously difficult. Two-phase commit (2PC) can achieve atomicity but at significant performance and availability cost. Many sharded systems simply avoid cross-shard transactions or use eventual consistency.

## Partition Pruning

The optimizer's ability to skip irrelevant partitions is called **partition pruning**. For pruning to work, the query must include a condition on the partition key.

```sql
-- With range partitioning on created_at:
-- This query prunes to only the relevant monthly partition
SELECT * FROM orders
WHERE created_at >= '2024-03-01' AND created_at < '2024-04-01';

-- This query cannot prune; it scans all partitions
SELECT * FROM orders WHERE customer_id = 42;
```

Verify that pruning is happening by checking `EXPLAIN`:

```sql
EXPLAIN SELECT * FROM orders WHERE created_at = '2024-03-15';
-- Should show scans only on the March 2024 partition
```

## When to Partition

Partitioning adds complexity. Use it when you have evidence of a problem it solves:

- **Table size exceeds memory**: Queries on a table too large for the buffer cache benefit from partition pruning.
- **Maintenance operations are slow**: `VACUUM`, `REINDEX`, and backups on very large tables can be performed per-partition.
- **Time-based data retention**: Dropping an old partition is instant, versus a slow `DELETE` followed by `VACUUM`.
- **Write throughput limits**: Sharding spreads writes across servers when a single server cannot keep up.

Do not partition prematurely. A single well-indexed PostgreSQL server can handle tables with hundreds of millions of rows. Partition when you have measured evidence that the added complexity is warranted.

## Practical Guidelines

1. **Choose the partition key based on your query patterns**, not on data size alone.
2. **Align partitioning with your most common query predicates** to enable pruning.
3. **Monitor partition sizes** for skew. Uneven partitions negate the benefits.
4. **Plan for rebalancing** from the start. Adding shards later is painful without a strategy.
5. **Minimize cross-partition queries**. Design your data model so that the most frequent operations target a single partition.
6. **Use database-native partitioning** (PostgreSQL declarative partitioning, MySQL partitioning) before building application-level sharding.
7. **Test with realistic data volumes**. Partitioning behavior changes significantly between thousands and billions of rows.
