---
domain: dsa
topic: graph-mst
title: "Minimum Spanning Tree"
level: intermediate
tags: [minimum-spanning-tree, kruskal, prim, cut-property]
related: [dsa/graphs-representation, dsa/greedy, dsa/disjoint-set]
references:
  - https://en.wikipedia.org/wiki/graph_mst
reviewed: false
last_reviewed: null
---

# Minimum Spanning Tree

## What It Is
A **spanning tree** of a connected, undirected graph is a subgraph that includes all vertices and is a tree (connected, acyclic). A **minimum spanning tree (MST)** is the spanning tree whose total edge weight is minimized.

Key properties:
- An MST of a graph with V vertices has exactly V-1 edges.
- An MST is not necessarily unique — multiple MSTs can exist if the graph has edges with equal weights.
- MST exists only for connected graphs. For disconnected graphs, you get a minimum spanning forest.

Two classic algorithms find the MST:
1. **Kruskal's Algorithm**: Sort all edges by weight, add them greedily if they don't form a cycle (uses Union-Find).
2. **Prim's Algorithm**: Grow the tree from a starting vertex, always adding the cheapest edge connecting the tree to a non-tree vertex (uses a priority queue).

Both are greedy algorithms justified by the **cut property**.

## How It Works

### The Cut Property
A **cut** is a partition of vertices into two non-empty sets. A **crossing edge** crosses the cut (one endpoint in each set). The cut property states: for any cut, the minimum-weight crossing edge must be in some MST. This is the theoretical foundation for both Kruskal's and Prim's.

### Kruskal's Algorithm
1. Sort all edges by weight.
2. For each edge (in sorted order): if it connects two different components, add it to the MST. Use Union-Find to track components.
3. Stop when V-1 edges are added.

```
Graph:
A --1-- B
|       |
4       2
|       |
C --3-- D --5-- E
    |
    6
    |
    F

Sorted edges: (A,B,1), (B,D,2), (C,D,3), (A,C,4), (D,E,5), (C,F,6)

Step 1: (A,B,1) → A,B in different sets → add. Components: {A,B}, {C}, {D}, {E}, {F}
Step 2: (B,D,2) → B,D different → add. Components: {A,B,D}, {C}, {E}, {F}
Step 3: (C,D,3) → C,D different → add. Components: {A,B,C,D}, {E}, {F}
Step 4: (A,C,4) → A,C same component → SKIP (would create cycle)
Step 5: (D,E,5) → D,E different → add. Components: {A,B,C,D,E}, {F}
Step 6: (C,F,6) → C,F different → add. Components: {A,B,C,D,E,F}

MST edges: (A,B,1), (B,D,2), (C,D,3), (D,E,5), (C,F,6)
Total weight: 1+2+3+5+6 = 17
V-1 = 5 edges. Done.
```

### Prim's Algorithm
1. Start from any vertex. Initialize a priority queue with all edges from the starting vertex.
2. Extract the minimum-weight edge. If it connects to an unvisited vertex, add it to the MST and push all edges from the new vertex.
3. Repeat until all vertices are visited.

```
Same graph, start at A.

Initialize: visited={A}, PQ=[(A,B,1), (A,C,4)]

Extract (A,B,1): B not visited. Add edge. visited={A,B}. Push (B,D,2).
PQ: [(B,D,2), (A,C,4)]

Extract (B,D,2): D not visited. Add edge. visited={A,B,D}. Push (D,C,3), (D,E,5).
PQ: [(D,C,3), (A,C,4), (D,E,5)]

Extract (D,C,3): C not visited. Add edge. visited={A,B,C,D}. Push (C,F,6).
PQ: [(A,C,4), (D,E,5), (C,F,6)]

Extract (A,C,4): C already visited. SKIP.

Extract (D,E,5): E not visited. Add edge. visited={A,B,C,D,E}.
PQ: [(C,F,6)]

Extract (C,F,6): F not visited. Add edge. visited={A,B,C,D,E,F}.

MST: same as Kruskal's. Total weight: 17.
```

### Union-Find (Disjoint Set Union) for Kruskal's
Union-Find supports two operations:
- **Find(x)**: Return the root representative of x's set. Use path compression (point every node directly at the root during find) for near-O(1) amortized.
- **Union(x, y)**: Merge the sets containing x and y. Use union by rank (attach the shorter tree under the taller one) to keep trees balanced.

With both optimizations, each operation is O(alpha(n)) amortized, where alpha is the inverse Ackermann function — effectively O(1) for all practical purposes.

```python
class UnionFind:
    def __init__(self, n):
        self.parent = list(range(n))
        self.rank = [0] * n

    def find(self, x):
        if self.parent[x] != x:
            self.parent[x] = self.find(self.parent[x])  # path compression
        return self.parent[x]

    def union(self, x, y):
        rx, ry = self.find(x), self.find(y)
        if rx == ry:
            return False  # already connected
        if self.rank[rx] < self.rank[ry]:
            rx, ry = ry, rx
        self.parent[ry] = rx
        if self.rank[rx] == self.rank[ry]:
            self.rank[rx] += 1
        return True
```

## Time & Space Complexity

| Algorithm | Time | Space | Best For |
|-----------|------|-------|----------|
| Kruskal's | O(E log E) | O(V + E) | Sparse graphs (E close to V) |
| Prim's (binary heap) | O((V + E) log V) | O(V + E) | Dense or moderate graphs |
| Prim's (Fibonacci heap) | O(E + V log V) | O(V + E) | Theoretically optimal for dense graphs |
| Prim's (adjacency matrix, no heap) | O(V^2) | O(V^2) | Dense graphs (E close to V^2) |

