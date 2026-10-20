---
domain: dsa
topic: graph-shortest-path
title: "Graph Shortest Path Algorithms"
level: intermediate
tags: [dijkstra, bellman-ford, shortest-path, negative-weights]
related: [dsa/graphs-traversal, dsa/greedy, dsa/dynamic-programming-intro]
references:
  - https://en.wikipedia.org/wiki/graph_shortest_path
reviewed: false
last_reviewed: null
---

# Graph Shortest Path Algorithms

## What It Is
Shortest path algorithms find the path between vertices in a weighted graph that minimizes the total edge weight. There are three fundamental algorithms, each suited to different graph properties:

1. **Dijkstra's Algorithm**: Single-source shortest path for graphs with non-negative edge weights. The most commonly used.
2. **Bellman-Ford Algorithm**: Single-source shortest path that handles negative edge weights and detects negative cycles.
3. **Floyd-Warshall Algorithm**: All-pairs shortest path — finds shortest paths between every pair of vertices simultaneously.

Choosing the right algorithm depends on whether edges can be negative, whether you need single-source or all-pairs, and the density of the graph.

## How It Works

### Dijkstra's Algorithm
Greedy approach: always process the unvisited vertex with the smallest known distance. Once a vertex is processed, its shortest distance is finalized.

```
Graph (adjacency list):
A → B(1), C(4)
B → C(2), D(6)
C → D(3)
D → (none)

Source: A

Initialize: dist = {A:0, B:inf, C:inf, D:inf}
Priority Queue: [(0, A)]

Process A (dist=0):
  Update B: 0+1=1 < inf → dist[B]=1, push (1,B)
  Update C: 0+4=4 < inf → dist[C]=4, push (4,C)

Process B (dist=1):
  Update C: 1+2=3 < 4 → dist[C]=3, push (3,C)
  Update D: 1+6=7 < inf → dist[D]=7, push (7,D)

Process C (dist=3):
  Update D: 3+3=6 < 7 → dist[D]=6, push (6,D)

Process D (dist=6):
  No neighbors to update.

Final: dist = {A:0, B:1, C:3, D:6}
Paths: A→A(0), A→B(1), A→B→C(3), A→B→C→D(6)
```

Key invariant: When a vertex is popped from the priority queue, its distance is final. This works because all edge weights are non-negative — no future path through another vertex can be shorter.

### Bellman-Ford Algorithm
Relaxes all edges V-1 times. Each iteration guarantees that shortest paths using at most k edges are correct after k iterations.

```
Same graph, Source: A
Edges: (A,B,1), (A,C,4), (B,C,2), (B,D,6), (C,D,3)

Initialize: dist = {A:0, B:inf, C:inf, D:inf}

Iteration 1 (relax all edges):
  (A,B,1): 0+1=1 < inf → dist[B]=1
  (A,C,4): 0+4=4 < inf → dist[C]=4
  (B,C,2): 1+2=3 < 4 → dist[C]=3
  (B,D,6): 1+6=7 < inf → dist[D]=7
  (C,D,3): 3+3=6 < 7 → dist[D]=6

Iteration 2: No changes (already converged).

Iteration 3: No changes.

Final: dist = {A:0, B:1, C:3, D:6}
```

**Negative cycle detection**: After V-1 iterations, do one more pass. If any distance decreases, a negative cycle exists (reachable from the source), and shortest paths are undefined.

### Floyd-Warshall Algorithm
Dynamic programming approach. `dist[i][j]` represents the shortest path from i to j using only vertices 0..k as intermediate nodes.

