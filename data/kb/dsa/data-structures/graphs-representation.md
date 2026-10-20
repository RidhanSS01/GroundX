---
domain: dsa
topic: graphs-representation
title: "Graph Representation"
level: beginner
tags: [graph, adjacency-list, adjacency-matrix, directed, undirected]
related: [dsa/graphs-traversal, dsa/graph-shortest-path]
references:
  - https://en.wikipedia.org/wiki/graphs_representation
reviewed: false
last_reviewed: null
---

# Graph Representation

## What It Is

A graph is a collection of **vertices** (nodes) and **edges** (connections between nodes). Graphs model relationships: social networks (people connected by friendships), maps (cities connected by roads), dependencies (tasks connected by prerequisites), and networks (computers connected by cables).

Before you can run any graph algorithm (BFS, DFS, Dijkstra, etc.), you need to store the graph in memory. The representation you choose directly affects the time and space complexity of every operation you perform. There are three main representations:

- **Adjacency List:** For each vertex, store a list of its neighbors. The most common choice for sparse graphs.
- **Adjacency Matrix:** A 2D array where `matrix[i][j]` indicates whether there is an edge from vertex i to vertex j. Best for dense graphs.
- **Edge List:** A flat list of all edges as `(source, destination, weight)` tuples. Simplest, used primarily in algorithms like Kruskal's.

**Graph taxonomy:**
- **Directed vs Undirected:** In a directed graph, edge (A, B) doesn't imply edge (B, A). In an undirected graph, every edge goes both ways.
- **Weighted vs Unweighted:** Weighted graphs have a cost associated with each edge. Unweighted graphs treat all edges as equal.
- **Cyclic vs Acyclic:** A cycle is a path that starts and ends at the same vertex. A directed acyclic graph (DAG) has no cycles and is used for scheduling and dependency resolution.
- **Connected vs Disconnected:** In an undirected graph, connected means every vertex is reachable from every other. In a directed graph, "strongly connected" means every vertex is reachable from every other via directed edges.

## How It Works

Consider this undirected, unweighted graph:

```
    0 --- 1
    |   / |
    |  /  |
    | /   |
    2 --- 3
```

Edges: (0,1), (0,2), (1,2), (1,3), (2,3)

### Adjacency List

Store each vertex's neighbors in a list (array, linked list, or hash set).

```
0: [1, 2]
1: [0, 2, 3]
2: [0, 1, 3]
3: [1, 2]
```

For a directed graph, edge (A, B) adds B to A's list only (not A to B's list).
For a weighted graph, store pairs: `0: [(1, weight=5), (2, weight=3)]`.

**Implementation:** Typically a dictionary mapping vertex to list of neighbors, or an array of lists when vertices are numbered 0 to n-1.

### Adjacency Matrix

A 2D array of size V x V. `matrix[i][j] = 1` (or edge weight) if there is an edge from i to j, `0` otherwise.

```
    0  1  2  3
0 [ 0  1  1  0 ]
1 [ 1  0  1  1 ]
2 [ 1  1  0  1 ]
3 [ 0  1  1  0 ]
```

For undirected graphs, the matrix is symmetric: `matrix[i][j] = matrix[j][i]`.
For weighted graphs, store the weight instead of 1 (and use infinity or a sentinel for non-edges).

### Edge List

A flat list of edges, each as a tuple or object.

```
[(0, 1), (0, 2), (1, 2), (1, 3), (2, 3)]
```

For weighted: `[(0, 1, 5), (0, 2, 3), (1, 2, 2), (1, 3, 7), (2, 3, 1)]`

For directed graphs, the order within each tuple matters: `(A, B)` means an edge from A to B.

## Time & Space Complexity

| Operation | Adjacency List | Adjacency Matrix | Edge List |
|---|---|---|---|
| Space | O(V + E) | O(V^2) | O(E) |
| Check if edge (u,v) exists | O(degree(u)) | O(1) | O(E) |
| Get all neighbors of u | O(degree(u)) | O(V) | O(E) |
| Add edge | O(1) | O(1) | O(1) |
| Remove edge | O(degree(u)) | O(1) | O(E) |
| Add vertex | O(1) | O(V^2) rebuild | O(1) |
| Iterate all edges | O(V + E) | O(V^2) | O(E) |

**Why these complexities:**
- **Adjacency list edge check** is O(degree) because you must scan the neighbor list. Using a hash set instead of a list makes it O(1) but uses more memory.
- **Adjacency matrix neighbor iteration** is O(V) because you must scan the entire row, even if most entries are 0 (no edge).
- **Edge list** is simple but inefficient for lookups — you must scan the entire list.

## When to Use

