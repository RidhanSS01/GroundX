---
domain: databases
topic: database-monitoring
title: "Database Monitoring"
level: intermediate
tags: [monitoring, performance, observability, pg-stat-statements, alerting]
related: [databases/query-optimization, databases/connection-pooling, databases/replication]
references:
  - https://en.wikipedia.org/wiki/Database_monitoring
reviewed: false
last_reviewed: null
---

# Database Monitoring

A database that is not monitored is a database waiting to surprise you. Monitoring provides visibility into performance, capacity, and correctness, enabling you to detect problems before they become outages. This document covers the key metrics to track, the tools to collect them, and the alerting thresholds that distinguish normal operation from impending trouble.

## Why Database Monitoring Matters

Databases degrade gradually. Queries slow down as tables grow. Connections accumulate as traffic increases. Replication falls behind as write volume spikes. Without monitoring, these issues are invisible until they cross a threshold and cause visible failures: timeouts, errors, or outages.

Effective monitoring provides:
- **Early warning**: Detect degradation before users notice.
- **Root cause analysis**: When something breaks, metrics tell you why.
- **Capacity planning**: Understand growth trends to provision resources proactively.
- **Performance optimization**: Identify the slowest queries and most expensive operations.

## Key Metrics

### Queries Per Second (QPS)

QPS measures the throughput of your database. Track it broken down by:
- **Read vs. write**: Separate SELECT throughput from INSERT/UPDATE/DELETE.
- **Per table or per query**: Identify which queries dominate the workload.

A sudden drop in QPS may indicate connection exhaustion or lock contention. A sudden spike may indicate a runaway batch job or a traffic surge.

In PostgreSQL, `pg_stat_database` tracks transaction and query counts:

```sql
SELECT datname,
       xact_commit + xact_rollback AS total_transactions,
       tup_returned AS rows_returned,
       tup_fetched AS rows_fetched,
       tup_inserted, tup_updated, tup_deleted
FROM pg_stat_database
WHERE datname = 'mydb';
```

### Query Latency

Average latency hides problems. A database averaging 5ms per query may have a p99 of 500ms, meaning 1% of users experience half-second delays. Track latency at multiple percentiles:

- **p50 (median)**: Typical user experience.
- **p95**: Most users' worst experience.
- **p99**: The long tail that affects your most unlucky users.
- **p999**: Extreme outliers; useful for SLA compliance.

Use `pg_stat_statements` (discussed below) to track per-query latency, or application-level instrumentation (OpenTelemetry, Datadog APM) for end-to-end measurements.

### Connection Count

Track the number of active, idle, and waiting connections:

```sql
SELECT state, COUNT(*)
FROM pg_stat_activity
GROUP BY state;
```

States to monitor:
- **active**: Currently executing a query.
- **idle**: Connected but not doing anything. Too many idle connections waste server resources.
- **idle in transaction**: A connection that started a transaction but has not committed or rolled back. This is particularly dangerous because it holds locks and prevents MVCC cleanup.
- **waiting**: Blocked on a lock held by another connection.

**Alert thresholds**:
- Total connections approaching `max_connections` (e.g., > 80%).
- More than a handful of `idle in transaction` connections lasting more than 60 seconds.
- Any long-lived `waiting` connections.

### Replication Lag

For replicated databases, replication lag measures how far behind followers are from the leader. In PostgreSQL:

```sql
-- On the primary
SELECT client_addr,
       state,
       pg_wal_lsn_diff(sent_lsn, replay_lsn) AS replay_lag_bytes,
       reply_time
FROM pg_stat_replication;
```

```sql
-- On a replica (PostgreSQL 10+)
SELECT EXTRACT(EPOCH FROM (now() - pg_last_xact_replay_timestamp())) AS lag_seconds;
```

**Alert thresholds**:
- Lag > 1 second: Warning for most applications.
- Lag > 30 seconds: Critical if you route reads to replicas.
- Lag growing steadily: The replica cannot keep up with write volume.

