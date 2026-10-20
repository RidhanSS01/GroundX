---
domain: databases
topic: sql-fundamentals
title: "SQL Query Fundamentals"
level: intermediate
tags: [sql, queries, joins, window-functions, cte]
related: [databases/relational-model, databases/query-optimization, databases/indexing]
references:
  - https://en.wikipedia.org/wiki/SQL
  - https://en.wikipedia.org/wiki/Window_function_(SQL)
reviewed: false
last_reviewed: null
---

# SQL Query Fundamentals

SQL (Structured Query Language) is the standard interface for interacting with relational databases. While different database systems have their own extensions, the core language is remarkably consistent across PostgreSQL, MySQL, SQL Server, and SQLite. Mastering SQL means understanding how its clauses compose to express complex data retrieval and manipulation.

## Anatomy of a SELECT Statement

A SQL query follows a specific clause order, though the database processes them in a different logical sequence:

```sql
SELECT columns          -- 5. Project columns
FROM table              -- 1. Identify source tables
WHERE condition         -- 2. Filter rows
GROUP BY columns        -- 3. Aggregate groups
HAVING condition        -- 4. Filter groups
ORDER BY columns        -- 6. Sort results
LIMIT n OFFSET m        -- 7. Paginate
```

The numbers above show the **logical execution order**, which differs from the written order. Understanding this is crucial: you cannot reference an alias defined in `SELECT` within the `WHERE` clause because `WHERE` is evaluated before `SELECT`.

## FROM and JOINs

The `FROM` clause identifies the source tables. When multiple tables are involved, `JOIN` specifies how to combine them.

### INNER JOIN

Returns only rows where the join condition matches in both tables.

```sql
SELECT s.name, e.grade, c.title
FROM students s
INNER JOIN enrollments e ON s.id = e.student_id
INNER JOIN courses c ON e.course_id = c.id;
```

### LEFT (OUTER) JOIN

Returns all rows from the left table, with `NULL` for columns from the right table when no match exists.

```sql
SELECT s.name, COUNT(e.id) as enrollment_count
FROM students s
LEFT JOIN enrollments e ON s.id = e.student_id
GROUP BY s.id, s.name;
```

This query includes students with zero enrollments, which an `INNER JOIN` would exclude.

### RIGHT JOIN and FULL OUTER JOIN

`RIGHT JOIN` is the mirror of `LEFT JOIN`. `FULL OUTER JOIN` returns all rows from both sides, filling `NULL` where there is no match. In practice, `LEFT JOIN` covers most use cases; the others are rarely needed.

### CROSS JOIN

Produces the Cartesian product of two tables. Every row from the first table is paired with every row from the second. This is useful for generating combinations but dangerous with large tables since the result set size is multiplicative.

```sql
SELECT d.name as day, t.slot as time_slot
FROM days d CROSS JOIN time_slots t;
```

### Self Joins

A table can be joined to itself. This is common for hierarchical data.

```sql
SELECT e.name as employee, m.name as manager
FROM employees e
LEFT JOIN employees m ON e.manager_id = m.id;
```

## WHERE: Filtering Rows

The `WHERE` clause filters individual rows before any aggregation occurs.

```sql
SELECT * FROM orders
WHERE status = 'shipped'
  AND total_amount > 100
  AND created_at >= '2024-01-01'
  AND customer_id IN (SELECT id FROM customers WHERE region = 'US');
```

Key operators: `=`, `!=` (or `<>`), `<`, `>`, `<=`, `>=`, `BETWEEN`, `IN`, `LIKE`, `IS NULL`, `IS NOT NULL`, `AND`, `OR`, `NOT`.

A common mistake is using `= NULL` instead of `IS NULL`. In SQL, `NULL` represents an unknown value, and any comparison with `NULL` (including `NULL = NULL`) evaluates to `NULL` (neither true nor false).

## GROUP BY and Aggregation

`GROUP BY` collapses rows sharing the same values in specified columns into a single row per group. Aggregate functions compute summary values across each group.

```sql
SELECT department, COUNT(*) as headcount, AVG(salary) as avg_salary
FROM employees
GROUP BY department;
```

Common aggregate functions: `COUNT()`, `SUM()`, `AVG()`, `MIN()`, `MAX()`, `STRING_AGG()` (PostgreSQL), `GROUP_CONCAT()` (MySQL).

**Rule**: Every column in `SELECT` must either appear in `GROUP BY` or be inside an aggregate function. Violating this is a common error (MySQL historically allowed it with unpredictable results; strict mode now rejects it).

## HAVING: Filtering Groups

`HAVING` filters groups after aggregation, while `WHERE` filters individual rows before aggregation. This distinction is critical.

```sql
-- Find departments with more than 10 employees
SELECT department, COUNT(*) as headcount
FROM employees
WHERE active = true           -- filter individual rows first
GROUP BY department
HAVING COUNT(*) > 10;         -- then filter groups
```

You cannot use `HAVING` without `GROUP BY` (in standard SQL). If you find yourself using `HAVING` without an aggregate, you probably want `WHERE` instead.

## ORDER BY and LIMIT

`ORDER BY` sorts the result set. Without it, the order of rows is undefined and should never be relied upon.

```sql
SELECT name, salary
FROM employees
ORDER BY salary DESC, name ASC
LIMIT 20 OFFSET 40;  -- page 3 of 20-per-page results
```

