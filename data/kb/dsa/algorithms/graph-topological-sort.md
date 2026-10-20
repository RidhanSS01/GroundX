---
domain: dsa
topic: graph-topological-sort
title: "Topological Sort"
level: intermediate
tags: [topological-sort, dag, dependency, kahn]
related: [dsa/graphs-traversal, dsa/graphs-representation]
references:
  - https://en.wikipedia.org/wiki/graph_topological_sort
reviewed: false
last_reviewed: null
---

# Topological Sort

## What It Is
A topological sort (topological ordering) of a directed acyclic graph (DAG) is a linear ordering of its vertices such that for every directed edge (u, v), vertex u comes before vertex v in the ordering. It answers the question: "In what order should I process things so that all dependencies are satisfied before each step?"

Key facts:
- Topological sort exists **if and only if** the graph is a DAG (directed acyclic graph). If the graph has a cycle, no valid ordering exists.
- A DAG can have multiple valid topological orderings.
- Every DAG has at least one vertex with in-degree 0 (no incoming edges) — this is where the ordering starts.

Two standard algorithms produce a topological sort:
1. **Kahn's Algorithm (BFS-based)**: Repeatedly remove vertices with in-degree 0.
2. **DFS-based**: Perform DFS and add vertices to the result in reverse finish order.

## How It Works

### Kahn's Algorithm (BFS-based)
1. Compute the in-degree of every vertex.
2. Add all vertices with in-degree 0 to a queue.
3. While the queue is non-empty:
   - Dequeue vertex u, add it to the result.
   - For each neighbor v of u: decrement in-degree[v]. If in-degree[v] becomes 0, enqueue v.
4. If the result contains all vertices, it's a valid topological order. If not, the graph has a cycle.

```
Graph:
5 → 0
5 → 2
4 → 0
4 → 1
2 → 3
3 → 1

In-degrees: {0:2, 1:2, 2:1, 3:1, 4:0, 5:0}
Queue: [4, 5] (in-degree 0)

Process 4: result=[4]. Reduce in-degree of 0 (→1) and 1 (→1).
Process 5: result=[4,5]. Reduce in-degree of 0 (→0) and 2 (→0).
Queue now: [0, 2]

Process 0: result=[4,5,0]. No outgoing edges.
Process 2: result=[4,5,0,2]. Reduce in-degree of 3 (→0).
Queue now: [3]

Process 3: result=[4,5,0,2,3]. Reduce in-degree of 1 (→0).
Queue now: [1]

Process 1: result=[4,5,0,2,3,1].
All 6 vertices processed → valid topological order.
```

### DFS-Based Topological Sort
1. Run DFS from each unvisited vertex.
2. After visiting all descendants of a vertex, add it to a stack (or prepend to result).
3. The stack (reversed) gives the topological order.

```
Same graph. Start DFS from vertex 5:

DFS(5):
  DFS(0): no unvisited neighbors → push 0. Stack: [0]
  DFS(2):
    DFS(3):
      DFS(1): no unvisited neighbors → push 1. Stack: [0, 1]
    push 3. Stack: [0, 1, 3]
  push 2. Stack: [0, 1, 3, 2]
push 5. Stack: [0, 1, 3, 2, 5]

DFS(4): 0 and 1 already visited → push 4. Stack: [0, 1, 3, 2, 5, 4]

Reverse stack: [4, 5, 2, 3, 1, 0]
This is a valid topological order.
```

The DFS approach works because a vertex is added to the result only after all its descendants (dependencies that depend on it) have been processed.

### Cycle Detection
- **Kahn's**: If the final result has fewer than V vertices, the graph has a cycle (remaining vertices are all part of or blocked by cycles).
- **DFS**: Track vertex states: UNVISITED, IN_PROGRESS, DONE. If DFS visits a vertex that is IN_PROGRESS, a back edge (and thus a cycle) exists.

```python
# DFS cycle detection
UNVISITED, IN_PROGRESS, DONE = 0, 1, 2

def has_cycle(graph):
    state = [UNVISITED] * len(graph)

    def dfs(u):
        state[u] = IN_PROGRESS
        for v in graph[u]:
            if state[v] == IN_PROGRESS:
                return True  # cycle: back edge found
            if state[v] == UNVISITED and dfs(v):
                return True
        state[u] = DONE
        return False

    return any(state[u] == UNVISITED and dfs(u) for u in range(len(graph)))
```

## Time & Space Complexity

| Algorithm | Time | Space |
|-----------|------|-------|
| Kahn's (BFS) | O(V + E) | O(V + E) |
| DFS-based | O(V + E) | O(V + E) |

**Why O(V + E)?** Both algorithms visit each vertex once and examine each edge once. Building the adjacency list and computing in-degrees takes O(V + E). The BFS/DFS traversal itself is O(V + E).

Space: O(V) for the in-degree array/visited states, O(V + E) for the adjacency list, O(V) for the queue/stack.

**Kahn's vs. DFS**: Both produce valid topological orderings, but potentially different ones. Kahn's naturally gives the "leftmost" ordering (processing smallest in-degree first). DFS gives a different ordering based on traversal order. For most problems, either works.

## When to Use