```
Graph (adjacency matrix, inf for no edge):
     A    B    C    D
A  [ 0    1    4   inf]
B  [inf   0    2    6 ]
C  [inf  inf   0    3 ]
D  [inf  inf  inf   0 ]

For each intermediate vertex k:
  For each pair (i, j):
    dist[i][j] = min(dist[i][j], dist[i][k] + dist[k][j])

k=A: No improvement (A doesn't connect to anything new).
k=B: dist[A][C] = min(4, 0+1+2) = 3. dist[A][D] = min(inf, 0+1+6) = 7.
k=C: dist[A][D] = min(7, 3+3) = 6. dist[B][D] = min(6, 2+3) = 5.
k=D: No improvement.

Final matrix:
     A    B    C    D
A  [ 0    1    3    6 ]
B  [inf   0    2    5 ]
C  [inf  inf   0    3 ]
D  [inf  inf  inf   0 ]
```

## Time & Space Complexity

| Algorithm | Time | Space | Constraint |
|-----------|------|-------|-----------|
| Dijkstra (binary heap) | O((V + E) log V) | O(V + E) | Non-negative weights |
| Dijkstra (Fibonacci heap) | O(V log V + E) | O(V + E) | Non-negative weights |
| Dijkstra (dense, no heap) | O(V^2) | O(V) | Non-negative weights |
| Bellman-Ford | O(V * E) | O(V) | Any weights, detects negative cycles |
| Floyd-Warshall | O(V^3) | O(V^2) | Any weights (no negative cycles for correctness) |

**Why O((V+E) log V) for Dijkstra?** Each vertex is extracted from the priority queue once (V extractions, each O(log V)). Each edge causes at most one decrease-key or insertion (E operations, each O(log V)). Total: O((V+E) log V).

**Why O(VE) for Bellman-Ford?** V-1 iterations, each examining all E edges. This is slower than Dijkstra, but necessary to handle negative weights.

**Why O(V^3) for Floyd-Warshall?** Three nested loops over V vertices (intermediate vertex k, source i, destination j).

## When to Use

### Dijkstra's Algorithm
- **Default choice** for single-source shortest path when all edge weights are non-negative
- Works on both directed and undirected graphs
- Most interview shortest-path problems use Dijkstra
- Examples: network routing, GPS navigation, cheapest flights (positive costs)

### Bellman-Ford Algorithm
- When edges can have **negative weights** (currency exchange, cost reduction graphs)
- When you need to **detect negative cycles** (arbitrage detection in currency exchange)
- When the graph is given as an **edge list** (Bellman-Ford naturally iterates over edges)
- Simpler to implement than Dijkstra (no priority queue needed)
- SPFA (Shortest Path Faster Algorithm) is a queue-based optimization of Bellman-Ford that is faster in practice but has the same worst case

### Floyd-Warshall Algorithm
- When you need **all-pairs** shortest paths
- When V is small (V <= 400-500) — the O(V^3) is acceptable
- When the graph is given as an **adjacency matrix**
- Transitive closure (can vertex i reach vertex j?) is Floyd-Warshall with boolean OR instead of addition
- Examples: minimum-cost connections between all city pairs

### Decision Guide
| Condition | Algorithm |
|-----------|-----------|
| Non-negative weights, single source | Dijkstra |
| Negative weights possible, single source | Bellman-Ford |
| Need all-pairs, V is small | Floyd-Warshall |
| Need all-pairs, V is large, non-negative weights | Run Dijkstra V times: O(V(V+E) log V) |
| Need all-pairs, negative weights, V is large | Johnson's algorithm (Bellman-Ford + Dijkstra): O(V(V+E) log V + VE) |

## Common Patterns & Problems

### Pattern 1: Shortest Path in Weighted Graph
**Network Delay Time**: Given a network of n nodes and weighted directed edges, find the time for a signal to reach all nodes from source k. Run Dijkstra from k, answer is max(dist[v]) for all v. If any node is unreachable, return -1.
- Complexity: O((V + E) log V)

### Pattern 2: Shortest Path with Constraints
**Cheapest Flights Within K Stops**: Find cheapest flight from src to dst with at most K stops. Modified Bellman-Ford with K+1 iterations (not V-1). At each iteration, relax all edges using distances from the previous iteration to avoid using more stops than allowed.
- Key insight: Use a copy of the distance array from the previous iteration to prevent "cascading" relaxations within one round.
- Complexity: O(K * E)

