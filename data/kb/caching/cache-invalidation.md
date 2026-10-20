---
domain: caching
topic: cache-invalidation
title: "Cache Invalidation"
level: intermediate
tags: [invalidation, ttl, event-driven, versioned-keys, pub-sub, stale-while-revalidate]
related: [caching/caching-strategies, caching/cache-patterns, caching/cdn-and-http-caching]
references:
  - https://en.wikipedia.org/wiki/Cache_invalidation
reviewed: false
last_reviewed: null
---

# Cache Invalidation

## The Two Hard Problems

There is a famous quip in computer science: "There are only two hard things in computer science: cache invalidation and naming things." Cache invalidation earns its reputation because it sits at the intersection of consistency, performance, and distributed systems -- three domains where simple solutions rarely exist.

The core challenge is this: you cache data to avoid slow reads, but when the underlying data changes, the cache becomes stale. Serving stale data can cause anything from mildly confusing UI to financial errors, depending on the domain. Invalidating too aggressively throws away the performance gains of caching. The goal is to invalidate precisely when needed -- no sooner, no later -- and that turns out to be surprisingly difficult.

## TTL-Based Invalidation

The simplest form of invalidation is a time-to-live (TTL) on each cache entry. After the TTL expires, the entry is considered stale and is either removed or refreshed.

```python
# Set a cache entry with a 5-minute TTL
redis.setex("product:42", 300, serialize(product))

# On read, Redis automatically returns nil for expired keys
cached = redis.get("product:42")  # Returns nil after 300 seconds
```

**Strengths:**
- Dead simple. No coordination, no events, no dependencies.
- Self-healing. Even if invalidation logic has bugs, the TTL guarantees that stale data eventually disappears.
- Works well as a safety net in combination with other invalidation strategies.

**Weaknesses:**
- Staleness is bounded but not eliminated. Between a data change and the TTL expiration, stale data is served.
- Choosing the right TTL is hard. Too short increases database load. Too long increases staleness. The optimal TTL depends on the data's change frequency and the application's tolerance for staleness, both of which vary across use cases.
- No connection between the data change and the invalidation. The cache does not know *when* the data changed; it only knows when the TTL expires.

**Practical TTL guidelines:**
- Static content (UI strings, feature flags): 1-24 hours.
- Semi-static content (product details, user profiles): 5-60 minutes.
- Volatile content (inventory counts, prices): 10-60 seconds.
- Real-time data (stock prices, live scores): do not cache, or cache for 1-5 seconds maximum.

## Event-Driven Invalidation

Event-driven invalidation ties cache invalidation to the write event that changed the data. When the application updates the database, it also invalidates or updates the corresponding cache entry.

**Direct invalidation after write:**

```python
def update_product_price(product_id, new_price):
    db.execute("UPDATE products SET price = %s WHERE id = %s", new_price, product_id)
    redis.delete(f"product:{product_id}")  # Invalidate the cache

    # Alternatively, update the cache instead of deleting:
    # product = db.query("SELECT * FROM products WHERE id = %s", product_id)
    # redis.setex(f"product:{product_id}", 300, serialize(product))
```

**Delete vs. update:** Should you delete the cache entry (forcing the next read to repopulate) or update it with the new value?

- **Delete** is simpler and avoids race conditions where a concurrent read could write an older value after your update. It introduces one cache miss (the next reader repopulates), but this is usually acceptable.
- **Update** is better when the next read is guaranteed (high-traffic keys) and the cost of computing the cached value is high. But you must handle the race condition where a stale read from a replica could overwrite your fresh update.

**Message-queue-driven invalidation:**

In microservice architectures, the service that writes to the database may not be the service that owns the cache. In this case, the writing service publishes an event to a message queue (Kafka, RabbitMQ, etc.), and the caching service consumes the event and invalidates its cache.

```
Write Service --> Database
             \--> Kafka topic: "product.updated" --> Cache Service --> redis.delete(key)
```

This decouples the writer from the cache owner but introduces latency (the event must traverse the message queue) and complexity (event delivery guarantees, ordering, consumer failures).

## Versioned Keys

Versioned keys sidestep invalidation entirely by never updating or deleting a cache entry. Instead, you change the key itself when the data changes.

**How it works:**

1. Store a version number for each entity (in the database or a dedicated version store).
2. Construct cache keys that include the version: `product:42:v7`.
3. When the data changes, increment the version to v8. New reads use `product:42:v8`, which is a cache miss, so the new data is fetched and cached.
4. The old entry `product:42:v7` is never explicitly invalidated. It expires via TTL naturally.

```python
def get_product(product_id):
    version = redis.get(f"product:{product_id}:version") or "1"
    cache_key = f"product:{product_id}:v{version}"
    cached = redis.get(cache_key)
    if cached:
        return deserialize(cached)

    product = db.query("SELECT * FROM products WHERE id = %s", product_id)
    redis.setex(cache_key, 3600, serialize(product))
    return product

def update_product(product_id, data):
    db.execute("UPDATE products SET ... WHERE id = %s", product_id)
    redis.incr(f"product:{product_id}:version")  # New version, new cache key
```

**Strengths:**
- No race conditions. Old and new versions coexist without interfering.
- Simple invalidation: just change the version number.
- Works naturally in immutable architectures.

**Weaknesses:**
- Temporary memory overhead: both old and new versions exist until the old one expires.
- Requires a version store (another thing to manage and keep consistent).
- More complex cache key management.

## Pub/Sub Invalidation

