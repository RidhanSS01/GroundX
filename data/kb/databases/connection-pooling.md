---
domain: databases
topic: connection-pooling
title: "Database Connection Pooling"
level: intermediate
tags: [connection-pooling, performance, pgbouncer, hikaricp]
related: [databases/database-monitoring, databases/query-optimization, databases/transactions]
references:
  - https://en.wikipedia.org/wiki/Connection_pool
reviewed: false
last_reviewed: null
---

# Database Connection Pooling

Every database query requires a connection between the application and the database server. Creating a new connection for each query is expensive: it involves TCP handshake, TLS negotiation (if encrypted), authentication, and server-side memory allocation. Connection pooling solves this by maintaining a set of reusable connections, dramatically reducing overhead and improving both latency and throughput.

## Why Pooling Matters

### The Cost of New Connections

Creating a new PostgreSQL connection typically takes 50-100ms, involving:

1. **TCP handshake** (1 round trip)
2. **TLS handshake** (1-2 additional round trips if using SSL)
3. **Authentication** (password verification, potentially LDAP/SCRAM)
4. **Backend process creation**: PostgreSQL forks a new process for each connection, consuming approximately 5-10 MB of memory per connection.

For a web application handling 1000 requests per second, creating a new connection per request would mean 1000 connection setups per second, wasting 50-100 seconds of cumulative latency and consuming gigabytes of memory on the database server.

### Connection Limits

Database servers have finite connection limits. PostgreSQL's default `max_connections` is 100. Even when increased, each connection consumes memory and OS resources. A common production setting is 200-500 connections, but many applications would naively open thousands without pooling.

### What Pooling Provides

A connection pool pre-creates a set of connections and hands them out to application threads as needed. When a thread finishes its query, it returns the connection to the pool rather than closing it. Benefits:

- **Reduced latency**: No per-request connection setup overhead.
- **Bounded resource usage**: The pool size limits total connections, preventing resource exhaustion on the database server.
- **Connection reuse**: The same connection serves thousands of queries across its lifetime.

## Pool Architecture

### Internal (Application-Level) Pools

The pool runs inside the application process. Most database drivers and ORMs provide built-in pooling.

```python
# SQLAlchemy pool configuration
from sqlalchemy import create_engine

engine = create_engine(
    "postgresql://user:pass@host/db",
    pool_size=20,           # maintained connections
    max_overflow=10,        # additional connections under load
    pool_timeout=30,        # seconds to wait for a connection
    pool_recycle=1800,      # recycle connections after 30 minutes
    pool_pre_ping=True,     # verify connection health before use
)
```

```java
// HikariCP configuration (Java)
HikariConfig config = new HikariConfig();
config.setJdbcUrl("jdbc:postgresql://host/db");
config.setMaximumPoolSize(20);
config.setMinimumIdle(5);
config.setIdleTimeout(300000);       // 5 minutes
config.setConnectionTimeout(30000);  // 30 seconds
config.setMaxLifetime(1800000);      // 30 minutes
```

### External (Proxy-Level) Pools

A dedicated proxy sits between applications and the database, managing connections centrally. This is essential in environments with many application instances (serverless, microservices).

**PgBouncer** (PostgreSQL) and **ProxySQL** (MySQL) are the most common external poolers.

## PgBouncer

PgBouncer is a lightweight connection pooler for PostgreSQL. It accepts connections from applications and multiplexes them onto a smaller set of actual database connections.

### Pool Modes

PgBouncer offers three pooling modes, each with different granularity:

**Session pooling**: A server connection is assigned to a client for the entire duration of its connection. This is the safest mode (supports all PostgreSQL features) but provides the least connection sharing.

**Transaction pooling**: A server connection is assigned to a client only for the duration of a transaction. Between transactions, the connection is returned to the pool. This provides much better connection sharing but has restrictions: session-level features like prepared statements, `SET` commands, `LISTEN/NOTIFY`, and advisory locks do not work across transactions because different transactions may use different server connections.

**Statement pooling**: A server connection is assigned for each individual statement. This provides maximum sharing but disables multi-statement transactions. Rarely used in practice.

**Transaction pooling is the most common production mode**. It provides a good balance between sharing efficiency and PostgreSQL feature support.

### Configuration Example

```ini
[databases]
mydb = host=db-primary.internal port=5432 dbname=mydb

[pgbouncer]
listen_port = 6432
listen_addr = 0.0.0.0
auth_type = scram-sha-256
auth_file = /etc/pgbouncer/userlist.txt

pool_mode = transaction
max_client_conn = 1000       ; accept up to 1000 client connections
default_pool_size = 25       ; maintain 25 server connections per user/db pair
min_pool_size = 5            ; keep at least 5 connections warm
reserve_pool_size = 5        ; extra connections for burst handling
reserve_pool_timeout = 3     ; seconds before using reserve pool

server_lifetime = 3600       ; close server connections after 1 hour
server_idle_timeout = 600    ; close idle server connections after 10 minutes
client_idle_timeout = 0      ; never close idle client connections (let app manage)
```

