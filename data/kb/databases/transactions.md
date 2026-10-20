---
domain: databases
topic: transactions
title: "Transactions and Isolation Levels"
level: intermediate
tags: [transactions, acid, isolation-levels, mvcc, concurrency]
related: [databases/relational-model, databases/query-optimization, databases/replication]
references:
  - https://en.wikipedia.org/wiki/ACID
  - https://en.wikipedia.org/wiki/Isolation_(database_systems)
reviewed: false
last_reviewed: null
---

# Transactions and Isolation Levels

A transaction is a sequence of database operations that are treated as a single logical unit. Either all operations succeed (commit) or none of them take effect (rollback). Transactions are the foundation of data integrity in relational databases, and understanding their guarantees and limitations is essential for building correct concurrent applications.

## ACID Properties

The ACID acronym describes the four guarantees that transactions provide:

### Atomicity

A transaction is all-or-nothing. If any operation within a transaction fails, all preceding operations in that transaction are rolled back, leaving the database unchanged.

```sql
BEGIN;
UPDATE accounts SET balance = balance - 100 WHERE id = 1;
UPDATE accounts SET balance = balance + 100 WHERE id = 2;
-- If the second UPDATE fails, the first is rolled back
COMMIT;
```

Without atomicity, a crash between the two updates could leave money deducted from one account but never credited to the other.

### Consistency

A transaction brings the database from one valid state to another. All constraints (primary keys, foreign keys, check constraints, unique constraints) must be satisfied after the transaction completes. If a transaction would violate any constraint, it is rolled back.

Note that "consistency" here refers to database-level invariants, not application-level business rules. Enforcing business rules is the application's responsibility, though check constraints and triggers can help.

### Isolation

Concurrent transactions behave as if they were executed one after another (serially), even though the database actually interleaves their operations for performance. The level of isolation is configurable, with stronger isolation providing more correctness guarantees but potentially less concurrency.

### Durability

Once a transaction is committed, its effects are permanent, even if the system crashes immediately afterward. Databases achieve this by writing to a write-ahead log (WAL) before acknowledging the commit. On recovery after a crash, the WAL is replayed to restore committed transactions.

## Concurrency Anomalies

When multiple transactions run concurrently without full isolation, several anomalies can occur:

### Dirty Read

A transaction reads data that another transaction has written but not yet committed. If the writing transaction rolls back, the reading transaction has acted on data that never existed.

```
T1: UPDATE users SET balance = 500 WHERE id = 1;  (not committed yet)
T2: SELECT balance FROM users WHERE id = 1;        → reads 500 (dirty)
T1: ROLLBACK;                                       → balance is back to original
T2 has now made decisions based on a phantom value.
```

### Non-Repeatable Read

A transaction reads the same row twice and gets different values because another transaction modified and committed the row between the two reads.

```
T1: SELECT balance FROM users WHERE id = 1;   → 1000
T2: UPDATE users SET balance = 500 WHERE id = 1; COMMIT;
T1: SELECT balance FROM users WHERE id = 1;   → 500 (different!)
```

### Phantom Read

A transaction executes the same range query twice and gets different sets of rows because another transaction inserted or deleted rows in that range.

```
T1: SELECT COUNT(*) FROM orders WHERE status = 'pending';  → 5
T2: INSERT INTO orders (status) VALUES ('pending'); COMMIT;
T1: SELECT COUNT(*) FROM orders WHERE status = 'pending';  → 6 (phantom!)
```

### Write Skew

Two transactions each read the same data, make decisions based on what they read, and then write, but the combined result violates an invariant that neither transaction violated individually.

```
-- Invariant: at least one doctor must be on call
-- Currently: Alice and Bob are both on call

T1: SELECT COUNT(*) FROM on_call WHERE shift = 'night';  → 2 (safe to remove one)
T2: SELECT COUNT(*) FROM on_call WHERE shift = 'night';  → 2 (safe to remove one)
T1: DELETE FROM on_call WHERE doctor = 'Alice' AND shift = 'night'; COMMIT;
T2: DELETE FROM on_call WHERE doctor = 'Bob' AND shift = 'night'; COMMIT;
-- Result: nobody is on call! Invariant violated.
```

Write skew is insidious because each transaction is locally valid. Only at the serializable isolation level is this anomaly prevented.

## Isolation Levels

SQL defines four isolation levels, each preventing progressively more anomalies:

### Read Uncommitted

The weakest level. Transactions can see uncommitted changes from other transactions (dirty reads). This level is rarely used in practice because dirty reads can lead to fundamentally incorrect application behavior.

### Read Committed

Each query within a transaction sees only data that was committed before **that query** started. Dirty reads are prevented, but non-repeatable reads and phantom reads are possible.

This is the **default isolation level in PostgreSQL** and many other databases. It is a reasonable default for most applications.

```sql
SET TRANSACTION ISOLATION LEVEL READ COMMITTED;
```

### Repeatable Read

The transaction sees a consistent snapshot of the database as of the **transaction's start time**. Dirty reads and non-repeatable reads are prevented. In PostgreSQL's implementation (which uses MVCC), phantom reads are also prevented at this level, though the SQL standard only requires prevention of non-repeatable reads.

However, write skew is still possible.

