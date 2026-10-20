---
domain: caching
topic: distributed-caching
title: "Distributed Caching"
level: intermediate
tags: [distributed-cache, consistent-hashing, redis-cluster, sentinel, partitioning, cache-coherence]
related: [caching/redis-data-structures, caching/redis-persistence, caching/cache-invalidation]
references:
  - https://en.wikipedia.org/wiki/Distributed_cache
reviewed: false
last_reviewed: null
---

# Distributed Caching

## Why Distribute a Cache?

A single cache server has hard limits: the amount of RAM on one machine, the throughput of one CPU, and a single point of failure. Distributed caching spreads data across multiple nodes to overcome these limits. It provides more memory capacity, higher throughput through parallelism, and resilience against individual node failures.

But distribution introduces complexity. You must decide how to partition data across nodes, how to handle node failures and additions, and how to maintain consistency. Every distributed caching architecture is a set of trade-offs among these concerns.

## Consistent Hashing

The fundamental question in distributed caching is: given a key, which node stores it? The simplest approach is modular hashing: `node = hash(key) % num_nodes`. This works until you add or remove a node, at which point almost every key maps to a different node, causing a massive cache miss storm.

Consistent hashing solves this problem. Instead of mapping keys to node indices, it maps both keys and nodes onto a ring (a circular hash space from 0 to 2^32 - 1). Each key is assigned to the first node encountered when walking clockwise around the ring from the key's hash position.

**How it works:**

1. Hash each node's identifier to one or more positions on the ring. Each position is called a virtual node (vnode).
2. To find which node owns a key, hash the key and walk clockwise until you hit a vnode.
3. When a node is added, it takes ownership of a portion of the ring. Only the keys in that portion need to be remapped.
4. When a node is removed, its keys shift to the next node clockwise. Only that node's keys are affected.

**Virtual nodes:** Real-world consistent hashing uses virtual nodes to improve balance. Each physical node is represented by many (e.g., 150) virtual nodes scattered around the ring. Without virtual nodes, a small number of physical nodes can lead to very uneven key distribution. Virtual nodes smooth the distribution.

```python
import hashlib

class ConsistentHashRing:
    def __init__(self, nodes, vnodes_per_node=150):
        self.ring = {}
        self.sorted_keys = []
        for node in nodes:
            for i in range(vnodes_per_node):
                vnode_key = f"{node}:{i}"
                hash_val = int(hashlib.md5(vnode_key.encode()).hexdigest(), 16)
                self.ring[hash_val] = node
                self.sorted_keys.append(hash_val)
        self.sorted_keys.sort()

    def get_node(self, key):
        hash_val = int(hashlib.md5(key.encode()).hexdigest(), 16)
        # Binary search for the first ring position >= hash_val
        import bisect
        idx = bisect.bisect_left(self.sorted_keys, hash_val)
        if idx == len(self.sorted_keys):
            idx = 0  # Wrap around the ring
        return self.ring[self.sorted_keys[idx]]
```

**Impact of node changes:** With N nodes and good virtual node distribution, adding or removing a node remaps approximately 1/N of all keys. Compare this to modular hashing, where nearly all keys are remapped.

## Client-Side Sharding

The simplest distributed caching architecture puts the routing logic in the client. Each application instance uses consistent hashing (or a similar algorithm) to determine which cache node to contact for a given key.

**Advantages:**
- No additional infrastructure. No proxy, no coordinator.
- Low latency: the client connects directly to the right node.

**Disadvantages:**
- Every client must have the same view of the node list. If one client thinks there are 3 nodes and another thinks there are 4, they will disagree on key ownership.
- Adding or removing nodes requires updating every client.
- No automatic failover. If a node goes down, the client must detect this and reroute, which complicates application code.

Client-side sharding works well for simple setups with a stable node count and applications that can tolerate occasional cache misses during topology changes.

## Redis Cluster

Redis Cluster is Redis's built-in solution for distributed caching and data partitioning. It partitions data across multiple Redis nodes using a fixed hash slot scheme.

**Hash slots:** Redis Cluster divides the keyspace into 16,384 hash slots. Each key is assigned to a slot using the formula `CRC16(key) % 16384`. Each master node in the cluster is responsible for a subset of these slots.

**Architecture:**
- A minimum Redis Cluster has 3 master nodes, each owning a portion of the 16,384 hash slots.
- Each master can have one or more replicas for failover.
- Nodes communicate via a gossip protocol (the cluster bus) to share state, detect failures, and coordinate slot migration.

**Automatic failover:** When a master fails and a majority of masters agree it is unreachable (after the configured timeout), the cluster promotes one of its replicas to master. This happens automatically without human intervention. The failover typically completes within a few seconds.

**Resharding:** You can move hash slots between nodes to rebalance the cluster. During migration, keys in the moving slot are redirected to the correct node using `MOVED` and `ASK` redirections that the client handles transparently (with a cluster-aware client library).

```bash
# Create a cluster with 3 masters and 3 replicas
redis-cli --cluster create \
    node1:6379 node2:6379 node3:6379 \
    node4:6379 node5:6379 node6:6379 \
    --cluster-replicas 1

# Check cluster status
redis-cli cluster info
redis-cli cluster nodes
```

**Multi-key operations:** Redis Cluster restricts multi-key operations (like `MGET`, `SUNION`, or transactions) to keys that reside in the same hash slot. To force keys into the same slot, use hash tags: the substring between `{` and `}` in a key is used for hash slot computation.

```bash
# These two keys hash to the same slot because of the {user:1} tag
SET {user:1}:name "Alice"
SET {user:1}:email "alice@example.com"
MGET {user:1}:name {user:1}:email   # Works: same slot
```