### Pattern 3: Modified Dijkstra
**Path with Maximum Probability**: Instead of minimizing sum of weights, maximize product of probabilities. Use a max-heap. Relax: if dist[u] * prob(u,v) > dist[v], update.
- Key insight: Dijkstra's framework extends to any problem where the "distance" function is monotonically non-decreasing along paths.

**Swim in Rising Water**: Grid where each cell has an elevation. Find a path from top-left to bottom-right minimizing the maximum elevation along the path. Dijkstra where "distance" is max(dist[u], elevation[v]).
- Complexity: O(n^2 log n) for n x n grid.

### Pattern 4: Multi-Source Shortest Path
**01-BFS**: When edge weights are only 0 or 1, use a deque instead of a priority queue. Push weight-0 edges to the front, weight-1 edges to the back. O(V + E).

**Multi-source BFS**: For unweighted graphs, BFS from multiple sources simultaneously. Initialize the queue with all source nodes at distance 0. Example: finding the nearest 0 for each cell in a binary matrix.

### Pattern 5: Negative Cycle Detection
**Arbitrage Detection**: Given currency exchange rates, detect if you can make a profit by a cycle of exchanges. Model as a graph with edge weight = -log(rate). A negative cycle in this graph means an arbitrage opportunity. Run Bellman-Ford.

### Pattern 6: Shortest Path Reconstruction
To reconstruct the path, maintain a `parent` array. When relaxing edge (u, v), set `parent[v] = u`. After Dijkstra/Bellman-Ford completes, trace back from destination to source using parent pointers.

```
parent = {A: None, B: A, C: B, D: C}
Path to D: D ← C ← B ← A → reverse → A → B → C → D
```

## Common Mistakes

1. **Using Dijkstra with negative edges**: Dijkstra assumes that once a vertex is processed, its distance is final. Negative edges can invalidate this — a longer path might become shorter after passing through a negative edge. The algorithm silently gives wrong answers.

2. **Not handling disconnected vertices**: If a vertex is unreachable, its distance remains infinity. Check for this before using the distance.

3. **Processing already-visited nodes in Dijkstra**: Without a visited set, the same vertex can be processed multiple times from stale priority queue entries. Either use a visited set and skip reprocessing, or use a decrease-key operation.

4. **Floyd-Warshall self-loop initialization**: `dist[i][i]` should be 0 (or the weight of a self-loop if one exists). Initializing it to infinity breaks the algorithm.

5. **Floyd-Warshall loop order**: The intermediate vertex k MUST be the outermost loop. The order is k, then i, then j. Putting k anywhere else produces wrong results.

6. **Bellman-Ford iteration count**: V-1 iterations are needed, not V or E. After V-1 iterations, if any edge can still be relaxed, a negative cycle exists.

7. **Integer overflow with infinity**: When distances are initialized to infinity and you add edge weights, the sum can overflow. Use a sentinel check: if `dist[u] == INF`, skip relaxation of edges from u.

8. **Priority queue with lazy deletion**: If you push updated distances without removing the old entry, you must skip nodes when popped if their distance doesn't match the current known shortest. Forgetting this check leads to incorrect processing.

## Key Takeaways

- **Dijkstra** is the workhorse for single-source shortest path with non-negative weights. Use a min-heap. O((V+E) log V).
- **Bellman-Ford** is needed when edges can be negative. It's slower (O(VE)) but more general. Its negative-cycle detection ability is uniquely valuable.
- **Floyd-Warshall** solves all-pairs shortest paths in O(V^3). Simple to implement (three nested loops), but only feasible for small V.
- The choice between algorithms is almost always determined by two questions: (1) Are there negative weights? (2) Do you need single-source or all-pairs?
- Many interview problems are "modified Dijkstra" — same framework but with a different notion of distance (max instead of sum, product instead of sum, constraints on number of stops).
