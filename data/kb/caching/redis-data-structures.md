---
domain: caching
topic: redis-data-structures
title: "Redis Data Structures"
level: intermediate
tags: [redis, strings, lists, sets, sorted-sets, hashes, streams, hyperloglog, bitmaps]
related: [caching/redis-persistence, caching/distributed-caching, caching/eviction-policies]
references:
  - https://en.wikipedia.org/wiki/Redis
reviewed: false
last_reviewed: null
---

# Redis Data Structures

## More Than a Key-Value Store

Redis is often described as a key-value store, but that undersells it. The "value" in Redis is not limited to simple strings. Redis provides a rich set of data structures, each with specialized commands and performance characteristics. Choosing the right structure for your use case is the difference between elegant, efficient solutions and awkward workarounds.

Every Redis key maps to one of these value types. The key is always a string; the type applies to the value. Redis internally uses multiple encodings for each type, automatically switching between compact representations for small data and more performant structures for larger data.

## Strings

The most basic Redis type. A string value can hold text, serialized JSON, binary data, or an integer. Maximum size is 512 MB.

**Common operations:**
```bash
SET user:1:name "Alice"          # Store a string
GET user:1:name                   # Retrieve it
SETNX lock:order:42 "worker-3"   # Set only if key doesn't exist (locking)
SETEX session:abc 3600 "{...}"   # Set with expiration (1 hour)
INCR page:views:homepage          # Atomic increment (treats value as integer)
INCRBY rate:api:user:7 1          # Increment by N
MGET user:1:name user:2:name      # Get multiple keys in one round trip
```

**When to use strings:**
- Simple caching of serialized objects (JSON, Protobuf, MessagePack).
- Atomic counters (page views, rate limiters, sequence generators).
- Distributed locks using `SET key value NX EX timeout`.
- Storing small values where the overhead of other structures is not justified.

**Internal encoding:** Small integers (under 10,000) are stored in a shared integer pool. Short strings (under 44 bytes) use an embedded encoding that avoids an extra memory allocation.

## Lists

Ordered sequences of strings, implemented as linked lists (quicklists internally -- a linked list of compressed ziplists). Elements can be added and removed from both ends in O(1).

**Common operations:**
```bash
LPUSH queue:emails "msg-1"       # Push to the left (head)
RPUSH queue:emails "msg-2"       # Push to the right (tail)
LPOP queue:emails                 # Pop from the left
RPOP queue:emails                 # Pop from the right
LRANGE queue:emails 0 -1         # Get all elements
LLEN queue:emails                 # Get length
BLPOP queue:emails 30            # Blocking pop (wait up to 30 seconds)
LPOS queue:emails "msg-1"        # Find position of element
```

**When to use lists:**
- Message queues and task queues (producer pushes, consumer pops). Use `BLPOP` for blocking consumption.
- Activity feeds and timelines (push new events, trim to a fixed length with `LTRIM`).
- Maintaining ordered insertion history.

**Watch out:** Accessing elements by index in the middle of a large list is O(N). If you need frequent random access, use a sorted set or hash instead.

## Sets

Unordered collections of unique strings. Adding a duplicate is silently ignored. Supports set operations like union, intersection, and difference.

**Common operations:**
```bash
SADD tags:article:42 "redis" "caching" "databases"
SISMEMBER tags:article:42 "redis"    # Check membership: O(1)
SMEMBERS tags:article:42              # Get all members
SCARD tags:article:42                 # Count members
SINTER tags:article:42 tags:article:99  # Intersection (common tags)
SUNION tags:article:42 tags:article:99  # Union (all tags)
SDIFF tags:article:42 tags:article:99   # Difference
SRANDMEMBER tags:article:42 3           # Random sample of 3
```

**When to use sets:**
- Tracking unique items: unique visitors, unique IPs, unique tags.
- Relationship modeling: users who liked a post, friends lists.
- Set operations: finding common friends, common interests, items in A but not B.

**Internal encoding:** Small sets with integer-like members use an `intset` encoding that is very memory-efficient. Larger sets switch to a hash table.

## Sorted Sets (ZSETs)

Like sets, but each member has an associated floating-point score. Members are unique; scores can repeat. Elements are always ordered by score, enabling range queries and ranking.

**Common operations:**
```bash
ZADD leaderboard 1500 "player:alice"
ZADD leaderboard 1800 "player:bob"
ZADD leaderboard 1650 "player:carol"

ZRANGE leaderboard 0 -1 WITHSCORES     # All members, ascending by score
ZREVRANGE leaderboard 0 2 WITHSCORES   # Top 3, descending
ZRANK leaderboard "player:carol"        # Rank (0-based, ascending)
ZREVRANK leaderboard "player:bob"       # Rank (descending) -- 0 means first place
ZSCORE leaderboard "player:alice"       # Get score
ZINCRBY leaderboard 50 "player:alice"   # Increment score
ZRANGEBYSCORE leaderboard 1600 1900     # Members with scores in range
ZCOUNT leaderboard 1600 1900            # Count members in score range
```

**When to use sorted sets:**
- Leaderboards and rankings (the canonical use case).
- Priority queues (score = priority or timestamp).
- Rate limiting with sliding windows (score = timestamp, members = request IDs).
- Scheduling: store tasks with score = execution timestamp, poll for tasks with `ZRANGEBYSCORE`.
- Autocomplete: store terms with score = popularity.

**Internal encoding:** Small sorted sets use a ziplist. Larger ones use a skip list combined with a hash table, giving O(log N) insertion and range queries with O(1) score lookups.