**Why O(E log E) for Kruskal's?** Sorting E edges dominates. Union-Find operations are nearly O(1) each. Since E <= V^2, log E <= 2 log V, so O(E log E) = O(E log V).

**Why O((V+E) log V) for Prim's?** Each vertex is extracted from the priority queue once (V extractions, each O(log V)). Each edge may cause a priority queue insertion (E insertions, each O(log V)).

**Kruskal's vs. Prim's**: Kruskal's is simpler to implement and faster on sparse graphs. Prim's is better on dense graphs and doesn't need to sort all edges upfront. In practice, both are efficient enough for most problems.

## When to Use

- **Minimum cost to connect all nodes**: The direct MST application. Connecting cities with minimum total road cost, wiring a network, etc.
- **Kruskal's preferred when**:
  - The graph is sparse (few edges relative to vertices)
  - Edges are given as a list (natural for edge-list representation)
  - You need Union-Find anyway (for connectivity queries)
- **Prim's preferred when**:
  - The graph is dense (many edges)
  - The graph is given as an adjacency list or matrix
  - You want to grow the tree from a specific starting vertex

**MST vs. Shortest Path**: MST minimizes total edge weight of the tree. Shortest path minimizes the distance between two specific vertices. They solve different problems. The MST path between two vertices is NOT necessarily the shortest path between them.

## Common Patterns & Problems

### Pattern 1: Minimum Cost to Connect All Points
Given n points in 2D, find the minimum cost to connect all points where cost = Manhattan distance. This is a complete graph (every pair has an edge), so E = O(V^2). Build edges, run Kruskal's.
- Key optimization: For very large n, Prim's with an adjacency matrix (O(V^2)) is more efficient than Kruskal's (O(V^2 log V)) on complete graphs.
- Complexity: O(V^2 log V) with Kruskal's, O(V^2) with matrix Prim's.

### Pattern 2: Connecting Cities with Minimum Cost
Given n cities and weighted edges, find the minimum cost to connect all cities. Direct MST. If already connected, return the MST cost. If not all cities can be connected, return -1.

### Pattern 3: MST with Constraints
**Minimum cost to make all nodes reachable**: Some edges already exist (cost 0). Add new edges (with costs) to connect everything. Add the free edges first (cost 0), then run Kruskal's on the remaining edges.

**Second-best MST**: Find the MST, then for each non-MST edge, find the maximum-weight edge on the MST path between its endpoints. The second-best MST swaps the non-MST edge for that maximum edge. Track the minimum cost increase.

### Pattern 4: Detecting if Graph is Already a Tree
A connected graph with V vertices and V-1 edges is a tree. Alternatively, use Union-Find: process all edges; if any edge connects two vertices in the same set, the graph has a cycle.

### Pattern 5: Redundant Connection
Given a tree plus one extra edge, find the extra edge. Process edges with Union-Find. The first edge that connects two vertices already in the same component is the redundant one.
- Complexity: O(n * alpha(n)) which is effectively O(n).

### Pattern 6: Minimum Spanning Forest
For disconnected graphs, run Kruskal's or Prim's. Kruskal's naturally produces a forest — it simply stops when no more edges can be added without forming a cycle. The number of trees in the forest equals the number of connected components.

## Common Mistakes

1. **Applying MST to directed graphs**: MST is defined for undirected graphs. Directed graphs use "minimum spanning arborescence" (Edmonds' algorithm), which is much more complex.

2. **Confusing MST with shortest path**: The MST minimizes total tree weight, not the path weight between any two vertices. A → B might go through C in the MST if that minimizes total weight, even if a direct A → B edge exists and is shorter for that specific pair.

3. **Forgetting to check connectivity**: If the graph is disconnected, no spanning tree exists. After Kruskal's, verify that exactly V-1 edges were added. If fewer, the graph isn't connected.

4. **Not handling equal-weight edges**: Multiple MSTs can exist when edges have equal weights. Problems asking for "the MST" usually accept any valid MST, but problems asking "is edge X in every MST?" require more careful analysis (use the cycle property).

5. **Off-by-one in Union-Find initialization**: If vertices are 1-indexed, the Union-Find parent array needs size V+1, not V.

6. **Kruskal's with adjacency list**: Kruskal's expects an edge list. If the graph is given as an adjacency list, extract all edges first (being careful not to double-count undirected edges).

7. **Prim's without visited check**: When using a lazy priority queue (pushing new entries without removing old ones), always check if a vertex has been visited before processing it. Otherwise, you may add edges to already-connected vertices.

## Key Takeaways

- MST connects all vertices with minimum total edge weight using exactly V-1 edges. The two algorithms (Kruskal's and Prim's) are both greedy, justified by the cut property.
- **Kruskal's** = sort edges + Union-Find. Simple, great for sparse graphs and edge lists. O(E log E).
- **Prim's** = grow from a vertex + priority queue. Better for dense graphs. O((V+E) log V).
- **Union-Find** is the key data structure for Kruskal's — learn path compression and union by rank. It also solves many connectivity problems beyond MST.
- MST problems in interviews often come disguised: "minimum cost to connect," "remove maximum weight edges while keeping connectivity," or "find redundant connections."
