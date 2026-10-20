---
domain: databases
topic: replication
title: "Database Replication"
level: intermediate
tags: [replication, consistency, distributed-systems, high-availability]
related: [databases/partitioning, databases/transactions, databases/nosql-overview]
references:
  - https://en.wikipedia.org/wiki/Replication_(computing)
  - https://en.wikipedia.org/wiki/Consistency_model
reviewed: false
last_reviewed: null
---

# Database Replication

Replication is the process of maintaining copies of the same data on multiple database servers. It serves three primary goals: **high availability** (the system continues operating if a server fails), **read scalability** (distributing read queries across replicas), and **geographic locality** (placing data close to users). Each replication strategy makes different trade-offs between consistency, availability, and complexity.

## Single-Leader Replication

In single-leader (also called primary-replica or master-slave) replication, one node is designated the **leader** (primary). All writes go to the leader, which then propagates changes to **follower** (replica) nodes.

### How It Works

1. A client sends a write to the leader.
2. The leader writes the change to its local storage.
3. The leader sends the change to all followers via a **replication log** (WAL in PostgreSQL, binlog in MySQL).
4. Each follower applies the change to its local copy.

Reads can go to either the leader or any follower. Writes must always go to the leader.

### Synchronous vs. Asynchronous Replication

**Synchronous replication**: The leader waits for at least one follower to confirm it has received and written the change before acknowledging the write to the client. This guarantees the follower has an up-to-date copy, but increases write latency.

**Asynchronous replication**: The leader acknowledges the write immediately after writing locally, without waiting for followers. This is faster but means followers may lag behind, and data can be lost if the leader crashes before replication completes.

**Semi-synchronous** is a common middle ground: one follower is synchronous (guaranteeing at least one up-to-date replica), while the rest are asynchronous.

### Failover

When the leader becomes unavailable, a follower must be promoted to become the new leader. This process, called **failover**, can be automatic or manual.

Automatic failover involves:
1. **Detection**: A monitoring system determines the leader has failed (typically via missed heartbeats).
2. **Election**: A follower is chosen as the new leader, usually the one with the most up-to-date data.
3. **Reconfiguration**: Clients and other followers are redirected to the new leader.

Failover is fraught with potential problems:
- **Split-brain**: If the old leader comes back online thinking it is still the leader, two nodes accept writes, causing data divergence.
- **Data loss**: With asynchronous replication, the new leader may be missing some writes from the old leader.
- **Stale reads**: Clients reading from followers that have not yet received the latest writes from the new leader.

### Replication Lag

In asynchronous replication, followers may be seconds (or even minutes) behind the leader. This creates several consistency problems:

**Read-your-writes inconsistency**: A user writes data and then immediately reads it, but the read goes to a follower that has not yet received the write. The user sees stale data.

**Solutions**:
- Read from the leader for data the user recently modified.
- Track the replication position; only read from followers that have caught up to that position.
- Route reads through the leader for a brief period after writes.

**Monotonic read inconsistency**: A user makes two successive reads that hit different followers at different lag levels, seeing data go "backward in time."

**Solution**: Pin each user's reads to a single follower (e.g., using a hash of their user ID).

## Multi-Leader Replication

In multi-leader (also called multi-master) replication, multiple nodes accept writes. Each leader replicates its changes to all other leaders.

### Use Cases

- **Multi-datacenter operation**: Each datacenter has a leader, reducing write latency for local users.
- **Offline operation**: Applications that work offline (e.g., calendar apps) effectively use each device as a leader that syncs when connectivity returns.
- **Collaborative editing**: Multiple users editing the same document simultaneously.

### Conflict Resolution

The central challenge of multi-leader replication is handling write conflicts: what happens when two leaders concurrently modify the same record?

**Last-writer-wins (LWW)**: Each write gets a timestamp; the write with the latest timestamp is kept. Simple but lossy; earlier writes are silently discarded.

