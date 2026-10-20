---
domain: dsa
topic: graphs-traversal
title: "Graph Traversal: BFS and DFS"
level: beginner
tags: [bfs, dfs, graph-traversal, visited]
related: [dsa/graphs-representation, dsa/graph-shortest-path, dsa/graph-topological-sort]
references:
  - https://en.wikipedia.org/wiki/graphs_traversal
reviewed: false
last_reviewed: null
---

# Graph Traversal: BFS and DFS

## What It Is

Graph traversal means visiting all vertices reachable from a starting vertex. The two fundamental approaches are:

- **Breadth-First Search (BFS):** Explore all neighbors at the current depth before moving to the next depth level. Uses a queue. Finds the shortest path in unweighted graphs.
- **Depth-First Search (DFS):** Explore as far as possible along each branch before backtracking. Uses a stack (or recursion). Finds paths, detects cycles, and computes topological orderings.

Every graph algorithm you will encounter in interviews builds on BFS, DFS, or both. They are the two most important graph techniques to master.

## How It Works

Consider this graph:

```
    0 --- 1
    |     |
    2 --- 3 --- 4
```

Adjacency list: `{0: [1,2], 1: [0,3], 2: [0,3], 3: [1,2,4], 4: [3]}`

### BFS from vertex 0

BFS uses a **queue** and processes vertices level by level.

```
Queue: [0]          Visited: {0}
Dequeue 0. Enqueue neighbors 1, 2.
Queue: [1, 2]       Visited: {0, 1, 2}

Dequeue 1. Enqueue unvisited neighbor 3.
Queue: [2, 3]       Visited: {0, 1, 2, 3}

Dequeue 2. Neighbor 3 already visited.
Queue: [3]           Visited: {0, 1, 2, 3}

Dequeue 3. Enqueue unvisited neighbor 4.
Queue: [4]           Visited: {0, 1, 2, 3, 4}

Dequeue 4. No unvisited neighbors. Queue empty. Done.
```

**Visit order:** 0, 1, 2, 3, 4
**Level 0:** {0} | **Level 1:** {1, 2} | **Level 2:** {3} | **Level 3:** {4}

### DFS from vertex 0

DFS uses a **stack** (explicit or implicit via recursion) and goes deep before going wide.

```
Stack: [0]          Visited: {0}
Pop 0. Push neighbors 2, 1 (pushed in reverse for left-to-right order).
Stack: [2, 1]       Visited: {0}

Pop 1. Mark visited. Push unvisited neighbor 3.
Stack: [2, 3]       Visited: {0, 1}

Pop 3. Mark visited. Push unvisited neighbors 4, 2.
Stack: [2, 4, 2]    Visited: {0, 1, 3}

Pop 2. Already visited? No. Mark visited. Push unvisited neighbors... 0 visited, 3 visited.
Wait — actually, we pop 4 first (stack is LIFO).

Pop 4. Mark visited. No unvisited neighbors.
Stack: [2, 2]       Visited: {0, 1, 3, 4}

Pop 2. Mark visited. Neighbors 0, 3 both visited.
Stack: [2]           Visited: {0, 1, 2, 3, 4}

Pop 2. Already visited. Skip. Done.
```

**Visit order:** 0, 1, 3, 4, 2

Note: iterative DFS may visit nodes in a different order than recursive DFS depending on how neighbors are pushed onto the stack. The important property is the depth-first nature, not the exact order.

### Recursive DFS

```python
def dfs(node, visited, graph):
    visited.add(node)
    for neighbor in graph[node]:
        if neighbor not in visited:
            dfs(neighbor, visited, graph)
```

This is cleaner and more commonly used in interviews. The call stack acts as the implicit stack.

## Time & Space Complexity

| | BFS | DFS |
|---|---|---|
| Time | O(V + E) | O(V + E) |
| Space | O(V) for queue + visited | O(V) for stack + visited |
| Queue/Stack max size | O(V) worst case | O(V) worst case (O(h) for trees) |

