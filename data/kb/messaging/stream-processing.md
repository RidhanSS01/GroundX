---
domain: messaging
topic: stream-processing
title: "Stream Processing Fundamentals"
level: intermediate
tags: [stream-processing, windowing, watermarks, kafka-streams, flink]
related: [messaging/kafka-fundamentals, messaging/event-driven-architecture, messaging/delivery-guarantees]
references:
  - https://en.wikipedia.org/wiki/Stream_processing
reviewed: false
last_reviewed: null
---

# Stream Processing Fundamentals

Stream processing is the continuous computation of results as data arrives, rather than waiting for a complete dataset before beginning analysis. Where batch processing operates on bounded datasets ("process yesterday's logs"), stream processing operates on unbounded streams ("compute rolling averages as events arrive"). This distinction has profound implications for architecture, correctness, and the kinds of questions you can answer in real time.

## Batch vs Stream Processing

Batch processing collects data over a period, then processes it all at once. It is simpler to reason about because the input is finite and complete. MapReduce, Spark batch jobs, and nightly ETL pipelines are batch processing.

Stream processing handles data as it arrives. The input is potentially infinite. Results are emitted continuously or on demand. Kafka Streams, Apache Flink, Apache Spark Structured Streaming, and Amazon Kinesis Data Analytics are stream processing frameworks.

The boundary between batch and stream has blurred. Many modern systems treat batch as a special case of streaming (a bounded stream). Flink, for instance, can process both bounded and unbounded datasets with the same API. This unification, often called the **Kappa architecture**, simplifies systems that previously maintained separate batch and streaming pipelines (the **Lambda architecture**).

## Event Time vs Processing Time

A critical concept in stream processing is the distinction between **event time** and **processing time**.

**Event time** is when the event actually occurred (e.g., when the user clicked the button). It is embedded in the event itself as a timestamp.

**Processing time** is when the event is processed by the stream processor. This is always later than event time, and the delay varies depending on network latency, buffer sizes, and processing backlogs.

Using processing time is simpler but produces inconsistent results. If processing slows down due to a backlog, events from different real-world time periods get mixed together. A five-minute window in processing time might contain events that actually occurred over twenty minutes.

Using event time produces deterministic results that accurately reflect when things happened, but requires handling **out-of-order events** and **late arrivals**, which makes the programming model more complex.

```
Event time:      10:00  10:01  10:02  10:03  10:04
Events created:    A      B      C      D      E

Processing time: 10:02  10:03  10:02  10:05  10:04
Events arrive:     A      B      C      D      E

Note: C arrives before B (out of order)
      D arrives 2 minutes late
```

## Windowing

Since streams are unbounded, you cannot compute an aggregate (like a count or average) over "all the data." Instead, you partition the stream into finite chunks called **windows** and compute aggregates within each window.

### Tumbling Windows

Tumbling windows are fixed-size, non-overlapping time intervals. Every event belongs to exactly one window.

```
|  Window 1  |  Window 2  |  Window 3  |
|  00-05 min |  05-10 min |  10-15 min |
| A B C D E  | F G H I    | J K L      |
```

Use case: "Count the number of orders per five-minute interval." Each five-minute window produces one count, and no order is counted in more than one window.

Tumbling windows are the simplest and most commonly used window type.

### Hopping Windows (Sliding with Fixed Hop)

Hopping windows have a fixed size but advance by a smaller step (the "hop"). Windows overlap, so each event can appear in multiple windows.

```
Window size: 10 min, Hop: 5 min

|  Window 1: 00-10 min  |
       |  Window 2: 05-15 min  |
              |  Window 3: 10-20 min  |
```

Use case: "Compute a 10-minute moving average, updated every 5 minutes." Each window covers 10 minutes of data, and a new window starts every 5 minutes.

When the hop equals the window size, a hopping window degenerates into a tumbling window.

### Sliding Windows

Sliding windows are defined by a maximum time difference between any two events in the window. A new window is created for every event, containing all events within the specified duration before it. Unlike tumbling and hopping windows, sliding windows are not aligned to the clock.

Use case: "Alert if more than 100 failed login attempts occur within any 10-minute period." Unlike a tumbling window, which might split a burst of failures across a window boundary and miss the threshold, a sliding window catches it regardless of when the burst starts.

### Session Windows

Session windows group events by activity sessions, with gaps between sessions defined by an **inactivity timeout**. A session window opens when an event arrives and closes when no event arrives for the specified timeout duration.

```
Timeout: 5 min

User A: [click] [click] [click]    ...5 min gap...    [click] [click]
        |--- Session 1 -------|                        |-- Session 2 --|
```

Use case: "Compute the duration and page count of each user's browsing session." Session windows naturally align with user behavior patterns rather than arbitrary time intervals.

Session windows are the most complex to implement because their boundaries depend on the data itself, not on fixed time intervals.

## Watermarks