**Merge values**: For some data types, conflicts can be automatically merged. For example, adding items to a set can merge by taking the union.

**Custom resolution logic**: The application provides a conflict handler that is called when a conflict is detected. This can present the conflict to the user (as in Google Docs) or apply domain-specific rules.

**Conflict-free Replicated Data Types (CRDTs)**: Data structures designed to be merged automatically without conflicts. Examples include grow-only counters, add-wins sets, and last-writer-wins registers. They work well for specific use cases but do not cover all data models.

### Topology

Multi-leader replication can be arranged in different topologies:
- **Circular**: Each leader forwards writes to the next in a ring.
- **Star**: One central leader distributes to all others.
- **All-to-all**: Every leader sends writes to every other leader.

All-to-all is the most fault-tolerant but can suffer from ordering issues where writes arrive out of causal order.

## Leaderless Replication

In leaderless replication (used by Dynamo-style systems like Apache Cassandra and Amazon DynamoDB), there is no designated leader. Any node can accept reads and writes.

### Read and Write Quorums

To ensure consistency, leaderless systems use **quorums**. If there are **n** replicas:
- Write to at least **w** nodes.
- Read from at least **r** nodes.
- As long as **w + r > n**, at least one node in a read quorum participated in the most recent write, so the reader is guaranteed to see the latest value.

A common configuration is `n=3, w=2, r=2`. This tolerates one unavailable node for both reads and writes.

### Read Repair and Anti-Entropy

When a read quorum returns conflicting values from different nodes, two mechanisms help restore consistency:

**Read repair**: When a read detects a stale value from one node, the client (or a coordinator) writes the current value back to that node.

**Anti-entropy process**: A background process continuously compares data between replicas and copies missing data where needed.

### Sloppy Quorums and Hinted Handoff

When enough nodes are unavailable to form a strict quorum, a **sloppy quorum** allows writes to proceed by writing to nodes that are not normally responsible for that data. These writes are later transferred to the correct nodes via **hinted handoff** when they become available.

Sloppy quorums improve availability at the cost of potentially weaker consistency guarantees.

## Consistency Models

Different replication strategies provide different consistency guarantees:

**Strong consistency (linearizability)**: Every read returns the most recent write. This is the strongest guarantee but requires coordination (typically synchronous replication or consensus protocols like Raft/Paxos).

**Sequential consistency**: All operations appear to occur in some global total order, and each client's operations appear in the order they were issued.

**Causal consistency**: Operations that are causally related appear in the correct order, but concurrent operations may appear in any order.

**Eventual consistency**: If no new writes occur, all replicas will eventually converge to the same value. No guarantee about how quickly or in what order.

## Practical Considerations

### Monitoring Replication Lag

Replication lag should be continuously monitored. In PostgreSQL:

```sql
-- On the primary: check replication status
SELECT client_addr, state, sent_lsn, write_lsn, flush_lsn, replay_lsn,
       (sent_lsn - replay_lsn) AS replication_lag
FROM pg_stat_replication;
```

Set alerts when lag exceeds acceptable thresholds (e.g., 30 seconds for non-critical reads, near zero for financial transactions).

### Choosing a Replication Strategy

- **Single-leader**: The simplest and most common choice. Use it unless you have a specific reason not to.
- **Multi-leader**: Use when you need writes in multiple datacenters or offline capability. Accept the complexity of conflict resolution.
- **Leaderless**: Use when you need high availability and can tolerate eventual consistency. Common in NoSQL systems.

### Replication and Backups

Replication is **not a backup strategy**. If a destructive command (`DROP TABLE`) is executed on the leader, it is replicated to all followers. Backups (point-in-time recovery, pg_dump, etc.) are still essential alongside replication.

The right replication strategy depends on your application's requirements for consistency, availability, and latency. Most applications do well with single-leader asynchronous replication combined with careful handling of read-your-writes consistency for the specific paths where it matters.
