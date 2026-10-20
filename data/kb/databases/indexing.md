---
domain: databases
topic: indexing
title: "Database Indexing"
level: intermediate
tags: [indexing, b-tree, performance, query-optimization]
related: [databases/query-optimization, databases/sql-fundamentals, databases/relational-model]
references:
  - https://en.wikipedia.org/wiki/Database_index
  - https://en.wikipedia.org/wiki/B-tree
reviewed: false
last_reviewed: null
---

# Database Indexing

An index is a data structure that allows the database to find rows matching a condition without scanning the entire table. Without indexes, a query like `SELECT * FROM users WHERE email = 'alice@example.com'` requires reading every row in the table (a sequential scan). With an index on `email`, the database can locate the matching row in logarithmic time. Understanding when and how to create indexes is one of the most impactful skills for database performance.

## How Indexes Work

Conceptually, an index is like the index at the back of a textbook. Instead of reading every page to find a topic, you look up the topic in the index and jump directly to the relevant pages.

In database terms, an index stores a sorted copy of one or more columns along with pointers (typically row IDs or physical locations) back to the full rows in the table. The database uses this sorted structure to quickly locate rows matching a query condition.

## B-Tree Indexes

The B-tree (balanced tree) is the default and most versatile index type in virtually all relational databases. It is an ordered, self-balancing tree structure where:

- **Internal nodes** contain keys and pointers to child nodes.
- **Leaf nodes** contain keys and pointers to the actual table rows.
- All leaf nodes are at the same depth, ensuring consistent lookup time.

A B-tree index supports:
- **Equality lookups**: `WHERE email = 'alice@example.com'`
- **Range queries**: `WHERE created_at >= '2024-01-01' AND created_at < '2024-02-01'`
- **Prefix matching**: `WHERE name LIKE 'Ali%'` (but NOT `LIKE '%ice'`)
- **Sorting**: `ORDER BY created_at` can use the index to avoid a separate sort step.

```sql
CREATE INDEX idx_users_email ON users(email);
CREATE INDEX idx_orders_created ON orders(created_at);
```

The lookup cost is O(log n), where n is the number of indexed rows. For a table with 10 million rows, this typically means 3-4 disk reads instead of millions.

## Hash Indexes

Hash indexes use a hash function to map keys to buckets. They support only **exact equality** lookups, not range queries or sorting.

```sql
-- PostgreSQL syntax
CREATE INDEX idx_users_email_hash ON users USING hash(email);
```

Hash indexes are faster than B-trees for pure equality lookups because the cost is O(1) rather than O(log n). However, their limitations are significant:
- No range queries (`BETWEEN`, `<`, `>`)
- No sorting
- No prefix matching
- Historically, not crash-safe in some databases (PostgreSQL fixed this in version 10)

In practice, B-tree indexes are almost always preferred because they are more versatile with only marginally slower equality lookups. Use hash indexes only when profiling shows equality lookups on a specific column are a bottleneck and the column is never used in range queries.

## Composite (Multi-Column) Indexes

A composite index covers multiple columns. The column order matters significantly because B-tree indexes are organized left to right.

```sql
CREATE INDEX idx_orders_customer_date ON orders(customer_id, created_at);
```

This index efficiently supports:
- `WHERE customer_id = 42` (uses the first column)
- `WHERE customer_id = 42 AND created_at > '2024-01-01'` (uses both columns)
- `WHERE customer_id = 42 ORDER BY created_at` (uses both for lookup and sort)

This index does NOT efficiently support:
- `WHERE created_at > '2024-01-01'` (skips the first column; the index cannot help)

This is the **leftmost prefix rule**: a composite index can be used for queries that filter on a prefix of the indexed columns, starting from the left.

### Column Ordering Strategy

When designing composite indexes, put columns in this order:
1. **Equality columns first**: Columns compared with `=`
2. **Range columns last**: Columns compared with `<`, `>`, `BETWEEN`
3. **Consider selectivity**: Among equality columns, more selective columns (fewer matching rows) first can help

```sql
-- Optimal for: WHERE status = 'active' AND region = 'US' AND created_at > '2024-01-01'
CREATE INDEX idx_orders_status_region_date ON orders(status, region, created_at);
```

## Covering Indexes

A covering index includes all columns needed by a query, so the database can satisfy the query entirely from the index without accessing the table ("index-only scan").