### Disk I/O and Cache Hit Ratio

A healthy database serves most reads from the shared buffer cache rather than disk. Track the cache hit ratio:

```sql
SELECT
    sum(heap_blks_hit) / (sum(heap_blks_hit) + sum(heap_blks_read)) AS cache_hit_ratio
FROM pg_statio_user_tables;
```

A cache hit ratio below 99% for OLTP workloads suggests either:
- `shared_buffers` is too small.
- The working set does not fit in memory.
- Queries are performing sequential scans on large tables (missing indexes).

Also monitor disk I/O wait times. If the database is I/O-bound, adding more connections will not help; you need faster storage or better indexes.

### Table and Index Bloat

In PostgreSQL, dead rows from updates and deletes are not immediately reclaimed. `VACUUM` cleans them up, but if autovacuum falls behind, tables and indexes grow much larger than their live data, degrading performance.

```sql
-- Estimate table bloat using pgstattuple
SELECT schemaname, relname,
       n_live_tup, n_dead_tup,
       ROUND(n_dead_tup::numeric / NULLIF(n_live_tup, 0) * 100, 1) AS dead_pct
FROM pg_stat_user_tables
ORDER BY n_dead_tup DESC
LIMIT 20;
```

**Alert thresholds**:
- Dead tuple ratio > 20%: Autovacuum may be falling behind.
- Table size growing while row count is stable: Bloat is accumulating.

### Lock Waits

Long-held or frequently waited-on locks indicate contention:

```sql
SELECT blocked.pid AS blocked_pid,
       blocked_activity.query AS blocked_query,
       blocking.pid AS blocking_pid,
       blocking_activity.query AS blocking_query,
       blocked.locktype
FROM pg_locks blocked
JOIN pg_stat_activity blocked_activity ON blocked.pid = blocked_activity.pid
JOIN pg_locks blocking ON blocked.locktype = blocking.locktype
    AND blocked.database IS NOT DISTINCT FROM blocking.database
    AND blocked.relation IS NOT DISTINCT FROM blocking.relation
    AND blocked.page IS NOT DISTINCT FROM blocking.page
    AND blocked.tuple IS NOT DISTINCT FROM blocking.tuple
    AND blocked.transactionid IS NOT DISTINCT FROM blocking.transactionid
    AND blocked.pid != blocking.pid
JOIN pg_stat_activity blocking_activity ON blocking.pid = blocking_activity.pid
WHERE NOT blocked.granted;
```

## Slow Query Logs

Slow query logging captures queries that exceed a time threshold, providing a targeted view of performance problems.

### PostgreSQL Configuration

```
# postgresql.conf
log_min_duration_statement = 500   # log queries taking > 500ms
log_statement = 'none'              # don't log all queries (too noisy)
log_lock_waits = on                 # log when queries wait for locks > deadlock_timeout
log_temp_files = 0                  # log any temp file usage (spilled sorts/hashes)
```

The slow query log is your first tool for identifying optimization targets. Review it regularly to find:
- Queries that appear frequently and are slow (high total impact).
- Queries that are occasionally extremely slow (outliers indicating lock contention or resource exhaustion).
- Queries using temporary files (indicating `work_mem` is too low for sorts or hash operations).

## pg_stat_statements

`pg_stat_statements` is a PostgreSQL extension that tracks execution statistics for all SQL statements. It is the single most valuable monitoring tool for PostgreSQL.

### Setup

```sql
-- Enable the extension
CREATE EXTENSION IF NOT EXISTS pg_stat_statements;
```

```
# postgresql.conf
shared_preload_libraries = 'pg_stat_statements'
pg_stat_statements.track = all
```

### Key Queries

**Top queries by total time** (highest optimization impact):