**Why O(V + E):** Every vertex is visited once (O(V)) and every edge is examined once (O(E)) — once from each endpoint in undirected graphs (counted as part of the adjacency list traversal). For adjacency matrices, the time is O(V^2) because you must check all V potential neighbors for each vertex.

**Space details:**
- BFS queue can hold up to O(V) vertices (e.g., star graph where all vertices are neighbors of the source).
- DFS recursion stack depth is O(V) worst case (linear graph) but O(log V) for balanced trees.

## When to Use

### Use BFS When:
- **Shortest path in unweighted graph** — BFS explores by distance layers. The first time you reach a vertex, it's via the shortest path. DFS does not guarantee this.
- **Level-order traversal** — processing nodes level by level (tree levels, graph distances).
- **Finding connected components in layers** — rotting oranges (multi-source BFS), word ladder (state-space BFS).
- **Minimum moves/steps** — any problem asking for "minimum number of moves" in an unweighted scenario is usually BFS.

### Use DFS When:
- **Path existence** — does a path exist between two vertices? DFS explores deeply and answers quickly.
- **Cycle detection** — DFS with coloring (white/gray/black) detects back edges in directed graphs, indicating cycles.
- **Topological sort** — DFS with post-order recording gives reverse topological order of a DAG.
- **Connected components** — DFS from each unvisited node discovers one component.
- **Backtracking problems** — permutations, combinations, subset generation, Sudoku solving.
- **Finding all paths** — DFS naturally explores all possible paths (with backtracking).