**Trade-offs of Redis Cluster:**
- Horizontal scaling of both memory and throughput.
- Automatic failover with replica promotion.
- But: multi-key operations are limited. No support for databases other than DB 0. Cluster management adds operational complexity. Client libraries must be cluster-aware.

## Redis Sentinel

Redis Sentinel provides high availability for a non-clustered Redis setup. It does not partition data; instead, it monitors a master-replica topology and performs automatic failover.

**How Sentinel works:**

1. Multiple Sentinel processes (at least 3 for quorum) monitor a Redis master and its replicas.
2. If the master becomes unreachable, Sentinels agree via quorum that the master is down.
3. Sentinels elect a new master from the available replicas.
4. Sentinels reconfigure the remaining replicas to replicate from the new master.
5. Client libraries that support Sentinel query the Sentinel for the current master address on connection.

```bash
# sentinel.conf
sentinel monitor mymaster 10.0.0.1 6379 2   # Monitor master; quorum of 2
sentinel down-after-milliseconds mymaster 5000
sentinel failover-timeout mymaster 60000
sentinel parallel-syncs mymaster 1
```

**Sentinel vs. Cluster:**

| Feature | Sentinel | Cluster |
|---|---|---|
| Data partitioning | No (single master) | Yes (16,384 hash slots) |
| Max memory | One server's RAM | Sum of all masters' RAM |
| Max throughput | One server's CPU | Sum of all masters' CPU |
| Automatic failover | Yes | Yes |
| Multi-key operations | Full support | Same-slot only |
| Operational complexity | Lower | Higher |

**When to use Sentinel:** Your dataset fits in one server's memory, and you need high availability without the complexity of a full cluster. Sentinel is simpler to operate and supports all Redis commands without restrictions.

**When to use Cluster:** Your dataset exceeds one server's RAM, or your throughput exceeds one server's capacity. You need horizontal scaling.

## Partition Tolerance and the CAP Theorem

In distributed systems, the CAP theorem states you can guarantee at most two of Consistency, Availability, and Partition tolerance. Since network partitions are inevitable, the real choice is between consistency and availability during a partition.

**Redis Cluster's stance:** Redis Cluster prioritizes availability and partition tolerance. During a network partition, the partition with a majority of masters continues operating. Writes to the minority partition may be lost if a failover happens on the majority side. This means Redis Cluster provides **eventual consistency**, not strong consistency.

**Specific consistency risks:**

- **Asynchronous replication:** Redis replicates writes to replicas asynchronously. If a master acknowledges a write and crashes before the replica receives it, the write is lost when the replica is promoted.
- **Split-brain:** In rare network partition scenarios, both sides of a partition might briefly accept writes. The `WAIT` command can mitigate this by waiting for a write to reach a specified number of replicas before acknowledging, but it trades latency for durability and does not make Redis strongly consistent.

```bash
# Wait for write to reach at least 1 replica within 100ms
SET key value
WAIT 1 100
```

**Practical guidance:** Treat Redis as an eventually consistent system. Do not use it as the sole store for data that requires strong consistency guarantees. For caching, eventual consistency is usually acceptable. For primary data, combine Redis with a strongly consistent database.

## Cache Coherence in Multi-Tier Architectures

When you have both a local in-process cache (like a hash map in your application) and a distributed cache (like Redis), maintaining coherence between tiers is a challenge.

**Common multi-tier setup:**
```
Request --> L1 (in-process, microseconds) --> L2 (Redis, ~1ms) --> Database (~10ms)
```

**Coherence strategies:**

1. **Short TTL on L1.** The in-process cache has a very short TTL (e.g., 5-10 seconds). This limits staleness without requiring active invalidation. Simple but bounded staleness.

2. **Pub/sub invalidation.** When a write happens, publish an invalidation message to a Redis pub/sub channel. All application instances subscribe and evict the key from their L1 cache. This reduces the staleness window to the pub/sub delivery time (typically milliseconds).

3. **Redis client-side caching (tracking).** Redis 6+ supports server-assisted client caching. The client tells Redis which keys it has cached locally, and Redis sends invalidation notifications when those keys change. This is the most precise approach.

```bash
# Redis 6+ client-side caching protocol
CLIENT TRACKING ON REDIRECT <client-id>
# When a tracked key changes, Redis sends an invalidation message
```

4. **Versioned keys.** Include a version number or timestamp in cache keys. When the data changes, increment the version. Old keys are never invalidated; they simply expire via TTL. This avoids the invalidation problem entirely at the cost of temporarily storing multiple versions.

**Choosing a coherence strategy depends on your tolerance for staleness:** if 10 seconds of staleness is acceptable, short TTL on L1 is sufficient. If sub-second coherence is needed, use pub/sub or Redis tracking. If you can tolerate temporary memory overhead, versioned keys are simple and reliable.

## Practical Deployment Considerations

1. **Network proximity.** Place your cache nodes in the same availability zone as your application servers to minimize round-trip time.
2. **Memory headroom.** Leave at least 30% free memory on each Redis node for copy-on-write during persistence and for fragmentation.
3. **Connection pooling.** Redis connections are cheap to create but expensive to manage at scale. Use connection pools with appropriate sizing.
4. **Monitoring.** Track `connected_clients`, `used_memory`, `evicted_keys`, `keyspace_hits`, `keyspace_misses`, and `instantaneous_ops_per_sec` at minimum.
5. **Failure testing.** Regularly test failover by killing master nodes. Verify that your application handles redirections and reconnections gracefully.
