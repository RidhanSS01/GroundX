---
domain: databases
topic: query-optimization
title: "Query Optimization"
level: intermediate
tags: [query-optimization, execution-plans, joins, performance]
related: [databases/indexing, databases/sql-fundamentals, databases/database-monitoring]
references:
  - https://en.wikipedia.org/wiki/Query_optimization
  - https://en.wikipedia.org/wiki/Join_(SQL)
reviewed: false
last_reviewed: null
---

# Query Optimization

Query optimization is the process of selecting the most efficient execution strategy for a SQL query. The database's query optimizer evaluates many possible plans and chooses one based on estimated cost. Understanding how this process works helps you write queries that the optimizer can execute efficiently and diagnose performance problems when they arise.

## Query Execution Pipeline

When you submit a SQL query, it goes through several stages:

1. **Parsing**: The SQL text is parsed into an abstract syntax tree (AST). Syntax errors are caught here.
2. **Rewriting**: The query is transformed using rules (e.g., view expansion, predicate pushdown).
3. **Planning/Optimization**: The optimizer generates candidate execution plans and estimates their cost.
4. **Execution**: The chosen plan is executed, producing the result set.

The optimizer's job is step 3: finding a plan that minimizes the estimated total cost, typically measured in disk I/O, CPU, and memory usage.

## Reading Execution Plans

The `EXPLAIN` command reveals the plan the optimizer chose. `EXPLAIN ANALYZE` actually runs the query and shows real execution times alongside estimates.

```sql
EXPLAIN ANALYZE
SELECT c.name, COUNT(o.id) as order_count
FROM customers c
JOIN orders o ON c.id = o.customer_id
WHERE o.created_at >= '2024-01-01'
GROUP BY c.id, c.name
ORDER BY order_count DESC
LIMIT 10;
```

A plan is a tree of **nodes**. Each node represents an operation. Key things to look for:

- **Seq Scan** (Sequential Scan): Reads the entire table. Acceptable for small tables; a red flag on large tables.
- **Index Scan**: Uses an index to locate rows. Much faster for selective queries.
- **Index Only Scan**: Satisfies the query entirely from the index without accessing the table (a covering index).
- **Bitmap Index Scan + Bitmap Heap Scan**: Uses an index to build a bitmap of matching pages, then reads those pages. Efficient for medium-selectivity queries.
- **Nested Loop / Hash Join / Merge Join**: Different strategies for combining rows from two tables.
- **Sort**: Explicit sort operation. Check if an index could provide the order instead.
- **Aggregate / HashAggregate / GroupAggregate**: Computes aggregations.

### Key Metrics

- **cost**: Two numbers (startup cost .. total cost) in arbitrary units. The optimizer minimizes total cost.
- **rows**: Estimated number of rows produced by this node.
- **actual time**: Real execution time in milliseconds (only with `EXPLAIN ANALYZE`).
- **actual rows**: Real number of rows produced (only with `EXPLAIN ANALYZE`).
- **loops**: How many times this node was executed.

When estimated rows differ dramatically from actual rows, the optimizer is working with bad statistics, which often leads to poor plan choices.

## Cost-Based Optimization

The optimizer uses **statistics** about the data to estimate costs. These statistics include:

- **Table row counts**: How many rows each table contains.
- **Column statistics**: Distinct value counts, most common values, histograms of value distribution, null fractions.
- **Correlation**: How physically ordered the data is relative to the index.

PostgreSQL stores these in the `pg_statistic` catalog (human-readable via `pg_stats`). The `ANALYZE` command updates them:

```sql
ANALYZE orders;  -- Update statistics for the orders table
```

Stale statistics are one of the most common causes of poor query plans. PostgreSQL's autovacuum daemon runs `ANALYZE` periodically, but after bulk data changes, a manual `ANALYZE` is advisable.

## Join Strategies

When joining two tables, the optimizer chooses from several algorithms:

### Nested Loop Join

For each row in the outer table, scan the inner table for matches. Simple and efficient when the outer table is small and the inner table has an index on the join column.

- **Best for**: Small outer table, indexed inner table, highly selective joins.
- **Cost**: O(N * M) worst case (no index), O(N * log M) with index.
- **Memory**: Low.

### Hash Join

Build a hash table from the smaller table, then probe it with rows from the larger table.

- **Best for**: Large tables with no useful index, equi-joins.
- **Cost**: O(N + M) for building and probing.
- **Memory**: Requires the hash table to fit in `work_mem`. If it does not, the database spills to disk, slowing the operation significantly.

```sql
-- Increasing work_mem can help hash joins stay in memory
SET work_mem = '256MB';
EXPLAIN ANALYZE SELECT ...;
SET work_mem = '4MB';  -- reset to default
```

### Merge Join

Sort both tables on the join column, then merge them in a single pass. Efficient when both inputs are already sorted (e.g., from index scans).