### BFS vs DFS Quick Guide:
- "Shortest path / minimum steps" in unweighted graph -> BFS
- "Does a path exist" or "find any path" -> DFS (simpler)
- "Find all paths" -> DFS with backtracking
- "Level-by-level processing" -> BFS
- "Topological ordering" -> DFS (or BFS with Kahn's algorithm)
- "Cycle detection in directed graph" -> DFS (cleaner with 3-color marking)

## Common Patterns & Problems

### BFS: Shortest Path in Unweighted Graph
Find the shortest path from source to target.
- BFS with distance tracking. `dist[source] = 0`. For each neighbor: `dist[neighbor] = dist[current] + 1`.
- The first time BFS reaches the target is the shortest path.
- **To reconstruct the path:** Store `parent[neighbor] = current` during BFS. Trace back from target to source using parent pointers.
- **Complexity:** O(V + E) time, O(V) space.

### BFS: Multi-Source BFS
Start BFS from multiple sources simultaneously.
- Initialize the queue with all source vertices at distance 0.
- Expand as normal — each vertex is reached by the nearest source.
- **Examples:** Rotting oranges (all initially rotten oranges are sources), 01-Matrix (all 0s are sources, find distance of each cell to nearest 0).
- **Complexity:** Same O(V + E).

### BFS: Word Ladder
Transform one word to another, changing one letter at a time, where each intermediate word must be in a dictionary.
- Each word is a vertex. Two words are connected if they differ by one letter.
- BFS from the start word finds the shortest transformation sequence.
- **Optimization:** Instead of comparing all pairs of words, generate all possible one-letter variations of each word and check the dictionary. Or use wildcard patterns (e.g., `h*t` for `hot`, `hat`, `hit`).
- **Complexity:** O(M^2 * N) where M is word length and N is number of words.

### DFS: Cycle Detection in Directed Graphs
Detect if a directed graph contains a cycle.
- Use 3-color marking: WHITE (unvisited), GRAY (in current DFS path), BLACK (fully processed).
- If DFS visits a GRAY node, there's a back edge — a cycle exists.
- **Complexity:** O(V + E).
- **Undirected graphs:** Simpler — if DFS visits an already-visited node that isn't the parent, there's a cycle. (Or use Union-Find.)

### DFS: Topological Sort
Order vertices of a DAG such that for every edge (u, v), u comes before v.
- **DFS approach (post-order):** Run DFS. After processing all descendants of a vertex (post-order), push it to a stack. The stack (reversed) is the topological order.
- **BFS approach (Kahn's algorithm):** Start with all vertices with in-degree 0. Process each, decrement neighbors' in-degrees. Enqueue vertices whose in-degree becomes 0. The processing order is the topological order.
- **Cycle detection:** If Kahn's algorithm processes fewer than V vertices, the graph has a cycle (no valid topological order exists).
- **Complexity:** O(V + E).
- **Applications:** Course schedule, build systems, task dependencies, compilation order.

### DFS: Connected Components
Find all connected components in an undirected graph.
- Run DFS from each unvisited vertex. Each DFS discovers one connected component. Assign a component ID to each vertex.
- **Complexity:** O(V + E).
- **Number of Islands:** A 2D grid where `1` is land and `0` is water. Each connected group of `1`s is an island. DFS/BFS from each unvisited `1` and count the traversals. O(rows * cols).

### DFS: Backtracking on Graphs
Find all paths from source to target in a DAG.
- DFS with path tracking. On entering a node, add to path. On leaving (backtracking), remove from path. When target is reached, record the current path.
- **Complexity:** O(V! * V) worst case (exponentially many paths possible). Usually acceptable because problems constrain the graph size.

### BFS: 0-1 BFS
Shortest path in a graph where edges have weight 0 or 1.
- Use a deque instead of a queue. Add weight-0 neighbors to the front, weight-1 neighbors to the back. This maintains the distance ordering without a full priority queue.
- **Complexity:** O(V + E) — better than Dijkstra's O((V + E) log V) for this specific case.

### BFS: Bidirectional BFS
Find shortest path between two specific nodes by running BFS from both ends simultaneously.
- Alternate BFS expansions from source and target. Stop when the two frontiers meet.
- **Advantage:** Explores O(b^(d/2)) nodes instead of O(b^d), where b is branching factor and d is distance. Exponentially faster.
- **Use when:** You know both the start and end points and the graph has a high branching factor.

## Common Mistakes

1. **Not marking visited before enqueuing in BFS** — If you mark visited when dequeuing (instead of when enqueuing), the same vertex can be added to the queue multiple times by different neighbors. This wastes time and can cause incorrect results.

2. **Infinite loops in cyclic graphs with DFS** — Without a visited set, DFS loops forever in a graph with cycles. Always check `if neighbor not in visited`.

3. **Assuming DFS finds shortest paths** — DFS does not find shortest paths. It finds a path, but it may be longer than the shortest. Only BFS guarantees shortest paths in unweighted graphs.

4. **Using `list.pop(0)` for BFS in Python** — This is O(n). Use `collections.deque` with `popleft()` for O(1).

5. **Forgetting to handle disconnected graphs** — If the graph is disconnected, a single BFS/DFS from one vertex won't visit all vertices. Loop over all vertices and start a new traversal from each unvisited one.

6. **Wrong topological sort implementation** — Topological sort requires post-order recording (add to result after all descendants are processed), not pre-order. Confusing these gives wrong results.

7. **Modifying the visited set during backtracking incorrectly** — In "find all paths" problems, you must un-visit a node after backtracking. In "find any path" or "find shortest path," you don't backtrack — once visited, always visited.

## Key Takeaways

- BFS finds shortest paths in unweighted graphs; DFS does not. If the problem asks for "minimum steps/moves," think BFS first.
- Both BFS and DFS run in O(V + E) time. The difference is in the order of exploration (breadth-first vs depth-first), which determines what problems each solves naturally.
- DFS is the tool for cycle detection (3-color marking in directed graphs), topological sort, and backtracking (finding all paths).
- Multi-source BFS is the key technique for "spreading" problems — start from all sources simultaneously.
- Mark vertices as visited when they are enqueued (BFS) or entered (DFS), not when they are dequeued or fully processed. This prevents redundant work and incorrect results.