```sql
SELECT query,
       calls,
       ROUND(total_exec_time::numeric, 2) AS total_time_ms,
       ROUND(mean_exec_time::numeric, 2) AS mean_time_ms,
       ROUND(stddev_exec_time::numeric, 2) AS stddev_ms,
       rows
FROM pg_stat_statements
ORDER BY total_exec_time DESC
LIMIT 20;
```

**Top queries by call count** (most frequent):

```sql
SELECT query, calls, rows,
       ROUND(mean_exec_time::numeric, 2) AS mean_time_ms
FROM pg_stat_statements
ORDER BY calls DESC
LIMIT 20;
```

**Queries with high variance** (unstable performance):

```sql
SELECT query, calls,
       ROUND(mean_exec_time::numeric, 2) AS mean_ms,
       ROUND(min_exec_time::numeric, 2) AS min_ms,
       ROUND(max_exec_time::numeric, 2) AS max_ms,
       ROUND(stddev_exec_time::numeric, 2) AS stddev_ms
FROM pg_stat_statements
WHERE calls > 100
ORDER BY stddev_exec_time DESC
LIMIT 20;
```

### Resetting Statistics

Periodically reset statistics to focus on recent behavior:

```sql
SELECT pg_stat_statements_reset();
```

Many teams reset after each deployment to measure the impact of code changes on query performance.

## Building a Monitoring Dashboard

A database monitoring dashboard should include:

### Overview Panel
- QPS (reads and writes)
- Active connection count
- Transaction commit/rollback rate

### Performance Panel
- Query latency percentiles (p50, p95, p99)
- Top 10 slowest queries (from pg_stat_statements)
- Cache hit ratio

### Replication Panel
- Lag in bytes and estimated seconds for each replica
- Replication state (streaming, startup, catchup)

### Resource Panel
- CPU utilization
- Disk I/O throughput and latency
- Memory usage (shared buffers, OS cache)
- Disk space usage and growth rate

### Maintenance Panel
- Autovacuum activity (last run, rows processed)
- Dead tuple counts per table
- Index bloat estimates

## Alerting Thresholds

Set alerts at two levels: **warning** (investigate soon) and **critical** (act now).

| Metric | Warning | Critical |
|--------|---------|----------|
| Connection utilization | > 70% of max | > 90% of max |
| Replication lag | > 10 seconds | > 60 seconds |
| Query p99 latency | > 500ms | > 2s |
| Cache hit ratio | < 99% | < 95% |
| Dead tuple ratio | > 10% | > 30% |
| Disk usage | > 75% | > 90% |
| Idle-in-transaction > 5min | > 5 connections | > 20 connections |
| Lock wait time | > 10 seconds | > 60 seconds |

These are starting points; adjust based on your application's SLAs and typical behavior. Alerts should be tuned to minimize false positives while catching real problems.

## Tools

- **Prometheus + Grafana**: The standard open-source stack. Use `postgres_exporter` to collect PostgreSQL metrics.
- **pgwatch2**: A PostgreSQL-specific monitoring tool with pre-built dashboards.
- **Datadog / New Relic**: Commercial APM tools with PostgreSQL integrations that correlate database metrics with application performance.
- **pganalyze**: A specialized PostgreSQL monitoring service that provides automatic query analysis, index recommendations, and EXPLAIN plan tracking.
- **pg_top / htop**: Real-time terminal views for quick troubleshooting.

## Monitoring as Practice

Monitoring is not a one-time setup. It is an ongoing practice:

1. **Baseline**: Establish what "normal" looks like for your database.
2. **Alert**: Set thresholds based on deviations from the baseline.
3. **Review**: Regularly review dashboards and slow query logs, even when there are no alerts.
4. **Tune**: Use monitoring data to guide index creation, query optimization, and capacity planning.
5. **Iterate**: As your application evolves, update dashboards and alert thresholds to match new patterns.

The most reliable database is not the one that never has problems; it is the one where problems are detected and resolved before users notice.