## HikariCP

HikariCP is the standard connection pool for Java applications. It is known for its performance and correctness. Spring Boot uses HikariCP by default.

### Key Configuration Parameters

- **maximumPoolSize**: The maximum number of connections in the pool (active + idle). This is the most important setting.
- **minimumIdle**: The minimum number of idle connections maintained. Setting this equal to `maximumPoolSize` creates a fixed-size pool, which HikariCP's author recommends.
- **connectionTimeout**: How long a thread waits for a connection from the pool before throwing an exception. Default: 30 seconds.
- **idleTimeout**: How long a connection can sit idle before being retired. Only applies when `minimumIdle` is less than `maximumPoolSize`.
- **maxLifetime**: The maximum lifetime of a connection. Should be set slightly shorter than the database's connection timeout to avoid using a connection that the server has already closed.

## Pool Sizing

Sizing a connection pool correctly is critical. Too few connections and requests queue up; too many and the database is overwhelmed.

### The Formula

A widely cited guideline from PostgreSQL performance expert **Brian Lum** and HikariCP's documentation:

```
pool_size = ((core_count * 2) + effective_spindle_count)
```

Where:
- `core_count` is the number of CPU cores on the database server.
- `effective_spindle_count` is the number of disk spindles handling I/O (for SSDs, use 1).

For a database server with 8 cores and SSD storage: `pool_size = (8 * 2) + 1 = 17`.

This seems surprisingly small, but a small number of connections used efficiently outperforms a large number of connections competing for resources. Each additional connection adds context-switching overhead, lock contention, and cache pressure on the database server.

### Multiple Application Instances

With N application instances, total connections = N * pool_size_per_instance. If you have 10 application instances each with a pool size of 20, that is 200 database connections. This is where external poolers like PgBouncer become essential: each application connects to PgBouncer with its own pool, and PgBouncer funnels all of them into a much smaller set of actual database connections.

```
10 app instances * 20 connections each = 200 PgBouncer connections
PgBouncer → 25 actual PostgreSQL connections
```

## Connection Lifecycle

A healthy connection goes through these stages:

1. **Creation**: The pool creates a new connection when needed (up to the maximum).
2. **Validation**: Before handing out a connection, the pool checks if it is alive (`pool_pre_ping` in SQLAlchemy, connection test query in HikariCP).
3. **Checkout**: An application thread borrows the connection.
4. **Use**: The thread executes queries within or outside a transaction.
5. **Return**: The thread returns the connection to the pool. Any open transaction should be committed or rolled back.
6. **Idle**: The connection sits in the pool waiting for the next checkout.
7. **Retirement**: After reaching `maxLifetime` or being idle beyond `idleTimeout`, the connection is closed and replaced.

## Common Misconfigurations

### Pool Size Too Large

Setting `maximumPoolSize = 200` on every application instance is a classic mistake. It overwhelms the database with hundreds or thousands of connections, causing:
- Memory exhaustion on the database server.
- Excessive context switching between backend processes.
- Lock contention that degrades throughput for everyone.

### No Connection Validation

Without health checks, the pool may hand out stale connections (broken by network issues, server restarts, or firewall timeouts). Enable `pool_pre_ping`, connection test queries, or keepalive settings.

### Leaking Connections

Failing to return connections to the pool (e.g., not closing them in a `finally` block or not using context managers) causes the pool to be exhausted. The application hangs waiting for connections that will never be returned.

```python
# BAD: connection leak on exception
conn = pool.getconn()
result = conn.execute("SELECT ...")  # if this raises, conn is never returned

# GOOD: always return the connection
with pool.connection() as conn:
    result = conn.execute("SELECT ...")
# connection is automatically returned even if an exception occurs
```

### Wrong Pool Mode in PgBouncer

Using transaction pooling with applications that rely on prepared statements, session variables, or temporary tables causes mysterious failures. Audit your application's PostgreSQL feature usage before choosing a PgBouncer mode.

### No Timeout on Connection Checkout

Without a checkout timeout, threads can wait indefinitely for a connection, making the entire application unresponsive. Always set `connectionTimeout` (HikariCP) or `pool_timeout` (SQLAlchemy) to a reasonable value (10-30 seconds).

## Monitoring Pool Health

Key metrics to track:

- **Active connections**: How many connections are currently in use. Consistently near the maximum indicates the pool is undersized or connections are being held too long.
- **Idle connections**: How many are waiting. Zero idle connections during peak means the pool is fully utilized.
- **Wait time**: How long threads wait for a connection. Increasing wait times signal pool exhaustion.
- **Connection creation rate**: Frequent creation and destruction indicates the pool is not effectively reusing connections.
- **Timeout count**: The number of times threads failed to get a connection within the timeout period.

HikariCP exposes these via JMX and Micrometer. PgBouncer exposes them through its `SHOW STATS` and `SHOW POOLS` admin commands.

Connection pooling is one of those infrastructure concerns that is invisible when done right and catastrophic when done wrong. Take the time to size your pools correctly, validate connections, and monitor pool health in production.
