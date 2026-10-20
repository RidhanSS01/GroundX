---
domain: databases
topic: schema-migrations
title: "Schema Migrations"
level: intermediate
tags: [schema-migrations, zero-downtime, expand-contract, ddl]
related: [databases/relational-model, databases/connection-pooling, databases/database-monitoring]
references:
  - https://en.wikipedia.org/wiki/Schema_migration
reviewed: false
last_reviewed: null
---

# Schema Migrations

Schema migrations are controlled changes to a database's structure: adding columns, creating tables, modifying constraints, or changing data types. In production systems with continuous deployment, migrations must be carefully planned to avoid downtime, data loss, and application errors. This document covers the principles, patterns, and tools for safe schema evolution.

## Why Migrations Exist

Early in a project, you might create your schema manually. But as the application evolves, schema changes become frequent, and you need:

- **Version control**: Track what changes were made, when, and by whom.
- **Reproducibility**: Apply the same changes to development, staging, and production environments.
- **Rollback capability**: Reverse a change if something goes wrong.
- **Team coordination**: Multiple developers making schema changes without conflicts.

Migration tools maintain a ledger of applied migrations (typically a table like `schema_migrations` or `alembic_version`) so the system knows which changes have already been applied.

## Migration Fundamentals

### Up and Down Migrations

Each migration has an **up** operation (apply the change) and a **down** operation (reverse it).

```python
# Alembic (Python/SQLAlchemy) migration example
def upgrade():
    op.add_column('users', sa.Column('phone', sa.String(20), nullable=True))

def downgrade():
    op.drop_column('users', 'phone')
```

```sql
-- Raw SQL migration (used by tools like Flyway, golang-migrate)
-- V003__add_user_phone.sql (up)
ALTER TABLE users ADD COLUMN phone VARCHAR(20);

-- V003__add_user_phone.down.sql (down)
ALTER TABLE users DROP COLUMN phone;
```

In practice, down migrations become unreliable for destructive changes (dropping columns, changing types). Many teams write down migrations for development convenience but do not rely on them in production, preferring to fix-forward with a new migration.

### Migration Ordering

Migrations are numbered or timestamped to ensure they run in order. Common schemes:
- Sequential: `001_create_users.sql`, `002_add_email.sql`
- Timestamp: `20240315103000_create_users.sql`

Timestamps reduce merge conflicts when multiple developers create migrations simultaneously.

## Online Schema Changes

The critical challenge in production is that schema changes acquire **locks** on the table. A naive `ALTER TABLE` on a large table can lock it for minutes or hours, blocking all reads and writes.

### Lock Levels in PostgreSQL

Different DDL operations require different lock levels:

**AccessExclusiveLock** (most restrictive, blocks everything):
- `ALTER TABLE ... ADD COLUMN ... DEFAULT ...` (before PostgreSQL 11)
- `ALTER TABLE ... ALTER COLUMN ... TYPE ...`
- `ALTER TABLE ... DROP COLUMN`

**ShareRowExclusiveLock** (blocks writes, allows reads):
- `ALTER TABLE ... ADD FOREIGN KEY ...` (without `NOT VALID`)

**ShareUpdateExclusiveLock** (compatible with reads and writes):
- `CREATE INDEX CONCURRENTLY`
- `ALTER TABLE ... VALIDATE CONSTRAINT`

### Safe Operations in PostgreSQL

Some operations are fast and do not block:

- `ADD COLUMN` with no default or with a `DEFAULT` (PostgreSQL 11+, for non-volatile defaults)
- `DROP COLUMN` (marks column as invisible; data is not immediately removed)
- `CREATE INDEX CONCURRENTLY` (builds the index without blocking writes, though it takes longer)
- `ADD CONSTRAINT ... NOT VALID` (adds the constraint without validating existing rows)

### Dangerous Operations

These operations can cause extended locking:

- Adding a column with a volatile default on large tables (pre-PostgreSQL 11)
- Changing a column's data type (requires rewriting the entire table)
- Adding a `NOT NULL` constraint with validation on a large table
- Creating a regular (non-concurrent) index on a large table

## The Expand-Contract Pattern

The expand-contract pattern (also called parallel change) is the gold standard for zero-downtime schema migrations. It ensures backward compatibility at every step.

### Phase 1: Expand

Add the new structure alongside the existing one. Both old and new application versions can work with the schema.

**Example**: Renaming a column from `name` to `full_name`.

```sql
-- Step 1: Add the new column
ALTER TABLE users ADD COLUMN full_name VARCHAR(255);

-- Step 2: Backfill the new column from the old one
UPDATE users SET full_name = name WHERE full_name IS NULL;

-- Step 3: Set up a trigger to keep both columns in sync
CREATE OR REPLACE FUNCTION sync_user_name() RETURNS trigger AS $$
BEGIN
    IF NEW.full_name IS NULL THEN
        NEW.full_name := NEW.name;
    END IF;
    IF NEW.name IS NULL THEN
        NEW.name := NEW.full_name;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_sync_user_name
    BEFORE INSERT OR UPDATE ON users
    FOR EACH ROW EXECUTE FUNCTION sync_user_name();
```

