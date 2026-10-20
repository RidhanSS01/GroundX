---
domain: databases
topic: relational-model
title: "Relational Model Fundamentals"
level: intermediate
tags: [relational-model, normalization, keys, schema-design]
related: [databases/sql-fundamentals, databases/indexing, databases/schema-migrations]
references:
  - https://en.wikipedia.org/wiki/Relational_model
  - https://en.wikipedia.org/wiki/Database_normalization
reviewed: false
last_reviewed: null
---

# Relational Model Fundamentals

The relational model, introduced by Edgar Codd in 1970, remains the dominant paradigm for structured data storage. It organizes data into relations (tables), where each relation consists of tuples (rows) and attributes (columns). Understanding the relational model deeply is essential for designing databases that are correct, efficient, and maintainable.

## Tables, Rows, and Columns

A **table** (or relation) represents an entity type or a relationship between entities. Each table has a fixed schema that defines its columns and their data types.

A **row** (or tuple) is a single record in a table. Every row in a table conforms to the same schema, and no two rows should be identical (enforced by a primary key).

A **column** (or attribute) defines a single piece of data stored for each row. Each column has a name, a data type (e.g., `INTEGER`, `VARCHAR`, `TIMESTAMP`), and optionally constraints like `NOT NULL` or `UNIQUE`.

```sql
CREATE TABLE students (
    student_id  SERIAL PRIMARY KEY,
    name        VARCHAR(100) NOT NULL,
    email       VARCHAR(255) UNIQUE NOT NULL,
    enrolled_at TIMESTAMP DEFAULT NOW()
);
```

The schema above captures the invariants of our data: every student has an ID, a name, and a unique email. The database enforces these rules for us rather than relying on application logic.

## Primary Keys

A **primary key** uniquely identifies each row in a table. It must be unique and non-null. There are two common strategies for choosing primary keys:

**Natural keys** use data that already exists in the domain, such as an email address or a social security number. They are meaningful but can be problematic if the "unique" value changes (people change emails) or if uniqueness assumptions turn out to be wrong.

**Surrogate keys** are system-generated identifiers with no business meaning, typically auto-incrementing integers or UUIDs. They are stable, compact, and never need to change.

In practice, surrogate keys are the safer default. Natural keys work well when the domain genuinely guarantees uniqueness and immutability, such as ISO country codes.

## Foreign Keys and Relationships

A **foreign key** is a column (or set of columns) in one table that references the primary key of another table. Foreign keys enforce **referential integrity**, meaning you cannot insert a row that references a non-existent parent.

```sql
CREATE TABLE enrollments (
    enrollment_id SERIAL PRIMARY KEY,
    student_id    INTEGER NOT NULL REFERENCES students(student_id),
    course_id     INTEGER NOT NULL REFERENCES courses(course_id),
    grade         CHAR(2),
    UNIQUE(student_id, course_id)
);
```

The three fundamental relationship types are:

- **One-to-many**: A student has many enrollments; each enrollment belongs to one student. This is modeled with a foreign key on the "many" side.
- **Many-to-many**: Students and courses have a many-to-many relationship, modeled through a junction table (like `enrollments` above).
- **One-to-one**: Used when you need to split a table for access control or performance reasons. One side holds a foreign key with a `UNIQUE` constraint.

Foreign keys also define **cascade behavior**: what happens when a referenced row is deleted or updated. Options include `CASCADE` (delete the child too), `SET NULL`, `SET DEFAULT`, and `RESTRICT` (prevent the operation).

## Normalization

Normalization is the process of structuring tables to reduce redundancy and prevent update anomalies. The goal is to ensure each fact is stored exactly once.

### First Normal Form (1NF)

A table is in 1NF if:
- Each column contains atomic (indivisible) values
- There are no repeating groups or arrays within a single column
- Each row is unique (has a primary key)

**Violation example**: Storing multiple phone numbers in a single column as `"555-1234, 555-5678"`. This makes querying individual phone numbers difficult and prevents proper indexing.

**Fix**: Create a separate `phone_numbers` table with a foreign key back to the person.

### Second Normal Form (2NF)

A table is in 2NF if it is in 1NF and every non-key column depends on the **entire** primary key, not just part of it. This matters when the primary key is composite.

**Violation example**: In a table `(student_id, course_id, student_name, grade)`, the `student_name` depends only on `student_id`, not on the full composite key `(student_id, course_id)`.

