---
domain: caching
topic: caching-strategies
title: "Caching Strategies"
level: intermediate
tags: [cache-aside, read-through, write-through, write-behind, refresh-ahead]
related: [caching/cache-invalidation, caching/cache-patterns, caching/eviction-policies]
references:
  - https://en.wikipedia.org/wiki/Cache_(computing)
reviewed: false
last_reviewed: null
---

# Caching Strategies

## Why Caching Strategies Matter

A cache sits between your application and a slower data store, holding copies of frequently accessed data so subsequent requests are served faster. But the decision of *how* and *when* data flows between the cache and the underlying store profoundly affects consistency, latency, and throughput. Choosing the wrong strategy can give you stale reads, lost writes, or a cache that never actually helps.

There are five foundational caching strategies. Each one prescribes a different contract for reads, writes, and the relationship between the cache and the backing store.

## Cache-Aside (Lazy Loading)

Cache-aside is the most common strategy. The application code manages the cache explicitly: it checks the cache before reading the database, and it populates the cache on a miss.

**Read path:**
1. Application checks the cache for the requested key.
2. On a **hit**, return the cached value.
3. On a **miss**, read from the database, store the result in the cache, and return it.

**Write path:**
When data changes, the application writes to the database and either invalidates or updates the cache entry.

```python
def get_user(user_id):
    cached = redis.get(f"user:{user_id}")
    if cached:
        return deserialize(cached)

    user = db.query("SELECT * FROM users WHERE id = %s", user_id)
    redis.setex(f"user:{user_id}", 300, serialize(user))  # TTL of 5 minutes
    return user

def update_user(user_id, data):
    db.execute("UPDATE users SET ... WHERE id = %s", user_id)
    redis.delete(f"user:{user_id}")  # Invalidate; next read will repopulate
```

**Advantages:**
- Only requested data is cached, so memory is used efficiently.
- The cache layer is independent of the database; if the cache goes down, the application still works (just slower).
- Simple mental model and easy to implement.

**Disadvantages:**
- Every cache miss incurs a three-step penalty: check cache, read DB, write cache. The first request for any piece of data is always slow.
- There is a window between a write to the database and the cache invalidation where stale data can be served.
- The application is responsible for all cache logic, which can lead to inconsistencies if multiple services manage the same keys differently.

**When to use it:** Cache-aside works well for read-heavy workloads where occasional staleness is acceptable, such as product catalog pages, user profiles, or configuration data.

## Read-Through

Read-through looks similar to cache-aside from the application's perspective, but the cache itself is responsible for loading data on a miss. The application always reads from the cache; the cache library or middleware transparently fetches from the database when needed.

**Read path:**
1. Application asks the cache for a key.
2. On a hit, the cache returns the value.
3. On a miss, the cache calls a configured loader function to fetch from the database, stores the result, and returns it.

The key difference from cache-aside is that the loading logic lives in the cache layer, not in application code. This centralizes the cache-population logic and prevents inconsistencies across multiple callers.

```python
# Conceptual read-through configuration
cache = ReadThroughCache(
    backend=redis_client,
    loader=lambda key: db.query("SELECT * FROM users WHERE id = %s", key),
    ttl=300
)

user = cache.get(f"user:{user_id}")  # Handles miss transparently
```

**Advantages:**
- Application code is cleaner; no manual miss-handling.
- Centralized loader prevents different callers from implementing different cache-population logic.

**Disadvantages:**
- The cache layer is more complex and must know how to reach the database.
- Still has the cold-start problem: first access is slow.
- Less flexibility for handling edge cases differently per caller.

