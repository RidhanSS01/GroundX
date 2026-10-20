---
domain: caching
topic: cache-patterns
title: "Cache Patterns"
level: intermediate
tags: [cache-stampede, request-coalescing, multi-tier, dog-pile, probabilistic-expiration, locking]
related: [caching/caching-strategies, caching/cache-invalidation, caching/distributed-caching]
references:
  - https://en.wikipedia.org/wiki/Cache_stampede
reviewed: false
last_reviewed: null
---

# Cache Patterns

## Beyond Basic Caching

Simple cache-aside works fine at low traffic. But at scale, edge cases become the norm. What happens when a popular cache entry expires and a thousand requests simultaneously try to regenerate it? What happens when your cache fails and every request hits the database? What happens when the data behind a cache entry is expensive to compute?

This document covers patterns that handle these scenarios: cache stampede prevention, request coalescing, multi-tier caching, and related techniques for building robust caching layers.

## The Cache Stampede Problem

A cache stampede (also called a thundering herd or dog-pile effect) occurs when a popular cache entry expires and many concurrent requests all experience a cache miss simultaneously. Each request independently queries the database and recomputes the value, creating a spike of identical, redundant work.

**Why it matters:** If a cache entry that serves 1,000 requests per second expires, all 1,000 requests in the next second hit the database. If the database query takes 200ms, you get 200 concurrent identical queries. This can overload the database, cause cascading failures, and make the system slower than if you had no cache at all.

**The problem is self-reinforcing.** Under load, the database becomes slow, which means cache regeneration takes longer, which means more requests pile up, which makes the database even slower.

## Stampede Prevention: Mutex / Distributed Locking

The most straightforward stampede prevention uses a lock. When a cache miss occurs, the first request acquires a lock and regenerates the cache entry. Subsequent requests either wait for the lock to be released (and then read the freshly cached value) or immediately return a stale value.

```python
def get_with_lock(key, fetch_fn, ttl=300, lock_ttl=10):
    cached = redis.get(key)
    if cached is not None:
        return deserialize(cached)

    lock_key = f"lock:{key}"
    acquired = redis.set(lock_key, "1", nx=True, ex=lock_ttl)

    if acquired:
        try:
            # This request regenerates the cache
            value = fetch_fn()
            redis.setex(key, ttl, serialize(value))
            return value
        finally:
            redis.delete(lock_key)
    else:
        # Another request is regenerating. Wait and retry.
        time.sleep(0.05)  # Brief backoff
        cached = redis.get(key)
        if cached is not None:
            return deserialize(cached)
        # If still not available, fall through to database
        return fetch_fn()
```

**Trade-offs:**
- Reduces database load from N concurrent queries to 1.
- Introduces a coordination dependency (the lock). If the lock holder crashes without releasing the lock, other requests are blocked until the lock TTL expires.
- The "wait and retry" logic adds latency for non-winning requests.
- The lock TTL must be longer than the regeneration time, or the lock expires before the cache is populated, and another stampede begins.

**Improvement -- serve stale on lock contention:** Instead of waiting for the lock, return the stale value if available. This requires storing the stale value separately or using a soft TTL (the entry remains readable after logical expiration but is flagged for refresh).

```python
def get_with_stale_fallback(key, fetch_fn, fresh_ttl=300, stale_ttl=600):
    cached = redis.get(key)
    if cached is not None:
        entry = deserialize(cached)
        if entry["expires_at"] > time.time():
            return entry["data"]  # Fresh

        # Stale but available. Try to acquire lock for refresh.
        lock_key = f"lock:{key}"
        if redis.set(lock_key, "1", nx=True, ex=10):
            try:
                value = fetch_fn()
                store_entry(key, value, fresh_ttl, stale_ttl)
                return value
            finally:
                redis.delete(lock_key)
        else:
            return entry["data"]  # Serve stale while another request refreshes

    # Total miss: synchronous fetch
    value = fetch_fn()
    store_entry(key, value, fresh_ttl, stale_ttl)
    return value
```

## Stampede Prevention: Probabilistic Early Expiration

Instead of all requests experiencing a miss at the same moment, probabilistic early expiration makes some requests preemptively refresh the cache before the TTL expires. The closer the entry is to expiration, the higher the probability that a given request will trigger a refresh.

This is also known as the **"XFetch"** or **"early expiration"** algorithm.

**The math:** For each request, compute a random value and refresh if:

```
current_time - (ttl - time_to_compute * beta * ln(random())) > expires_at
```