**Fix**: Move `student_name` to the `students` table, keeping only `(student_id, course_id, grade)` in the enrollments table.

### Third Normal Form (3NF)

A table is in 3NF if it is in 2NF and no non-key column depends on another non-key column (no transitive dependencies).

**Violation example**: In a table `(student_id, department_id, department_name)`, the `department_name` depends on `department_id`, which is not the primary key.

**Fix**: Move `department_name` to a `departments` table and reference it via `department_id`.

### Beyond 3NF

**Boyce-Codd Normal Form (BCNF)** is a stricter version of 3NF that handles edge cases with overlapping candidate keys. In practice, if your tables are in 3NF, they are usually in BCNF as well.

Higher normal forms (4NF, 5NF) address multi-valued dependencies and join dependencies. They are rarely needed in application development but become relevant in data warehousing and complex analytical schemas.

## Denormalization Trade-offs

While normalization eliminates redundancy, it introduces more joins. In read-heavy workloads, these joins can become performance bottlenecks. **Denormalization** deliberately introduces redundancy to improve read performance.

### Common Denormalization Techniques

**Precomputed columns**: Store a `total_orders` count directly on the `customers` table rather than counting from the `orders` table each time.

```sql
-- Normalized: requires a JOIN + COUNT on every read
SELECT c.name, COUNT(o.id) as total_orders
FROM customers c LEFT JOIN orders o ON c.id = o.customer_id
GROUP BY c.id;

-- Denormalized: direct read, but must be kept in sync
SELECT name, total_orders FROM customers WHERE id = 42;
```

**Materialized views**: A database-managed denormalized snapshot that can be refreshed periodically.

**Embedding related data**: Instead of joining to a `countries` table to get a country name, store the country name directly on the `addresses` table.

### When to Denormalize

Denormalize only when you have evidence (from query profiling) that joins are a real bottleneck. The costs of denormalization are significant:

- **Update anomalies**: When the source data changes, all denormalized copies must be updated.
- **Storage overhead**: Redundant data consumes more disk space and memory.
- **Complexity**: Application logic must maintain consistency across redundant copies.

A practical guideline: start normalized, measure performance, and denormalize surgically where needed. Never denormalize speculatively.

## Constraints and Data Integrity

The relational model provides several mechanisms to enforce data correctness at the database level:

- **NOT NULL**: Prevents missing values in critical columns.
- **UNIQUE**: Ensures no duplicates for a column or combination of columns.
- **CHECK**: Validates values against a condition (e.g., `CHECK (age >= 0)`).
- **FOREIGN KEY**: Ensures references point to existing rows.
- **DEFAULT**: Provides a fallback value when none is specified.

Relying on database constraints rather than application-level validation is a key principle. Constraints are enforced regardless of which application or script modifies the data, providing a consistent safety net.

## Entity-Relationship Modeling

Before creating tables, it is helpful to model the domain using an Entity-Relationship (ER) diagram. The process involves:

1. **Identify entities**: The nouns in your domain (Student, Course, Instructor).
2. **Identify relationships**: How entities relate (a Student enrolls in a Course).
3. **Determine cardinality**: Is the relationship one-to-one, one-to-many, or many-to-many?
4. **Define attributes**: What data does each entity hold?
5. **Translate to tables**: Entities become tables, relationships become foreign keys or junction tables.

This systematic approach helps avoid ad-hoc schema designs that lead to inconsistencies and expensive migrations later.

## Practical Design Guidelines

1. **Always define a primary key**, preferably a surrogate key.
2. **Use foreign keys** to enforce relationships. Do not rely on application logic alone.
3. **Start in 3NF** and denormalize only with measured evidence.
4. **Choose appropriate data types**: Use `INTEGER` for IDs, `TIMESTAMP WITH TIME ZONE` for times, `NUMERIC` for money, and `TEXT` or `VARCHAR` for strings.
5. **Name tables and columns consistently**: Use `snake_case`, plural table names, and descriptive column names.
6. **Document your schema**: Maintain an up-to-date ER diagram alongside your migration files.

The relational model has endured for over fifty years because its mathematical foundation (relational algebra) provides a rigorous way to reason about data. Understanding these fundamentals is not just academic; it directly impacts the reliability, performance, and maintainability of every application backed by a relational database.