```sql
-- If a common query is:
SELECT customer_id, created_at, total FROM orders WHERE customer_id = 42;

-- A covering index includes all three columns:
CREATE INDEX idx_orders_covering ON orders(customer_id, created_at, total);
```

PostgreSQL also supports `INCLUDE` for non-searchable payload columns:

```sql
CREATE INDEX idx_orders_customer ON orders(customer_id) INCLUDE (created_at, total);
```

The `INCLUDE` columns are stored in the index leaf nodes but are not part of the search key, keeping the tree smaller.

Covering indexes can dramatically reduce I/O for frequently executed queries, but they come at the cost of larger indexes and slower writes.

## Partial Indexes

A partial index covers only a subset of rows, defined by a `WHERE` clause on the index itself.

```sql
-- Only index active users (assuming most users are inactive)
CREATE INDEX idx_users_active_email ON users(email) WHERE active = true;
```

Partial indexes are smaller than full indexes, which means:
- Less storage space
- Faster to scan
- Less overhead on inserts and updates for excluded rows

They are ideal when queries consistently filter on a condition that excludes most rows, such as `WHERE deleted_at IS NULL` or `WHERE status = 'pending'`.

## Index Selectivity

**Selectivity** measures how well an index discriminates between rows. It is the ratio of distinct values to total rows:

```
selectivity = number of distinct values / total number of rows
```

- A `UNIQUE` index has selectivity of 1.0 (maximum, every value is different).
- A boolean column (`true`/`false`) on a million-row table has selectivity near 0.000002 (minimum).

Low-selectivity indexes are generally not useful. If an index on `gender` returns 50% of the table's rows, the database is better off doing a sequential scan. A rule of thumb: an index is helpful when the matching rows are less than about 10-15% of the total rows.

The exception is when a low-selectivity column is the first column of a composite index used together with high-selectivity columns, or when it is used in a partial index.

## When Indexes Hurt

Indexes are not free. Every index carries costs:

### Write Overhead

Each `INSERT`, `UPDATE`, or `DELETE` must also update every index on the table. A table with 10 indexes makes writes roughly 10 times slower than a table with no indexes (for the index maintenance portion).

### Storage Cost

Indexes consume disk space. A covering index on a wide table can be as large as the table itself.

### Maintenance

Indexes can become fragmented over time (especially B-trees after many deletes). Periodic `REINDEX` or `VACUUM` operations may be needed.

### Query Planner Confusion

Too many indexes can confuse the query planner, leading it to choose a suboptimal index. The planner relies on statistics that may be stale.

### Unused Indexes

An index that no query uses is pure overhead. Regularly audit your indexes:

```sql
-- PostgreSQL: find unused indexes
SELECT schemaname, relname, indexrelname, idx_scan
FROM pg_stat_user_indexes
WHERE idx_scan = 0
ORDER BY pg_relation_size(indexrelid) DESC;
```

## Index Types in PostgreSQL

PostgreSQL offers several specialized index types beyond B-tree and hash:

- **GIN (Generalized Inverted Index)**: Efficient for multi-valued columns like arrays, JSONB, and full-text search vectors.
- **GiST (Generalized Search Tree)**: Supports spatial data (PostGIS), range types, and full-text search.
- **BRIN (Block Range Index)**: Extremely compact indexes for naturally ordered data (like timestamps in append-only tables). Stores min/max values per block range.
- **SP-GiST**: Supports partitioned search trees for data like phone numbers or IP addresses.

## Practical Guidelines

1. **Index columns used in WHERE, JOIN, and ORDER BY** clauses of your most frequent queries.
2. **Use composite indexes** rather than multiple single-column indexes when queries filter on multiple columns together.
3. **Respect the leftmost prefix rule** when designing composite indexes.
4. **Monitor index usage** and drop unused indexes.
5. **Do not index every column**. Be surgical; each index is a trade-off between read speed and write overhead.
6. **Use EXPLAIN ANALYZE** to verify your indexes are actually being used.
7. **Consider partial indexes** for columns with skewed distributions.
8. **Keep statistics up to date** by running `ANALYZE` (PostgreSQL) or equivalent.

Good indexing is about finding the right balance between read performance and write overhead for your specific workload. Profile first, then index the queries that matter most.