Where `beta` is a tuning parameter (typically 1.0) and `time_to_compute` is the expected time to regenerate the cache entry. The `ln(random())` term produces a negative value (since `random()` is between 0 and 1), creating a probabilistic window before expiration where some requests trigger early refresh.

```python
import math
import random

def should_refresh_early(created_at, ttl, compute_time, beta=1.0):
    expiry = created_at + ttl
    gap = compute_time * beta * -math.log(random.random())
    return time.time() + gap >= expiry

def get_with_early_expiration(key, fetch_fn, ttl=300, compute_time=0.2):
    cached = redis.get(key)
    if cached is not None:
        entry = deserialize(cached)
        if not should_refresh_early(entry["created_at"], ttl, compute_time):
            return entry["data"]
        # Probabilistically decided to refresh early
        # Still serve current value, but trigger background refresh
        background_refresh(key, fetch_fn, ttl)
        return entry["data"]

    value = fetch_fn()
    store_with_metadata(key, value, ttl)
    return value
```

**Advantages:**
- No locks, no coordination overhead.
- The refresh is spread out over time. Under high traffic, one request will almost certainly refresh before the TTL expires.
- No request ever blocks waiting for another request to finish.

**Disadvantages:**
- Probabilistic: there is a small chance no request triggers early refresh before expiration, especially under low traffic. Pair with a lock-based fallback for safety.
- Requires estimating `compute_time` for each cache entry.
- Slightly more complex to implement and explain.

## Request Coalescing (Single-Flight)

Request coalescing ensures that if multiple in-flight requests are all trying to fetch the same key, only one actually does the work. The others wait for the first one to finish and share the result.

This is different from locking: locking uses an external lock (Redis) and works across processes. Coalescing happens within a single process and uses in-memory synchronization.

```python
import threading
from collections import defaultdict

class SingleFlight:
    def __init__(self):
        self._locks = defaultdict(threading.Lock)
        self._results = {}
        self._waiters = defaultdict(threading.Event)

    def do(self, key, fn):
        # Fast path: result already being computed
        if key in self._results:
            return self._results[key]

        with self._locks[key]:
            # Double-check after acquiring lock
            if key in self._results:
                return self._results[key]

            result = fn()
            self._results[key] = result

            # Clean up after a short delay
            threading.Timer(0.1, lambda: self._results.pop(key, None)).start()
            return result

flight = SingleFlight()

def get_user(user_id):
    cached = redis.get(f"user:{user_id}")
    if cached:
        return deserialize(cached)
    # Multiple concurrent calls for the same user_id coalesce into one DB query
    return flight.do(f"user:{user_id}", lambda: fetch_and_cache_user(user_id))
```

In Go, this pattern is provided by the standard-adjacent `golang.org/x/sync/singleflight` package. In other languages, you typically implement it with a concurrent hash map of futures/promises.

**When to use it:** Request coalescing is valuable when your application is multi-threaded and frequently handles concurrent requests for the same data (e.g., a popular API endpoint). It complements distributed locking: coalescing deduplicates within a process, while locking deduplicates across processes.

## Multi-Tier Caching

Multi-tier (or multi-level) caching uses multiple cache layers with different speed and capacity characteristics, similar to CPU L1/L2/L3 caches.

**Typical architecture:**

```
Request --> L1 (in-process, ~1 microsecond) 
        --> L2 (Redis, ~0.5-1 ms network round trip) 
        --> L3 (database, ~5-50 ms)
```

**L1: In-process cache.** A hash map or LRU cache within the application process. No network overhead. Extremely fast but limited to the memory of one process, and each process has its own copy.

**L2: Shared distributed cache.** Redis or Memcached. Shared across all application instances. One network round trip. Much larger capacity.

**L3: Database or origin.** The authoritative data source.

```python
import functools
from cachetools import TTLCache

# L1: In-process cache with 1000 entries and 10-second TTL
l1_cache = TTLCache(maxsize=1000, ttl=10)

def get_product(product_id):
    key = f"product:{product_id}"

    # L1: Check in-process cache
    if key in l1_cache:
        return l1_cache[key]

    # L2: Check Redis
    cached = redis.get(key)
    if cached:
        product = deserialize(cached)
        l1_cache[key] = product  # Promote to L1
        return product

    # L3: Database
    product = db.query("SELECT * FROM products WHERE id = %s", product_id)
    redis.setex(key, 300, serialize(product))  # Store in L2
    l1_cache[key] = product  # Store in L1
    return product
```

**Design considerations:**