### Phase 2: Migrate

Deploy application code that writes to both columns (or only the new one) and reads from the new column.

### Phase 3: Contract

Once all application versions are using the new column and the old column is no longer referenced:

```sql
-- Step 4: Drop the sync trigger
DROP TRIGGER trg_sync_user_name ON users;
DROP FUNCTION sync_user_name();

-- Step 5: Drop the old column
ALTER TABLE users DROP COLUMN name;
```

This three-phase approach ensures that at no point does any running application version break due to a missing column or incompatible schema.

## Backward-Compatible Migrations

A migration is backward-compatible if the previous application version continues to work after the migration is applied. This is essential for zero-downtime deployments where old and new application versions run simultaneously during a rolling update.

### Rules for Backward Compatibility

**Safe changes** (backward-compatible):
- Adding a new table
- Adding a nullable column (old code ignores it)
- Adding a column with a default value
- Adding an index
- Adding a constraint with `NOT VALID`
- Dropping an unused index

**Unsafe changes** (break backward compatibility):
- Dropping a column that old code reads from
- Renaming a column or table
- Changing a column's data type
- Adding a `NOT NULL` constraint on a column the old code does not populate
- Dropping a table that old code references

Every unsafe change must be decomposed into a sequence of safe changes using the expand-contract pattern.

## Backfilling Data

Large data migrations (backfills) should not be done in a single transaction. A single `UPDATE` statement on millions of rows holds locks, bloats WAL, and can overwhelm replication.

### Batched Backfills

Process rows in small batches with pauses between them:

```python
BATCH_SIZE = 1000
SLEEP_BETWEEN = 0.1  # seconds

while True:
    result = db.execute("""
        UPDATE users
        SET full_name = name
        WHERE full_name IS NULL
        AND id IN (
            SELECT id FROM users
            WHERE full_name IS NULL
            ORDER BY id
            LIMIT %s
        )
        RETURNING id
    """, [BATCH_SIZE])
    
    if result.rowcount == 0:
        break  # done
    
    time.sleep(SLEEP_BETWEEN)
```

Batched backfills:
- Limit lock duration per batch.
- Allow replication to keep up.
- Can be paused and resumed without losing progress.
- Reduce WAL pressure by spreading writes over time.

## Zero-Downtime Deployment Sequence

A typical zero-downtime deployment follows this sequence:

1. **Run forward-compatible migration**: Add new columns, tables, or indexes. Existing application code continues to work.
2. **Deploy new application code**: The new code uses the new schema elements while remaining compatible with the old schema.
3. **Run data backfill**: Populate new columns with data derived from existing columns.
4. **Run cleanup migration**: Drop old columns, add constraints, remove temporary triggers.

Steps 1 and 2 can sometimes be combined. Step 4 should happen only after all application instances are running the new code.

## Migration Tools

### Alembic (Python/SQLAlchemy)

Alembic generates migrations from SQLAlchemy model changes and supports auto-generation, branching, and merging of migration histories.

```bash
# Generate a migration from model changes
alembic revision --autogenerate -m "add phone column"

# Apply pending migrations
alembic upgrade head

# Rollback one migration
alembic downgrade -1
```

### Flyway (Java/JVM)

Flyway uses SQL files with a naming convention (`V1__description.sql`) and tracks applied migrations in a `flyway_schema_history` table.

### golang-migrate

A Go-based tool that works with raw SQL files. Supports up/down migrations and multiple database drivers.

### Rails ActiveRecord Migrations

Ruby on Rails pioneered the modern migration pattern. Migrations are Ruby classes with `up` and `down` methods (or a single `change` method for reversible operations).

### pg_troll / reshape / pgroll

Newer tools specifically designed for zero-downtime PostgreSQL migrations. They automate the expand-contract pattern by creating views that abstract the schema transition.

## Common Pitfalls

### Running Migrations in a Transaction with DDL

Some DDL statements cannot be rolled back (MySQL DDL is not transactional). In PostgreSQL, DDL is transactional, but long-running DDL in a transaction holds locks for the entire transaction duration. Keep migration transactions short.

### Not Testing Migrations on Production-Scale Data

A migration that runs in milliseconds on a development database with 100 rows may lock a production table with 100 million rows for minutes. Always test migrations against a realistic data volume, ideally a copy of production data.

### Forgetting About Running Queries

An `ALTER TABLE` waits for all existing transactions on that table to complete before acquiring its lock. A long-running analytical query can delay the migration, and the migration's lock request can queue up behind it, blocking all new queries. Set a `lock_timeout` to fail fast:

```sql
SET lock_timeout = '5s';
ALTER TABLE users ADD COLUMN phone VARCHAR(20);
```

### Coupling Migration and Deployment

Avoid running migrations as part of application startup. If the migration fails or takes too long, it blocks all instances from starting. Run migrations as a separate step in your deployment pipeline.

Schema migrations are a discipline, not just a tool. The tools automate version tracking and execution, but the safety of your migrations depends on understanding locking behavior, backward compatibility, and the expand-contract pattern.