- **Dependency resolution**: Build systems (compile A before B), package managers (install dependencies first), task scheduling.
- **Course prerequisites**: Given courses and prerequisites, find a valid order to take courses, or determine if it's possible.
- **Detecting cycles in directed graphs**: If topological sort fails (not all vertices processed), the graph has a cycle.
- **Finding shortest/longest path in a DAG**: Process vertices in topological order, relax edges. O(V + E), faster than Dijkstra because DAGs have no cycles.
- **Parallel task scheduling**: Kahn's algorithm naturally identifies which tasks can run in parallel (all tasks with in-degree 0 at any step).
- **Compilation order**: Determine the order to compile source files with inter-dependencies.

**Kahn's is preferred when:**
- You need to detect cycles (the check is built-in: count of processed vertices < V)
- You want the lexicographically smallest ordering (use a min-heap instead of a queue)
- You need to process level by level (count of nodes with in-degree 0 at each step = parallelism level)

**DFS is preferred when:**
- You're already doing DFS for other reasons (like finding strongly connected components)
- The reverse postorder naturally fits the problem

## Common Patterns & Problems

### Pattern 1: Course Schedule
**Course Schedule I**: Given n courses and prerequisites, determine if it's possible to finish all courses. This is cycle detection in a directed graph.
- Build adjacency list from prerequisites. Run Kahn's or DFS. If all vertices are processed, return true.
- Complexity: O(V + E)

**Course Schedule II**: Return a valid order to take all courses, or empty array if impossible.
- Same as Course Schedule I, but return the topological order.
- Complexity: O(V + E)

### Pattern 2: Alien Dictionary
Given a sorted list of words in an alien language, determine the order of characters. Build a graph: compare adjacent words to find ordering constraints (the first differing character gives a directed edge). Run topological sort.
- Edge case: If a longer word comes before its prefix (e.g., "abc" before "ab"), the ordering is invalid.
- Complexity: O(total characters across all words)

### Pattern 3: Longest Path in DAG
Find the longest path (most edges or maximum weight) in a DAG. Process vertices in topological order. For each vertex u, update: `dist[v] = max(dist[v], dist[u] + weight(u,v))` for all neighbors v.
- Key insight: This is impossible to do efficiently in general graphs (NP-hard), but topological order makes it O(V + E) for DAGs.
- Application: Critical path in project scheduling (longest chain of dependent tasks = minimum project duration).

### Pattern 4: Parallel Task Scheduling / Minimum Time
Given tasks with dependencies, find the minimum time to complete all tasks (each task takes 1 unit, and independent tasks run in parallel). This is the longest path in the DAG — the critical path.
- BFS level-by-level approach: each level represents one time unit. The number of levels is the answer.
- Complexity: O(V + E)

### Pattern 5: Topological Sort with Lexicographic Order
Find the lexicographically smallest topological ordering. Use Kahn's algorithm with a min-heap (priority queue) instead of a regular queue. At each step, pick the smallest-numbered (or alphabetically first) vertex with in-degree 0.
- Complexity: O((V + E) log V) due to the heap.

### Pattern 6: Build Order / Compilation Order
Given a list of projects and dependencies, find a build order. Direct topological sort application.
- Extension: If some projects must be built before others are started, add those constraints as edges.

### Pattern 7: Safe States in Directed Graph
Find all vertices from which every path leads to a terminal vertex (a vertex with no outgoing edges). Reverse the graph, run topological sort (Kahn's). Vertices in the topological order that are not part of any cycle are "safe."
- Alternative: DFS with cycle detection. A vertex is safe if it's not part of a cycle and all its successors are safe.

## Common Mistakes

1. **Applying topological sort to undirected graphs**: Topological sort is defined only for directed graphs. Undirected graphs don't have a concept of "before" and "after."

2. **Forgetting cycle detection**: If the graph has a cycle, topological sort doesn't exist. Always check. With Kahn's, verify that the result size equals V. With DFS, check for back edges.

3. **Wrong edge direction**: In prerequisite problems, "A must come before B" means edge A → B, not B → A. Getting this reversed produces the wrong ordering.

4. **Not handling disconnected components**: Both algorithms must process all connected components. With Kahn's, all vertices with in-degree 0 (across all components) are initially queued. With DFS, iterate over all unvisited vertices.

5. **Confusing in-degree with out-degree**: Kahn's removes vertices with in-degree 0 (no prerequisites). Using out-degree 0 gives a reverse topological order.

6. **Mutating the in-degree array when it's needed later**: If you need the original in-degrees after Kahn's algorithm (e.g., for multiple queries), work with a copy.

7. **Assuming uniqueness**: Multiple valid topological orderings may exist. Unless the problem asks for a specific one (e.g., lexicographically smallest), any valid ordering is correct.

## Key Takeaways

- Topological sort linearly orders vertices of a DAG so that all edges point forward. It's the fundamental tool for dependency resolution.
- **Kahn's Algorithm (BFS)**: Peel off vertices with in-degree 0, layer by layer. Built-in cycle detection (incomplete processing = cycle). Best for most interview problems.
- **DFS-based**: Reverse postorder of DFS gives topological order. More natural when DFS is already being used.
- Both run in O(V + E). The choice between them is mostly about convenience and the specific problem requirements.
- **Course Schedule** is the canonical interview problem. Alien Dictionary is the most frequently asked variation. Master both.