- **L1 TTL should be much shorter than L2 TTL.** L1 is per-process and cannot be actively invalidated without pub/sub. A short TTL (5-30 seconds) limits staleness.
- **L1 size must be bounded.** Without a size limit, L1 grows until it consumes all process memory. Use an LRU or TTL-bounded cache with a max size.
- **Invalidation propagation.** When you invalidate an L2 entry, you also need to invalidate L1 across all processes. Redis pub/sub or server-assisted client caching (Redis 6+) handles this.
- **Serialization cost.** If L2 stores serialized data (JSON, Protobuf), every L2 read incurs deserialization. For objects read very frequently, L1 avoids this cost by storing the deserialized object directly.

## The Dog-Pile Effect

The dog-pile effect is a specific manifestation of the cache stampede problem in multi-tier caches. When an L2 entry expires, all application instances simultaneously experience L1 misses (since L1 TTL is shorter than L2) and L2 misses, creating a pile-up of identical database queries.

**Mitigation strategies (combining multiple patterns):**

1. **Probabilistic early expiration on L2** ensures the entry is refreshed before it expires.
2. **Distributed locking** limits regeneration to one process.
3. **Stale-while-revalidate** on both L1 and L2 ensures users always get a response.
4. **Request coalescing within each process** prevents multiple threads in the same process from issuing redundant queries.

A robust multi-tier setup combines all four: coalescing within the process, locking across processes, early expiration to prevent simultaneous misses, and stale serving as a fallback.

## Cache Warming

Cache warming pre-populates the cache before traffic arrives. This avoids the cold-start problem where a freshly deployed application or a restarted cache causes a burst of database queries.

**Strategies:**
- **On deployment:** Run a script that queries the most frequently accessed keys and populates the cache.
- **On cache restart:** Replay access logs to identify hot keys and pre-load them.
- **Lazy warming with protection:** Accept that the cache will be cold, but use distributed locking and request coalescing to prevent stampedes during the warm-up period.

```python
# Warm-up script: pre-populate the 1000 most popular products
def warm_cache():
    popular_ids = db.query("SELECT id FROM products ORDER BY view_count DESC LIMIT 1000")
    for product_id in popular_ids:
        product = db.query("SELECT * FROM products WHERE id = %s", product_id)
        redis.setex(f"product:{product_id}", 300, serialize(product))
    print(f"Warmed {len(popular_ids)} product entries")
```

## Circuit Breaker for Cache Backends

When the cache backend (Redis) becomes unavailable, the application should degrade gracefully to direct database access rather than failing entirely.

```python
class CacheCircuitBreaker:
    def __init__(self, failure_threshold=5, recovery_time=30):
        self.failures = 0
        self.threshold = failure_threshold
        self.recovery_time = recovery_time
        self.last_failure = 0
        self.state = "closed"  # closed = normal, open = bypassing cache

    def get(self, key):
        if self.state == "open":
            if time.time() - self.last_failure > self.recovery_time:
                self.state = "half-open"  # Try one request
            else:
                return None  # Bypass cache

        try:
            result = redis.get(key)
            if self.state == "half-open":
                self.state = "closed"
                self.failures = 0
            return result
        except RedisError:
            self.failures += 1
            self.last_failure = time.time()
            if self.failures >= self.threshold:
                self.state = "open"
            return None  # Fall through to database
```

This prevents a failing cache from adding latency (timeout waiting for Redis) on top of the database latency. When the circuit is open, the application skips the cache entirely and goes straight to the database.

## Summary of Patterns

| Pattern | Problem Solved | Complexity | When to Use |
|---|---|---|---|
| Distributed locking | Stampede: N requests regenerate same key | Medium | High-traffic keys with expensive regeneration |
| Probabilistic early expiration | Stampede: all misses happen at once | Medium | Predictable access patterns, tunable compute time |
| Request coalescing | Redundant in-process fetches | Low | Multi-threaded apps with concurrent identical requests |
| Multi-tier caching | Network latency on every cache read | Medium | Hot data, high request rates |
| Stale-while-revalidate | User-visible latency on cache miss | Medium | User-facing endpoints where speed matters more than freshness |
| Cache warming | Cold-start stampede after deploy/restart | Low | Predictable hot keys |
| Circuit breaker | Cache failure cascading to application | Medium | Production systems depending on Redis availability |

Start simple. Most applications need only cache-aside with TTL. Add stampede prevention when you observe database load spikes correlated with cache expiration. Add multi-tier caching when Redis round-trip latency appears in your profiling. Add circuit breakers when Redis availability affects application availability.