### Serializable

The strongest level. Transactions behave as if they were executed one at a time, in some serial order. All anomalies are prevented, including write skew and phantom reads.

```sql
SET TRANSACTION ISOLATION LEVEL SERIALIZABLE;
```

The cost of serializable isolation is that some transactions may need to be retried. The database detects conflicts and aborts one of the conflicting transactions with a serialization failure. The application must be prepared to catch this error and retry the transaction.

| Isolation Level  | Dirty Read | Non-Repeatable Read | Phantom Read | Write Skew |
|-----------------|------------|-------------------|--------------|------------|
| Read Uncommitted | Possible   | Possible           | Possible     | Possible   |
| Read Committed   | Prevented  | Possible           | Possible     | Possible   |
| Repeatable Read  | Prevented  | Prevented          | Possible*    | Possible   |
| Serializable     | Prevented  | Prevented          | Prevented    | Prevented  |

*PostgreSQL's Repeatable Read prevents phantoms via MVCC snapshots, going beyond the SQL standard.

## Multi-Version Concurrency Control (MVCC)

Most modern databases (PostgreSQL, MySQL/InnoDB, Oracle) use MVCC to implement isolation without heavy locking. The key idea: instead of locking rows that are being read, the database keeps multiple versions of each row.

### How MVCC Works

When a transaction updates a row, the database does not overwrite the old version. Instead, it creates a new version and marks the old version with the transaction ID that superseded it. Each version carries:

- **xmin**: The transaction ID that created this version.
- **xmax**: The transaction ID that deleted or replaced this version (0 if still current).

When a transaction reads a row, it checks whether the version is visible based on a **snapshot**: a record of which transactions were committed at the time the snapshot was taken.

### Benefits of MVCC

- **Readers do not block writers**, and writers do not block readers. This is a massive concurrency improvement over lock-based approaches.
- Read queries always see a consistent snapshot without acquiring locks.
- Only write-write conflicts require blocking (two transactions trying to update the same row).

### MVCC Costs

- **Storage overhead**: Old row versions accumulate and must be cleaned up.
- **Vacuum/Garbage collection**: PostgreSQL requires `VACUUM` to reclaim space from dead row versions. Autovacuum handles this automatically but must be properly tuned.
- **Long-running transactions** prevent cleanup of old versions, potentially causing table bloat.

## Practical Transaction Patterns

### Keep Transactions Short

Long-running transactions hold locks, prevent MVCC cleanup, and increase the chance of conflicts. Do expensive computation outside the transaction and keep only the database operations inside.

```python
# Good: compute outside, transact briefly
result = expensive_computation(data)
with db.transaction():
    db.execute("UPDATE results SET value = %s WHERE id = %s", [result, id])

# Bad: computation inside the transaction
with db.transaction():
    result = expensive_computation(data)  # holds transaction open
    db.execute("UPDATE results SET value = %s WHERE id = %s", [result, id])
```

### Retry on Serialization Failure

When using Repeatable Read or Serializable isolation, be prepared for the database to abort your transaction due to conflicts.

```python
MAX_RETRIES = 3

for attempt in range(MAX_RETRIES):
    try:
        with db.transaction(isolation='serializable'):
            # ... your operations ...
            pass
        break  # success
    except SerializationError:
        if attempt == MAX_RETRIES - 1:
            raise
        continue  # retry
```

### Use Explicit Locking When Needed

Sometimes MVCC is not sufficient and you need explicit locks. `SELECT ... FOR UPDATE` locks the selected rows against concurrent modification.

```sql
BEGIN;
SELECT balance FROM accounts WHERE id = 1 FOR UPDATE;
-- The row is now locked; other transactions trying to update it will wait
UPDATE accounts SET balance = balance - 100 WHERE id = 1;
COMMIT;
```

Use `FOR UPDATE SKIP LOCKED` for work-queue patterns where you want to process different rows in parallel:

```sql
SELECT id, payload FROM jobs
WHERE status = 'pending'
ORDER BY created_at
LIMIT 1
FOR UPDATE SKIP LOCKED;
```

### Savepoints

Savepoints allow partial rollback within a transaction.

```sql
BEGIN;
INSERT INTO orders (customer_id, total) VALUES (1, 100);
SAVEPOINT before_items;
INSERT INTO order_items (order_id, product_id) VALUES (1, 999);  -- might fail
-- If it fails:
ROLLBACK TO SAVEPOINT before_items;
-- The order INSERT is preserved; only the item INSERT is rolled back
COMMIT;
```

## Common Pitfalls

1. **Assuming transactions are free**: Each transaction consumes resources. Do not wrap every single query in its own explicit transaction if autocommit suffices.
2. **Holding transactions across user input**: Never leave a transaction open while waiting for a user to fill out a form. This holds locks for an unpredictable duration.
3. **Ignoring deadlocks**: When two transactions lock resources in different orders, a deadlock occurs. The database will detect it and kill one transaction. Access resources in a consistent order to minimize deadlocks.
4. **Not understanding your isolation level**: Many bugs come from assuming stronger isolation than the database provides. Know your default level and choose stronger isolation when correctness requires it.
5. **Forgetting retry logic**: Any transaction can fail. Design your application to retry failed transactions gracefully.