In event-time processing, the stream processor needs to know when a window is "complete" enough to emit results. Since events can arrive out of order, the processor cannot simply wait for the window's end time to pass in processing time. It needs a mechanism to estimate how far it has progressed through event time.

A **watermark** is a timestamp that asserts "all events with event time less than this watermark have arrived." When a watermark passes the end of a window, the processor considers the window complete and emits results.

```
Events arriving (event time):  10:03, 10:01, 10:05, 10:02, 10:07
Current watermark:              10:00  10:00  10:01  10:01  10:02
(Watermark = min event time - allowed lateness)

When watermark reaches 10:05, window [10:00-10:05) is considered complete.
```

Watermark generation strategies include:

- **Perfect watermarks**: Based on knowledge of the source (e.g., reading from a sorted file). No late data, but rare in practice.
- **Heuristic watermarks**: Based on observed event timestamps minus an allowed lateness. Practical but may be wrong: events arriving after the watermark has passed their window are "late."

The allowed lateness is a trade-off between completeness and timeliness. A generous allowed lateness means fewer late events but higher latency before results are emitted.

## Handling Late Arrivals

Even with watermarks, some events arrive after their window's watermark has passed. The stream processor must decide what to do with them.

**Drop late events**: Simple, but loses data. Acceptable for approximate analytics but not for billing or financial systems.

**Emit updated results**: When a late event arrives, recompute and re-emit the window's result. This is called a **retraction** or **refinement**. The downstream consumer must handle updated results, replacing or amending previous outputs.

**Side output for late data**: Route late events to a separate stream for manual processing, alerting, or batch correction. This is useful when the primary stream must produce timely results but completeness must also be eventually guaranteed.

Flink supports all three strategies through its allowed-lateness and side-output mechanisms. Kafka Streams uses grace periods on windows and suppression to control when results are emitted.

## Stateful Stream Processing

Many stream operations require state: counting events per key, computing running averages, joining two streams, or detecting patterns. **Stateful stream processing** means the processor maintains state across events, and this state must survive failures.

State management is the core challenge. Options include:

**In-memory state with checkpointing**: The processor keeps state in memory (fast) and periodically writes snapshots to durable storage (for recovery). Flink uses this approach with its distributed snapshot algorithm based on Chandy-Lamport. On failure, the processor restores from the last checkpoint and replays events from that point.

**Embedded state stores**: Kafka Streams uses RocksDB, an embedded key-value store, for local state backed by changelog topics in Kafka. If a processor instance fails, the new instance rebuilds state by replaying the changelog topic.

State size matters. If state fits in memory, processing is fast. If it exceeds memory and spills to disk, performance degrades. For very large state (terabytes), you may need to partition the data more finely or use an external state store.

## Kafka Streams vs Apache Flink

Two of the most popular stream processing frameworks take fundamentally different architectural approaches.

### Kafka Streams

Kafka Streams is a Java library (not a standalone cluster) that builds stream processing applications on top of Kafka. Your application is a standard Java process that reads from and writes to Kafka topics. Scaling is achieved by running more instances of your application; Kafka's consumer group protocol distributes partitions among instances.

Advantages: No separate cluster to manage. Deploys like any other application (Docker, Kubernetes, plain JVM). Simple operational model. Tightly integrated with Kafka.

Limitations: Only reads from and writes to Kafka (other sources/sinks require connectors). Processing parallelism is bounded by the number of input partitions. Less sophisticated than Flink for complex event processing.

### Apache Flink

Flink is a distributed stream processing framework with its own cluster runtime (JobManager, TaskManagers). It supports complex event processing, flexible windowing, and processing both bounded and unbounded data with the same API.

Advantages: Rich windowing and event-time support. Exactly-once state consistency through distributed snapshots. Can read from and write to many systems (Kafka, databases, filesystems, etc.). Handles very large state efficiently.

Limitations: Requires a Flink cluster (operational complexity). Heavier deployment footprint. Steeper learning curve.

**Choose Kafka Streams** when your input and output are Kafka topics, your processing is relatively straightforward (filter, map, aggregate, join), and you want minimal operational overhead.

**Choose Flink** when you need complex event processing, sophisticated windowing, non-Kafka sources/sinks, very large state, or exactly-once processing with external systems.

## Practical Considerations

**Scaling stream processors** requires thinking about partitioning. Most frameworks partition data by key (like Kafka's partition key), and each key's events are processed by one instance. Hot keys (a single key with disproportionate traffic) create bottlenecks that cannot be resolved by adding more instances.

**Backpressure** occurs when a stream processor cannot keep up with its input rate. Good frameworks propagate backpressure upstream (slowing the source) rather than dropping events or buffering unboundedly. Flink has built-in backpressure propagation. Kafka Streams handles it naturally because consumers control their own read rate.

**Testing stream processing** is harder than testing batch jobs because time, ordering, and state introduce additional dimensions. Use framework-provided test utilities (Kafka Streams' TopologyTestDriver, Flink's test harnesses) to write deterministic tests with controlled time progression.
