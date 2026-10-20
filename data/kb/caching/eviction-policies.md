---
domain: caching
topic: eviction-policies
title: "Cache Eviction Policies"
level: intermediate
tags: [lru, lfu, fifo, ttl, eviction, memory-management]
related: [caching/caching-strategies, caching/cache-patterns, caching/redis-data-structures]
references:
  - https://en.wikipedia.org/wiki/Cache_replacement_policies
reviewed: false
last_reviewed: null
---

# Cache Eviction Policies

## The Eviction Problem

Caches have finite memory. When the cache is full and a new entry needs to be stored, something must go. The eviction policy determines which existing entry gets removed to make room. The goal is to remove entries that are least likely to be needed again, maximizing the cache hit rate within the available memory budget.

A poor eviction policy turns your cache into expensive, slow memory. A good one makes a small cache behave almost as well as an infinite one for your workload. Understanding the trade-offs between policies is essential for tuning cache performance.

## LRU (Least Recently Used)

LRU evicts the entry that has not been accessed for the longest time. The intuition is temporal locality: if data was used recently, it is likely to be used again soon.

**How it works:**
Every time an entry is read or written, it moves to the "front" of an access-ordered list. When eviction is needed, the entry at the "back" (the one least recently accessed) is removed.

**Implementation:**
The classic implementation uses a doubly linked list combined with a hash map. The hash map provides O(1) lookup by key, and the doubly linked list maintains access order so that moving an entry to the front and removing from the back are both O(1).

```python
from collections import OrderedDict

class LRUCache:
    def __init__(self, capacity):
        self.capacity = capacity
        self.cache = OrderedDict()

    def get(self, key):
        if key not in self.cache:
            return None
        self.cache.move_to_end(key)  # Mark as recently used
        return self.cache[key]

    def put(self, key, value):
        if key in self.cache:
            self.cache.move_to_end(key)
        self.cache[key] = value
        if len(self.cache) > self.capacity:
            self.cache.popitem(last=False)  # Evict least recently used
```

**Strengths:** Simple, effective for workloads with temporal locality, and O(1) for all operations. It is the most widely used eviction policy for good reason.

**Weaknesses:** A one-time scan of many keys (e.g., a batch job reading every row in a table) pollutes the cache by pushing out hot entries that would have been reused. LRU has no notion of frequency, so an entry accessed once recently beats an entry accessed a thousand times slightly earlier.

**Redis implementation:** Redis uses an approximated LRU. Rather than maintaining a true linked list across all keys (which would be memory-expensive), Redis samples a configurable number of keys (default 5) and evicts the one with the oldest access timestamp among the sample. Increasing `maxmemory-samples` improves accuracy at the cost of CPU.

## LFU (Least Frequently Used)

LFU evicts the entry with the lowest access count. The idea is that frequently accessed data is more valuable than recently accessed data.

**How it works:**
Each entry has an access counter. On every read or write, the counter increments. When eviction is needed, the entry with the smallest counter is removed. Ties are broken by recency (the least recently used among the least frequently used entries).

**Implementation challenges:**
A naive LFU never forgets. An entry that was extremely popular an hour ago retains a high counter even if it is no longer useful. To address this, practical implementations use **aging** or **decay**: counters are periodically halved or decremented so that old popularity fades over time.

```python
# Simplified LFU with counter decay
class LFUEntry:
    def __init__(self, value):
        self.value = value
        self.frequency = 1
        self.last_access = time.time()

    def access(self):
        self.frequency += 1
        self.last_access = time.time()

    def decay(self, half_life_seconds):
        elapsed = time.time() - self.last_access
        decay_factor = 0.5 ** (elapsed / half_life_seconds)
        self.frequency = max(1, int(self.frequency * decay_factor))
```

**Strengths:** Excellent for workloads where some keys are consistently hotter than others. Resistant to scan pollution because a one-time access only increments the counter by one.

**Weaknesses:** Slow to adapt to changing access patterns. A newly popular key starts with a low counter and may be evicted before it can accumulate enough hits. The aging mechanism adds complexity and requires tuning.

**Redis implementation:** Redis implements LFU using a Morris counter (a probabilistic logarithmic counter) stored in 8 bits, combined with a decay time stored in 16 bits. The `lfu-log-factor` setting controls how many accesses are needed to saturate the counter, and `lfu-decay-time` controls how quickly old popularity fades. This gives surprisingly accurate frequency estimation in just 24 bits per key.

## FIFO (First In, First Out)

FIFO evicts the oldest entry by insertion time, regardless of how often or recently it has been accessed.

**How it works:**
Entries are evicted in the order they were added. The first entry inserted is the first to be removed, like a queue.

**Implementation:**
A simple queue (or ring buffer) suffices. New entries go to the back; eviction removes from the front. O(1) for insertion and eviction, with no bookkeeping needed on reads.