- **Best for**: Large tables that are already sorted or have indexes on the join columns.
- **Cost**: O(N log N + M log M) for sorting, O(N + M) for merging. Free if inputs are pre-sorted.
- **Memory**: Moderate (for sorting).

### Choosing the Right Join Strategy

The optimizer usually chooses well if statistics are accurate. When it does not, check:
1. Are statistics up to date? Run `ANALYZE`.
2. Is `work_mem` too low for hash joins? Increase it.
3. Is the estimated row count way off? This often indicates a correlation the optimizer does not know about.

## Common Anti-Patterns

### Functions on Indexed Columns

Wrapping an indexed column in a function prevents index usage:

```sql
-- BAD: cannot use index on created_at
SELECT * FROM orders WHERE EXTRACT(YEAR FROM created_at) = 2024;

-- GOOD: use a range condition that preserves the index
SELECT * FROM orders
WHERE created_at >= '2024-01-01' AND created_at < '2025-01-01';
```

If you frequently query on a computed expression, create an **expression index**:

```sql
CREATE INDEX idx_orders_year ON orders(EXTRACT(YEAR FROM created_at));
```

### Implicit Type Casting

If the column type and the value type differ, the database may cast the column, preventing index use:

```sql
-- If user_id is an INTEGER column:
-- BAD: comparing with a string forces a cast
SELECT * FROM orders WHERE user_id = '42';

-- GOOD: use the correct type
SELECT * FROM orders WHERE user_id = 42;
```

### SELECT * in Production Queries

Selecting all columns when you only need a few has multiple costs:
- More data transferred from disk and over the network.
- Prevents covering index usage (index-only scans).
- Makes the query fragile to schema changes.

### N+1 Query Pattern

Executing one query to fetch a list, then one query per item to fetch related data:

```python
# BAD: N+1 queries
users = db.query("SELECT * FROM users LIMIT 100")
for user in users:
    orders = db.query("SELECT * FROM orders WHERE user_id = %s", [user.id])
```

```python
# GOOD: single query with JOIN or IN
users = db.query("""
    SELECT u.*, o.id as order_id, o.total
    FROM users u
    LEFT JOIN orders o ON u.id = o.user_id
    WHERE u.id IN (SELECT id FROM users LIMIT 100)
""")
```

### Correlated Subqueries That Could Be Joins

Correlated subqueries execute once per row of the outer query. They can often be rewritten as joins:

```sql
-- Slow: correlated subquery
SELECT name, (SELECT MAX(total) FROM orders o WHERE o.customer_id = c.id)
FROM customers c;

-- Faster: LEFT JOIN with aggregation
SELECT c.name, MAX(o.total)
FROM customers c
LEFT JOIN orders o ON c.id = o.customer_id
GROUP BY c.id, c.name;
```

### Using DISTINCT to Fix Duplicate Results

If your query returns duplicates and you add `DISTINCT` to fix it, the real problem is almost always an incorrect join or missing condition. `DISTINCT` is expensive (it requires sorting or hashing the entire result set) and masks the underlying bug.

### OR Conditions on Different Columns

`OR` conditions across different columns often prevent index usage:

```sql
-- May not use either index well
SELECT * FROM products WHERE name = 'Widget' OR category_id = 5;

-- Better: use UNION to let each branch use its own index
SELECT * FROM products WHERE name = 'Widget'
UNION
SELECT * FROM products WHERE category_id = 5;
```

## Optimizer Hints and Overrides

Most databases allow you to influence the optimizer when it makes a poor choice:

- **PostgreSQL**: Does not support traditional hints but lets you disable specific plan types for debugging: `SET enable_seqscan = off;`
- **MySQL**: Supports `USE INDEX`, `FORCE INDEX`, `IGNORE INDEX` hints.
- **SQL Server**: Supports query hints like `OPTION (HASH JOIN)`.

Use hints as a last resort. If you need a hint, first check whether better statistics, a better index, or a query rewrite could solve the problem. Hints create maintenance burden because they may become suboptimal as data changes.

## Practical Optimization Workflow

1. **Identify slow queries**: Use slow query logs or `pg_stat_statements` to find the most time-consuming queries.
2. **Run EXPLAIN ANALYZE**: Understand what the optimizer is doing.
3. **Compare estimates to actuals**: Large discrepancies indicate statistics problems.
4. **Update statistics**: Run `ANALYZE` on relevant tables.
5. **Check for missing indexes**: Look for sequential scans on large tables.
6. **Rewrite the query**: Eliminate anti-patterns, simplify subqueries, reduce unnecessary work.
7. **Tune configuration**: Adjust `work_mem`, `effective_cache_size`, and other planner parameters.
8. **Measure again**: Verify the improvement with `EXPLAIN ANALYZE`.

Query optimization is empirical. Measure, change one thing, measure again. Intuition about what is slow is often wrong; let the execution plan and actual timings guide your decisions.