**When to use it:** Read-through suits applications where you want a uniform caching abstraction and are willing to couple the cache layer to your data access logic. Many ORM-level caches (like Hibernate's second-level cache) use this pattern.

## Write-Through

In write-through caching, every write goes to the cache first, and the cache synchronously writes to the database before confirming the operation. The cache always contains the latest data.

**Write path:**
1. Application writes data to the cache.
2. The cache writes the same data to the database.
3. Only after both succeed does the operation return to the caller.

**Read path:**
Reads always hit the cache. Since every write updates the cache, hits are guaranteed for recently written data.

**Advantages:**
- Strong consistency between cache and database. No stale reads for data that was written through the cache.
- Simplifies read logic because the cache is always up to date.

**Disadvantages:**
- Write latency increases because every write must complete both the cache write and the database write before returning.
- Data that is written but never read still occupies cache memory.
- If the database write fails, you must handle rollback of the cache entry.

**When to use it:** Write-through is appropriate when consistency is critical and write latency is acceptable, such as financial transaction metadata, session stores, or any scenario where stale reads cause real harm.

## Write-Behind (Write-Back)

Write-behind flips the durability guarantee. Writes go to the cache immediately and return to the caller. The cache asynchronously flushes writes to the database in the background, often batching multiple writes together.

**Write path:**
1. Application writes data to the cache.
2. The cache acknowledges the write immediately.
3. A background process drains the write queue and persists changes to the database, potentially batching or deduplicating writes.

```
Application --> Cache (immediate ack) --> [async queue] --> Database
```

**Advantages:**
- Extremely low write latency from the application's perspective.
- Batching reduces database load. If the same key is updated ten times in one second, only the final value needs to be persisted.
- Absorbs write spikes gracefully.

**Disadvantages:**
- Risk of data loss. If the cache node crashes before flushing to the database, in-flight writes are lost.
- Complexity in the queue management, error handling, and retry logic.
- Harder to reason about consistency; the database may lag behind the cache.

**When to use it:** Write-behind works well for high-throughput writes where some data loss is tolerable, such as analytics counters, activity feeds, rate-limiting counters, or session updates. It is a poor fit for financial data or anything requiring strict durability.

## Refresh-Ahead

Refresh-ahead proactively refreshes cache entries before they expire. The cache predicts which entries will be needed soon (based on recent access patterns or a configured threshold) and reloads them in the background.

**Mechanism:**
1. A cache entry has a TTL of, say, 60 seconds.
2. When the entry is accessed and its remaining TTL is below a threshold (e.g., 10 seconds), the cache triggers a background refresh.
3. The caller gets the current (still-valid) cached value immediately.
4. The background refresh updates the entry, resetting its TTL.

**Advantages:**
- Eliminates cache-miss latency for hot keys. Users never experience a slow read for popular data.
- Works well for data that is read far more often than it changes.

**Disadvantages:**
- Wasted work if the refreshed entry is never accessed again before its new TTL expires.
- Requires prediction of access patterns. If the prediction is wrong, you refresh data nobody needs.
- Adds background load to the database even during quiet periods.

**When to use it:** Refresh-ahead is ideal for hot, read-heavy data with predictable access patterns, such as a trending products list, leaderboard data, or configuration that every request needs.

## Comparing the Strategies

| Strategy | Read Latency | Write Latency | Consistency | Complexity | Data Loss Risk |
|---|---|---|---|---|---|
| Cache-aside | Miss penalty | N/A (app writes DB) | Eventual | Low | None |
| Read-through | Miss penalty (hidden) | N/A (app writes DB) | Eventual | Medium | None |
| Write-through | Always fast | Higher (sync to DB) | Strong | Medium | None |
| Write-behind | Always fast | Very low | Eventual | High | Yes (queue loss) |
| Refresh-ahead | Always fast (hot keys) | N/A | Eventual | High | None |

## Combining Strategies

In practice, production systems combine strategies. A common pairing is **read-through + write-behind**: reads are served from a self-populating cache, and writes are buffered for asynchronous persistence. Another common combination is **cache-aside + refresh-ahead**: the application manages the cache manually but proactively refreshes hot entries to avoid miss penalties.

The right combination depends on your read/write ratio, consistency requirements, and tolerance for complexity. Start with cache-aside (the simplest) and layer on more sophisticated strategies only when profiling shows a clear need. Every strategy beyond cache-aside adds operational complexity that must be justified by measurable gains.

## Practical Guidance

1. **Measure first.** Profile your database queries to identify which reads are slow and frequent enough to benefit from caching.
2. **Set TTLs conservatively.** A shorter TTL means less staleness but more cache misses. Start with a TTL that matches your business tolerance for stale data.
3. **Invalidate on write.** Even with TTLs, explicitly invalidating cache entries on writes reduces the staleness window.
4. **Monitor hit rates.** A cache with a low hit rate is wasting memory. If your hit rate is below 80%, reconsider what you are caching and your eviction policy.
5. **Plan for cache failure.** Every caching strategy should degrade gracefully. If the cache is unavailable, the application should fall back to the database, not crash.