Redis pub/sub (or an external message bus) can broadcast invalidation messages to all application instances, allowing them to clear their local caches immediately.

```python
# Publisher (after a write)
def update_product(product_id, data):
    db.execute("UPDATE products SET ... WHERE id = %s", product_id)
    redis.delete(f"product:{product_id}")
    redis.publish("cache:invalidate", f"product:{product_id}")

# Subscriber (running in each application instance)
def invalidation_listener():
    pubsub = redis.pubsub()
    pubsub.subscribe("cache:invalidate")
    for message in pubsub.listen():
        if message["type"] == "message":
            key = message["data"]
            local_cache.delete(key)  # Clear the in-process L1 cache
```

**This is especially useful for multi-tier caching** where you have both an in-process L1 cache and a shared L2 cache (Redis). When you invalidate the L2 entry, you also need to tell every application instance to drop its L1 copy. Pub/sub handles this broadcast.

**Caveats:**
- Redis pub/sub is fire-and-forget. If a subscriber is disconnected when the message is sent, it misses the invalidation. Pair pub/sub invalidation with TTL as a safety net.
- At high message volumes, pub/sub can become a bottleneck or overwhelm slow subscribers.
- Redis 6+ server-assisted client caching (the `CLIENT TRACKING` feature) provides a more robust mechanism for this use case because the server tracks which clients have cached which keys.

## Stale-While-Revalidate

Stale-while-revalidate (SWR) is a strategy that serves stale data immediately while refreshing the cache in the background. The user gets a fast (though potentially stale) response, and the cache is updated for the next request.

**How it works:**

1. A cache entry has two timestamps: a "fresh until" time and a "stale until" time.
2. If the entry is fresh, serve it directly.
3. If the entry is stale but within the stale window, serve the stale entry and trigger an asynchronous refresh.
4. If the entry has exceeded the stale window, treat it as a cache miss and fetch synchronously.

```python
def get_with_swr(key, fetch_fn, fresh_ttl=60, stale_ttl=300):
    entry = redis.hgetall(f"swr:{key}")

    if entry:
        created_at = float(entry["created_at"])
        age = time.time() - created_at

        if age < fresh_ttl:
            return deserialize(entry["data"])  # Fresh: serve directly

        if age < stale_ttl:
            # Stale but within window: serve stale, refresh in background
            background_refresh(key, fetch_fn, fresh_ttl)
            return deserialize(entry["data"])

    # Miss or beyond stale window: synchronous fetch
    data = fetch_fn()
    redis.hset(f"swr:{key}", mapping={
        "data": serialize(data),
        "created_at": str(time.time())
    })
    redis.expire(f"swr:{key}", stale_ttl)
    return data
```

**Strengths:**
- Near-zero latency for hot keys. Users never wait for a database read.
- Smooths out traffic spikes. Background refreshes happen asynchronously and can be rate-limited.
- Degrades gracefully: serves stale data rather than failing or blocking.

**Weaknesses:**
- Users can see stale data during the revalidation window.
- Requires infrastructure for background tasks (threads, task queues, or async frameworks).
- More complex to implement and debug than simple TTL expiration.

## The "Write-Through + Invalidate" Pattern

A robust production pattern combines several techniques:

1. **Write-through:** On every write, update the database and immediately update or delete the cache entry.
2. **TTL safety net:** Every cache entry has a TTL, so even if the invalidation fails (bug, network issue, race condition), staleness is bounded.
3. **Event-driven backup:** Publish a change event to a message queue. A separate consumer verifies that the cache is consistent with the database. This catches edge cases where the write-through invalidation was lost.

```
Write --> Database + Cache.delete() + Event.publish()
                                           |
                                  Async Consumer --> verify cache == database
```

This defense-in-depth approach accepts that no single invalidation mechanism is perfectly reliable and layers multiple mechanisms to reduce the probability of serving stale data.

## Common Pitfalls

**Race condition: read-modify-write.**
Thread A reads stale data from the database (before a write commits) and writes it to the cache. Thread B commits the new data and invalidates the cache. Thread A's stale write arrives after the invalidation, putting stale data back in the cache. Solution: use delete-on-write (not update-on-write) and let the next reader repopulate.

**Thundering herd on invalidation.**
Invalidating a hot key causes hundreds of simultaneous cache misses. All of them hit the database at once. See the cache stampede prevention techniques in the Cache Patterns document.

**Forgetting to invalidate.**
As systems evolve, new code paths that modify data may forget to invalidate the cache. Audit your write paths regularly. Consider using database triggers or change-data-capture (CDC) streams to decouple invalidation from application code.

**Invalidating too broadly.**
Clearing an entire cache partition because one entry changed is wasteful. Invalidate the specific key that changed. If your cache keys are poorly structured, restructure them to enable precise invalidation.

## Choosing an Invalidation Strategy

| Requirement | Strategy |
|---|---|
| Simple, low effort | TTL only |
| Low staleness, moderate complexity | Event-driven delete + TTL safety net |
| Zero staleness tolerance | Write-through update + event verification |
| Immutable data patterns | Versioned keys |
| Multi-instance L1 cache coherence | Pub/sub or Redis client tracking |
| Best user experience for hot data | Stale-while-revalidate |

For most applications, start with TTL-based invalidation and add event-driven invalidation for keys where staleness is unacceptable. Layer in pub/sub for L1 coherence if you have an in-process cache. Use versioned keys when your architecture is naturally immutable. And always keep TTL as a safety net, even when using more sophisticated strategies.