**Strengths:** Extremely simple to implement. No per-access bookkeeping means zero overhead on reads. This makes FIFO attractive in high-throughput systems where the cost of updating access metadata on every read is a concern.

**Weaknesses:** Completely ignores access patterns. A constantly accessed hot key is evicted at the same time as a key that was never read after insertion. For most workloads, FIFO has a lower hit rate than LRU or LFU.

**When to use it:** FIFO is appropriate when entries have roughly equal access probability, when the overhead of tracking access patterns is too high, or when entries are inherently time-ordered (e.g., a sliding window of recent events).

## TTL-Based Eviction (Time to Live)

TTL eviction removes entries after a fixed duration, regardless of access patterns. Each entry has an expiration timestamp; once the clock passes that timestamp, the entry is considered dead.

**How it works:**
When an entry is written, it is given an expiration time (e.g., "expire in 300 seconds"). On read, the cache checks whether the entry has expired. Expired entries are either removed eagerly (by a background sweeper) or lazily (on the next access attempt).

**Redis TTL mechanics:**
Redis combines lazy and active expiration. When a key is accessed and found to be expired, it is deleted immediately (lazy). Additionally, Redis runs a probabilistic active expiration cycle 10 times per second: it samples 20 keys from the set of keys with TTLs, deletes expired ones, and repeats if more than 25% of the sample was expired. This keeps memory usage bounded without scanning all keys.

```bash
# Set a key with a 5-minute TTL
SET session:abc123 "{user: 42}" EX 300

# Check remaining TTL
TTL session:abc123
# Returns: (integer) 287
```

**Strengths:** Guarantees a bounded staleness window. Simple to reason about. Works well for data with a natural expiration (sessions, tokens, rate-limit windows).

**Weaknesses:** A TTL that is too short causes excessive cache misses and database load. A TTL that is too long serves stale data. Choosing the right TTL requires understanding both the data's change rate and the application's tolerance for staleness.

**Combining TTL with other policies:** TTL is rarely used alone. The typical production setup uses TTL to bound maximum staleness and another policy (LRU or LFU) to manage memory when the cache is full before entries expire. In Redis, you configure both `maxmemory-policy` (e.g., `allkeys-lru`) and set TTLs on individual keys.

## Random Eviction

Random eviction picks an entry at random and removes it. No access tracking, no ordering.

**Strengths:** Zero overhead. Constant-time eviction with no metadata. Surprisingly, random eviction performs better than you might expect for workloads without strong locality, and it avoids the pathological cases that can affect LRU (scan pollution) and LFU (slow adaptation).

**Weaknesses:** For workloads with clear hot and cold keys, random eviction will sometimes evict hot keys, reducing hit rates compared to LRU or LFU.

**When to use it:** Random eviction is useful when simplicity and low overhead are paramount, or as a baseline to compare against other policies.

## Memory Estimation

Before choosing a policy, estimate how much memory your cache needs.

**Per-entry overhead in Redis:**
- Each key-value pair has approximately 50-70 bytes of overhead (for the dict entry, key SDS string header, value object wrapper, and expire metadata if a TTL is set).
- A small string value (under 44 bytes) is stored as an embedded string, costing about 64 bytes total per entry.
- Larger values cost the value size plus approximately 70 bytes of overhead.

**Estimation formula:**
```
total_memory = num_entries * (avg_key_size + avg_value_size + overhead_per_entry)
```

For example, caching 1 million user profiles with 20-byte keys and 500-byte JSON values:
```
1,000,000 * (20 + 500 + 70) = ~590 MB
```

Use `redis-cli --bigkeys` and `MEMORY USAGE <key>` to profile actual memory consumption in a running system.

## Choosing the Right Policy

| Workload Pattern | Best Policy | Why |
|---|---|---|
| General web application | LRU | Good default; temporal locality is common |
| Few hot keys, many cold | LFU | Protects frequently used keys |
| Streaming / time-series | FIFO or TTL | Data value is time-bound |
| Unknown or uniform access | Random | No worse than others, zero overhead |
| Session data | TTL (primary) + LRU (secondary) | Sessions have natural expiration |
| Mixed read patterns | LRU with TTL | Bounds staleness, manages memory |

**Practical advice:**

1. Start with LRU and TTL. This combination handles most workloads well.
2. Monitor your hit rate. If it is below expectations despite adequate memory, your eviction policy may not match your access pattern.
3. If you see scan pollution (hit rate drops during batch jobs), consider LFU or partitioning batch and interactive caches.
4. In Redis, increase `maxmemory-samples` from the default 5 to 10 or more if you need more accurate LRU/LFU approximation and can afford the CPU cost.
5. Use `INFO stats` in Redis to monitor `evicted_keys`. A high eviction rate means your cache is undersized for the working set.