**Performance note**: `LIMIT` with a large `OFFSET` is inefficient because the database still processes all preceding rows. For deep pagination, consider keyset pagination instead:

```sql
-- Instead of OFFSET, use the last seen value
SELECT * FROM products
WHERE id > 1000          -- last ID from previous page
ORDER BY id ASC
LIMIT 20;
```

## Subqueries

A subquery is a query nested inside another query. They appear in `WHERE`, `FROM`, or `SELECT` clauses.

### Scalar Subquery (returns one value)

```sql
SELECT name, salary
FROM employees
WHERE salary > (SELECT AVG(salary) FROM employees);
```

### Table Subquery (returns rows)

```sql
SELECT * FROM orders
WHERE customer_id IN (
    SELECT id FROM customers WHERE country = 'Canada'
);
```

### Correlated Subquery (references outer query)

```sql
SELECT e.name, e.salary, e.department
FROM employees e
WHERE e.salary > (
    SELECT AVG(e2.salary)
    FROM employees e2
    WHERE e2.department = e.department
);
```

Correlated subqueries execute once per row of the outer query, which can be slow. They can often be rewritten as joins for better performance.

## Common Table Expressions (CTEs)

CTEs define named temporary result sets using the `WITH` clause. They improve readability by breaking complex queries into logical steps.

```sql
WITH monthly_revenue AS (
    SELECT
        DATE_TRUNC('month', created_at) as month,
        SUM(amount) as revenue
    FROM orders
    WHERE status = 'completed'
    GROUP BY DATE_TRUNC('month', created_at)
),
revenue_growth AS (
    SELECT
        month,
        revenue,
        LAG(revenue) OVER (ORDER BY month) as prev_revenue
    FROM monthly_revenue
)
SELECT
    month,
    revenue,
    ROUND((revenue - prev_revenue) / prev_revenue * 100, 1) as growth_pct
FROM revenue_growth
WHERE prev_revenue IS NOT NULL
ORDER BY month;
```

### Recursive CTEs

Recursive CTEs handle hierarchical or graph-like data structures.

```sql
WITH RECURSIVE org_tree AS (
    -- Base case: top-level managers
    SELECT id, name, manager_id, 1 as depth
    FROM employees
    WHERE manager_id IS NULL
    
    UNION ALL
    
    -- Recursive case: employees under each manager
    SELECT e.id, e.name, e.manager_id, ot.depth + 1
    FROM employees e
    INNER JOIN org_tree ot ON e.manager_id = ot.id
)
SELECT * FROM org_tree ORDER BY depth, name;
```

**Important**: Always include a termination condition or depth limit to prevent infinite recursion.

## Window Functions

Window functions perform calculations across a set of rows related to the current row, without collapsing them into groups. They are one of SQL's most powerful features.

```sql
SELECT
    name,
    department,
    salary,
    RANK() OVER (PARTITION BY department ORDER BY salary DESC) as dept_rank,
    salary - AVG(salary) OVER (PARTITION BY department) as diff_from_avg
FROM employees;
```

The `OVER` clause defines the window. `PARTITION BY` divides rows into groups (like `GROUP BY` but without collapsing). `ORDER BY` within `OVER` defines the ordering for rank-based functions.

### Common Window Functions

- **Ranking**: `ROW_NUMBER()`, `RANK()`, `DENSE_RANK()`, `NTILE(n)`
- **Value access**: `LAG(col, n)`, `LEAD(col, n)`, `FIRST_VALUE(col)`, `LAST_VALUE(col)`
- **Aggregates as windows**: `SUM()`, `AVG()`, `COUNT()`, `MIN()`, `MAX()` all work as window functions

### Frame Specification

You can control exactly which rows fall in the window frame:

```sql
-- Running total
SUM(amount) OVER (ORDER BY date ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)

-- 3-day moving average
AVG(amount) OVER (ORDER BY date ROWS BETWEEN 1 PRECEDING AND 1 FOLLOWING)
```

## Set Operations

Combine results from multiple queries:

- **UNION**: Combines results, removing duplicates.
- **UNION ALL**: Combines results, keeping duplicates (faster).
- **INTERSECT**: Returns rows common to both queries.
- **EXCEPT** (or `MINUS`): Returns rows in the first query but not the second.

```sql
SELECT email FROM customers
UNION
SELECT email FROM newsletter_subscribers;
```

Both queries must have the same number of columns with compatible types.

## Practical Tips

1. **Use explicit JOIN syntax** instead of comma-separated tables in `FROM`. It is clearer and less error-prone.
2. **Always qualify column names** with table aliases when joining multiple tables.
3. **Avoid SELECT ***: List the columns you actually need. This improves clarity, enables covering indexes, and reduces data transfer.
4. **Use CTEs for readability** rather than deeply nested subqueries.
5. **Test with EXPLAIN**: Before deploying a query, examine its execution plan to catch full table scans or missing indexes.
6. **Be careful with NULL**: Remember that `NULL` propagates through most expressions. Use `COALESCE()` to provide defaults.

SQL's declarative nature means you describe *what* data you want, not *how* to retrieve it. The query optimizer decides the execution strategy. Writing clear, well-structured SQL helps both the optimizer and the humans who will maintain your queries.