### Adjacency List — The Default Choice
Use for most graph problems, especially when the graph is **sparse** (E << V^2, meaning most possible edges don't exist). This is the case for most real-world graphs.

- **Pros:** Space-efficient for sparse graphs. Iterating over neighbors is fast. Supports weighted edges easily.
- **Cons:** Checking if a specific edge exists takes O(degree) with lists (O(1) with hash sets).

### Adjacency Matrix — Dense Graphs and O(1) Edge Queries
Use when the graph is **dense** (E is close to V^2) or when you need O(1) edge existence checks.

- **Pros:** O(1) edge lookup. Simple implementation for small, dense graphs.
- **Cons:** O(V^2) space regardless of edge count. O(V) to get all neighbors. Adding a vertex requires rebuilding.
- **Common use cases:** Floyd-Warshall (all-pairs shortest path), graphs with ~1000 or fewer vertices, grid-based graphs (implicitly a matrix).

### Edge List — Algorithmic Simplicity
Use when the algorithm works directly with edges rather than vertices.

- **Pros:** Minimal space. Easy to sort edges (useful for Kruskal's MST). Simple input format.
- **Cons:** Terrible for neighbor lookups. Not suitable for BFS/DFS without conversion.
- **Common use cases:** Kruskal's algorithm, Bellman-Ford algorithm, reading graph input before converting to adjacency list.

### Implicit Graphs — No Explicit Storage
Sometimes the graph is never stored — it's implied by the problem structure.

- **Grid (2D array):** Each cell is a vertex, adjacent cells are neighbors. No graph data structure needed; use the grid directly with direction arrays `[(0,1),(0,-1),(1,0),(-1,0)]`.
- **State space:** In problems like word ladder or sliding puzzle, each state is a vertex and transitions are edges. Generate neighbors on the fly rather than precomputing the entire graph.
- **Tree:** A tree is a connected acyclic graph. Usually represented with parent pointers, child lists, or adjacency lists.

## Common Patterns & Problems

### Building a Graph from Input
Most problems give you edges in some form. Convert them to an adjacency list.
- **Edges as pairs:** `edges = [[0,1], [1,2], [2,0]]`. Build: `for u, v in edges: graph[u].append(v); graph[v].append(u)` (undirected).
- **Prerequisite pairs:** `prerequisites = [[1,0], [2,1]]` meaning "0 must come before 1." Build a directed graph: `for course, prereq in prerequisites: graph[prereq].append(course)`.
- **Tip:** Use `defaultdict(list)` in Python or `HashMap<Integer, List<Integer>>` in Java.

### Grid as Graph
Many BFS/DFS problems use a 2D grid where cells are vertices and edges connect adjacent cells (up, down, left, right).
- **Neighbor generation:** For cell `(r, c)`, neighbors are `(r+1,c), (r-1,c), (r,c+1), (r,c-1)`. Filter out-of-bounds and blocked cells.
- **Examples:** Number of islands, shortest path in maze, flood fill, rotting oranges.
- **Diagonal neighbors:** Add `(r+1,c+1), (r+1,c-1), (r-1,c+1), (r-1,c-1)` for 8-directional movement.

### Degree Analysis
- **Undirected graph:** `degree(v)` = number of neighbors. Sum of all degrees = 2 * |E|.
- **Directed graph:** `in-degree(v)` = edges pointing to v. `out-degree(v)` = edges pointing from v. Sum of in-degrees = sum of out-degrees = |E|.
- **Applications:** Find center of a star graph, find nodes with specific connectivity, topological sort starting from nodes with in-degree 0.

### Bipartite Check
Determine if a graph can be 2-colored such that no two adjacent vertices share a color.
- BFS or DFS with coloring. Start with one vertex colored 0. Color all neighbors 1. Continue. If a neighbor already has the same color as the current vertex, it's not bipartite.
- A graph is bipartite if and only if it contains no odd-length cycles.
- **Complexity:** O(V + E).

### Connected Components
Find groups of vertices where every vertex in a group is reachable from every other vertex in that group.
- **Undirected graph:** BFS/DFS from each unvisited vertex. Each traversal discovers one connected component. O(V + E).
- **Directed graph:** Strongly Connected Components (SCC) using Kosaraju's or Tarjan's algorithm. O(V + E).

## Common Mistakes

1. **Not handling disconnected graphs** — Many algorithms assume the graph is connected. If it isn't, run the algorithm from every unvisited node: `for v in all_vertices: if not visited[v]: traverse(v)`.

2. **Confusing directed and undirected edge construction** — For undirected graphs, add the edge in both directions. Forgetting to add the reverse edge is a very common bug.

3. **Using adjacency matrix for large, sparse graphs** — A graph with 100,000 vertices and 200,000 edges needs 10^10 entries as a matrix (40 GB at 4 bytes each) but only ~200,000 list entries.

4. **Not handling self-loops and parallel edges** — Some problems include self-loops `(v, v)` or multiple edges between the same pair. Clarify whether these exist and handle accordingly.

5. **0-indexed vs 1-indexed vertices** — Input may use 1-indexed vertices while your array is 0-indexed. Either subtract 1 from all vertex IDs or allocate arrays of size V+1.

6. **Forgetting edge weights** — When building a weighted graph, store `(neighbor, weight)` pairs, not just neighbors. Accessing the weight later is impossible if you only stored neighbors.

7. **Grid boundary checks** — When treating a grid as an implicit graph, always check `0 <= r < rows` and `0 <= c < cols` before accessing a cell. Out-of-bounds access is the most common grid-graph bug.

## Key Takeaways

- Adjacency list is the default representation for most graph problems — O(V + E) space, efficient neighbor iteration, and works well for sparse graphs.
- Adjacency matrix is best for dense graphs and when you need O(1) edge existence checks, but uses O(V^2) space regardless of edge count.
- Many graph problems use implicit graphs (grids, state spaces) where you generate neighbors on the fly instead of precomputing the graph.
- Always clarify: directed or undirected? Weighted or unweighted? Can the graph be disconnected? Are there cycles? These properties determine which algorithms apply.
- Building the graph correctly from input is half the battle — most bugs in graph problems come from incorrect graph construction, not incorrect algorithms.