## Hashes

A hash is a map of field-value pairs stored under a single key. Think of it as a nested dictionary: the key is the Redis key, and the value is a set of field-value pairs.

**Common operations:**
```bash
HSET user:1 name "Alice" email "alice@example.com" age 30
HGET user:1 name                    # Get one field
HMGET user:1 name email             # Get multiple fields
HGETALL user:1                      # Get all fields and values
HINCRBY user:1 age 1                # Increment a numeric field
HDEL user:1 email                   # Delete a field
HEXISTS user:1 email                # Check if field exists
HLEN user:1                         # Number of fields
```

**When to use hashes:**
- Storing objects with multiple attributes (user profiles, product details, configuration).
- When you frequently need individual fields rather than the whole object (avoids serializing/deserializing the entire object on every access).
- Counters grouped by category: `HINCRBY stats:2024-01-15 page_views 1`.

**Memory advantage:** Small hashes (up to `hash-max-ziplist-entries` entries, default 128, with values under `hash-max-ziplist-value` bytes, default 64) are stored as ziplists, which are extremely memory-efficient. A hash with 100 small fields uses far less memory than 100 separate string keys.

## Streams

Streams are an append-only log data structure, added in Redis 5.0. They support consumer groups, making them suitable for event streaming and message processing.

**Common operations:**
```bash
XADD events * user_id 42 action "login" ip "10.0.0.1"  # Append entry (auto ID)
XLEN events                                              # Stream length
XRANGE events - +                                        # Read all entries
XRANGE events 1697000000000-0 +                          # Read from timestamp
XREAD COUNT 10 BLOCK 5000 STREAMS events $               # Read new entries (blocking)

# Consumer groups
XGROUP CREATE events mygroup $ MKSTREAM
XREADGROUP GROUP mygroup consumer-1 COUNT 10 BLOCK 5000 STREAMS events >
XACK events mygroup 1697000000001-0                      # Acknowledge processing
```

**When to use streams:**
- Event sourcing and audit logs.
- Real-time data pipelines (replacing Kafka for lower-volume use cases).
- Task distribution with consumer groups (each message delivered to one consumer in the group).
- Chat or messaging systems.

**Advantages over lists for messaging:** Streams support consumer groups (multiple consumers, each getting different messages), acknowledgment (at-least-once delivery), and persistent IDs that allow consumers to resume from where they left off after a crash.

## HyperLogLog

A probabilistic data structure that estimates the cardinality (count of unique elements) of a set using very little memory -- about 12 KB regardless of the number of elements.

**Common operations:**
```bash
PFADD visitors:2024-01-15 "user:1" "user:2" "user:3"
PFADD visitors:2024-01-15 "user:1" "user:4"  # Duplicate ignored
PFCOUNT visitors:2024-01-15                    # Approximate unique count: ~4
PFMERGE visitors:2024-01 visitors:2024-01-15 visitors:2024-01-16  # Merge counts
```

**When to use HyperLogLog:**
- Counting unique visitors, unique searches, unique events where exact precision is not needed.
- The standard error is 0.81%, which is acceptable for analytics and dashboards.
- When the cardinality is very high (millions or billions of unique elements) and storing the actual set would be impractical.

**Trade-off:** You cannot retrieve the individual members -- only the approximate count. If you need to check whether a specific element was seen, use a set or a Bloom filter instead.

## Bitmaps

Bitmaps are not a separate data type; they are string values manipulated at the bit level. Redis provides bit-level operations on strings, treating them as arrays of bits.

**Common operations:**
```bash
SETBIT user:1:features 0 1       # Enable feature flag 0
SETBIT user:1:features 3 1       # Enable feature flag 3
GETBIT user:1:features 3          # Check flag 3: returns 1
BITCOUNT user:1:features          # Count set bits: 2

# Daily active users (bit = user ID, one key per day)
SETBIT active:2024-01-15 42 1     # User 42 was active
SETBIT active:2024-01-15 99 1     # User 99 was active
BITCOUNT active:2024-01-15        # How many users were active

# Users active on BOTH days (bitwise AND)
BITOP AND active:both active:2024-01-15 active:2024-01-16
BITCOUNT active:both
```

**When to use bitmaps:**
- Feature flags per user (each bit position represents a feature).
- Daily/weekly active user tracking (memory: 1 million users = 125 KB per day).
- Boolean state tracking across large populations.

**Memory note:** Bitmaps are sparse-friendly only if the set bit positions are dense. Setting bit 10,000,000 on an otherwise empty bitmap allocates ~1.25 MB. For sparse data, consider a set or HyperLogLog instead.

## Choosing the Right Structure

| Need | Structure | Why |
|---|---|---|
| Cache a serialized object | String | Simple, universal |
| Store an object with individually accessible fields | Hash | Avoid full deserialize on partial reads |
| Queue or stack | List | O(1) push/pop at both ends |
| Track unique membership | Set | O(1) add/check, set operations |
| Rank or range by score | Sorted Set | O(log N) operations, ordered by score |
| Event log with consumer groups | Stream | Append-only, acknowledgment, resume |
| Approximate unique count | HyperLogLog | 12 KB for billions of uniques |
| Dense boolean flags | Bitmap | Bit-level operations on strings |

The key principle: use the most specific structure that fits your access pattern. Storing a JSON blob in a string and parsing it in application code works, but if you frequently update individual fields, a hash saves network round trips and CPU. If you need top-N queries, a sorted set avoids sorting in your application. Redis data structures push computation to the data, not the application.
