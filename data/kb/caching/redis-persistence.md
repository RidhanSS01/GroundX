---
domain: caching
topic: redis-persistence
title: "Redis Persistence"
level: intermediate
tags: [redis, rdb, aof, persistence, snapshots, durability]
related: [caching/redis-data-structures, caching/distributed-caching, caching/caching-strategies]
references:
  - https://en.wikipedia.org/wiki/Redis
reviewed: false
last_reviewed: null
---

# Redis Persistence

## The Persistence Dilemma

Redis stores everything in memory for speed, but memory is volatile. If the Redis process crashes or the server restarts, all data is lost unless you have configured persistence. Redis offers two persistence mechanisms -- RDB snapshots and the Append-Only File (AOF) -- plus a hybrid mode that combines both. Each makes a different trade-off between durability, performance, and recovery speed.

Understanding these trade-offs is critical. Using Redis as a pure cache with no persistence is a valid choice: you accept that a restart means a cold cache and a temporary spike in database load. But if Redis holds data that cannot be easily regenerated (sessions, rate-limit counters, queues), persistence becomes essential.

## RDB Snapshots

RDB (Redis Database) persistence takes point-in-time snapshots of the entire dataset and writes them to a compact binary file on disk (typically `dump.rdb`).

**How it works:**

1. Redis forks a child process using the operating system's `fork()` system call.
2. The child process writes the entire dataset to a temporary RDB file.
3. When the write is complete, the child atomically replaces the old RDB file with the new one.
4. The parent process continues serving requests during the entire save.

The `fork()` call leverages copy-on-write (COW) memory. Immediately after forking, the child shares the parent's memory pages. Only when the parent modifies a page does the OS copy it. This means the fork is nearly instantaneous even for large datasets, and memory usage during the save is proportional to the write rate, not the total dataset size.

**Configuration:**

```bash
# redis.conf
save 900 1      # Snapshot if at least 1 key changed in 900 seconds
save 300 10     # Snapshot if at least 10 keys changed in 300 seconds
save 60 10000   # Snapshot if at least 10000 keys changed in 60 seconds

# To disable RDB entirely:
save ""

# File location
dbfilename dump.rdb
dir /var/lib/redis/
```

You can also trigger snapshots manually with `BGSAVE` (background) or `SAVE` (blocking, rarely used in production).

**Advantages:**
- Compact single-file format. Easy to back up -- just copy the RDB file to remote storage.
- Fast restarts. Loading an RDB file is much faster than replaying an AOF log because the data is already in its final binary format.
- Minimal performance impact during normal operation (the save is done by a child process).

**Disadvantages:**
- Data loss window. If Redis crashes between snapshots, all writes since the last snapshot are lost. With the default configuration, this window can be up to 5 minutes.
- Fork cost. On large datasets (tens of GB), the `fork()` call can cause a brief latency spike (typically a few milliseconds to a few hundred milliseconds depending on the dataset size and OS). During the save, if the write rate is high, COW can temporarily double memory usage.
- Not suitable when zero data loss is required.

## AOF (Append-Only File)

AOF persistence logs every write command to a file. On restart, Redis replays the log to reconstruct the dataset.

**How it works:**

1. Every write command (SET, INCR, LPUSH, etc.) is appended to the AOF buffer.
2. The buffer is flushed to disk according to the configured fsync policy.
3. Over time, the AOF file grows. Redis periodically rewrites it in the background to compact it (replacing, for example, 100 increments of a counter with a single SET to the final value).

**Fsync policies:**

The `appendfsync` setting controls how often Redis calls `fsync()` to flush the OS buffer to the physical disk:

| Policy | Behavior | Durability | Performance |
|---|---|---|---|
| `always` | fsync after every write command | Maximum -- at most one command lost | Slowest. Every write waits for disk I/O. Throughput drops significantly. |
| `everysec` | fsync once per second (default) | At most ~1 second of data lost on crash | Good balance. Minimal impact on throughput. |
| `no` | Let the OS decide when to flush (typically every 30 seconds) | Up to 30 seconds of data lost | Fastest, but least durable. |

**Configuration:**

```bash
# redis.conf
appendonly yes
appendfilename "appendonly.aof"
appendfsync everysec

# AOF rewrite trigger: rewrite when AOF is 100% larger than after last rewrite
# and at least 64 MB
auto-aof-rewrite-percentage 100
auto-aof-rewrite-min-size 64mb
```

**AOF rewrite process:**

1. Redis forks a child process.
2. The child reconstructs a minimal AOF file from the current in-memory dataset (not from the old AOF).
3. Meanwhile, the parent buffers new write commands in an AOF rewrite buffer.
4. When the child finishes, the parent appends the rewrite buffer to the new AOF file and atomically swaps it in.

This ensures the AOF file stays compact without blocking the server.

**Advantages:**
- Much smaller data loss window than RDB (as little as one command with `appendfsync always`, or ~1 second with `everysec`).
- The AOF file is a human-readable log of commands. You can inspect it, and in an emergency, you can edit it (e.g., remove an accidental `FLUSHALL` before replaying).
- More predictable performance than RDB because there is no large periodic fork/save operation (though the rewrite still requires a fork).

**Disadvantages:**
- AOF files are larger than RDB files for the same dataset.
- Restart from AOF is slower than from RDB because Redis must replay every command.
- The fsync on every write (`always`) severely impacts throughput. The `everysec` default is a good compromise but still has a 1-second loss window.
- AOF rewrite requires a fork, with similar (though typically smaller) latency implications as RDB.

## Hybrid Persistence (RDB + AOF)

Since Redis 4.0, you can enable hybrid persistence, which combines the best of both approaches. When the AOF is rewritten, Redis writes an RDB-format preamble followed by AOF-format commands that accumulated during the rewrite.

**How it works:**

1. During AOF rewrite, the child writes the dataset in RDB binary format at the beginning of the new AOF file.
2. Commands received by the parent during the rewrite are appended in AOF format after the RDB preamble.
3. On restart, Redis loads the RDB preamble (fast) and then replays the trailing AOF commands.

**Configuration:**

```bash
# redis.conf
appendonly yes
aof-use-rdb-preamble yes   # Enabled by default since Redis 4.0
```

**Advantages:**
- Fast restarts (RDB loading speed for most of the data) combined with small data loss windows (AOF durability for recent writes).
- The AOF file after a rewrite is smaller than a pure AOF file.

**Disadvantages:**
- The AOF file is no longer fully human-readable (the RDB preamble is binary).
- Slightly more complex to understand and debug.

This is the recommended configuration for most production deployments.

## Recovery Scenarios

**Scenario 1: Process crash, data in OS buffers.**
With `appendfsync everysec`, the OS may still have the last second of writes in its buffer. On a process crash (but not a power failure), these writes survive because the OS flushes them during normal shutdown. You lose at most the writes from the last fsync.

**Scenario 2: Power failure.**
OS buffers are lost. With `appendfsync everysec`, you lose up to ~1 second of writes. With `always`, you lose at most one write. With `no`, you lose up to ~30 seconds.

**Scenario 3: Corrupted AOF file.**
Redis ships with `redis-check-aof --fix`, which truncates the AOF at the last valid command. You lose the corrupted tail but recover everything before it.

**Scenario 4: Accidental FLUSHALL.**
If AOF is enabled, you can:
1. Stop Redis immediately.
2. Edit the AOF file and remove the `FLUSHALL` command at the end.
3. Restart Redis. It replays the AOF without the flush, recovering the data.

This is one of the underappreciated advantages of AOF.

**Scenario 5: Restoring from backup.**
Copy the RDB or AOF file to the Redis data directory, ensure correct file permissions, and start Redis. For an RDB restore, Redis loads the file directly. For an AOF restore, Redis replays the commands.

## Performance Impact

**RDB performance considerations:**
- The `fork()` latency on large datasets can be significant. On a 25 GB dataset, expect 5-50 ms depending on the OS and memory allocator. During this time, Redis is blocked.
- COW memory overhead during the save depends on the write rate. High write rates mean more pages are copied, potentially doubling memory usage temporarily.
- Disable Transparent Huge Pages (THP) in Linux. THP causes COW to copy 2 MB pages instead of 4 KB pages, dramatically increasing memory usage during a fork.

```bash
echo never > /sys/kernel/mm/transparent_hugepage/enabled
```

**AOF performance considerations:**
- `appendfsync always` reduces throughput by 10x or more on spinning disks. On SSDs, the impact is less severe but still significant.
- `appendfsync everysec` adds negligible latency to individual commands but uses a background thread for fsync, which can occasionally block the main thread if the disk is slow.
- AOF rewrite uses CPU and memory for the fork, similar to RDB.

## Choosing a Persistence Strategy

| Scenario | Recommendation |
|---|---|
| Pure cache (data can be regenerated) | No persistence, or RDB with infrequent snapshots for faster warm-up |
| Cache with warm-up preference | RDB only. Fast restarts, acceptable loss window |
| Session store, rate limiter | AOF with `everysec`. Small loss window |
| Primary data store | Hybrid (RDB + AOF) with `everysec`. Best of both |
| Financial / transactional data | AOF with `always`, plus replication. Minimal loss but consider whether Redis is the right primary store |

**General guidance:**

1. Enable hybrid persistence (`aof-use-rdb-preamble yes`) unless you have a specific reason not to.
2. Use `appendfsync everysec` as the default. Switch to `always` only if you can tolerate the performance hit and need sub-second durability.
3. Schedule regular RDB backups to external storage regardless of your primary persistence strategy. The RDB file is a clean snapshot that is easy to restore from.
4. Monitor `latest_fork_usec` in `INFO persistence` to track fork latency.
5. Disable THP on Linux.
6. Test your recovery procedure. A persistence strategy you have never tested is a persistence strategy you do not have.
