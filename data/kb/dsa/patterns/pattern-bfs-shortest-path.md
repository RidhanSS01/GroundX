---
domain: dsa
topic: pattern-bfs-shortest-path
title: "BFS for Shortest Path"
level: intermediate
tags: [bfs, shortest-path, unweighted, level-order]
related: [dsa/graphs-traversal, dsa/queues]
references:
  - https://en.wikipedia.org/wiki/pattern_bfs_shortest_path
reviewed: false
last_reviewed: null
---

# BFS for Shortest Path

## What It Is

Breadth-First Search (BFS) is the standard algorithm for finding the shortest path in an unweighted graph. It explores nodes level by level — first all nodes at distance 1 from the source, then all nodes at distance 2, and so on. Because it visits closer nodes before farther ones, the first time it reaches any node is guaranteed to be via the shortest path.

BFS uses a queue (FIFO) to process nodes in order of their distance from the source. This level-order exploration is what makes it optimal for shortest-path problems in unweighted graphs — or equivalently, graphs where all edges have weight 1.

## How It Works

**BFS shortest path — step-by-step:**

Consider finding the shortest path from node A to node F in an unweighted graph:

```
A -- B -- D -- F
|         |
C -- E ---+
```

1. Initialize queue with source: `queue = [(A, 0)]`, visited = `{A}`
2. Process A (distance 0): neighbors B, C not visited. Enqueue (B, 1), (C, 1). Mark visited.
3. Process B (distance 1): neighbor D not visited. Enqueue (D, 2). Mark visited.
4. Process C (distance 1): neighbor E not visited. Enqueue (E, 2). Mark visited.
5. Process D (distance 2): neighbors F, E. E already visited. Enqueue (F, 3). Mark visited.
6. Process E (distance 2): neighbor D already visited.
7. Process F (distance 3): target found. Shortest path length = 3.

**Why BFS guarantees shortest path in unweighted graphs:** Every node at distance d is processed before any node at distance d+1. So when we first reach a node, we have found the shortest possible path to it. This guarantee does NOT hold for weighted graphs (use Dijkstra's instead).

## Time & Space Complexity

| Operation | Time | Space | Why |
|-----------|------|-------|-----|
| BFS on graph | O(V + E) | O(V) | Visit each vertex and edge once; queue holds at most O(V) |
| BFS on grid (m x n) | O(m * n) | O(m * n) | Each cell visited once; queue can hold entire boundary |
| Multi-source BFS | O(V + E) | O(V) | Same as regular BFS, just starts with multiple sources |
| 0-1 BFS | O(V + E) | O(V) | Deque-based, each node processed at most once |
| Word Ladder | O(n * L^2) | O(n * L) | n words, L length; building adjacency takes L^2 per word |

**Why O(V + E)?** BFS visits each vertex exactly once (the visited set prevents revisits) and examines each edge exactly once (or twice for undirected graphs). The queue operations are O(1) each.

## When to Use

- **Shortest path in unweighted graphs:** The textbook use case. BFS guarantees the shortest path when all edges have equal weight.
- **Shortest path on a grid:** Grids are implicit graphs where each cell connects to its 4 (or 8) neighbors. BFS finds the minimum number of moves/steps.
- **Level-order traversal of trees:** Process all nodes at the same depth before moving deeper.
- **Multi-source shortest path:** "Find the shortest distance from ANY source to each cell." Initialize the queue with all sources at distance 0.
- **State-space search:** When the "graph" is an abstract state space (like the sliding puzzle or word transformations), BFS finds the minimum number of transitions.

**Use Dijkstra's instead when:** edges have different non-negative weights. Dijkstra's generalizes BFS using a priority queue.

**Use 0-1 BFS instead when:** edges have weights of only 0 or 1. Use a deque: push weight-0 edges to the front, weight-1 edges to the back.

**Use DFS instead when:** you need to explore all paths, detect cycles, topological ordering, or the problem requires complete traversal without caring about shortest path.

## Common Patterns & Problems

### 1. Shortest Path in Binary Matrix (LeetCode 1091)
- **Problem:** Find the shortest path from top-left to bottom-right in a binary grid, moving in 8 directions.
- **Key insight:** Standard BFS on a grid. Start from (0,0), explore all 8 neighbors, return the distance when reaching (n-1, n-1). Mark cells visited as you enqueue them (not when you dequeue) to prevent duplicates in the queue.
- **Complexity:** O(n^2) time, O(n^2) space.

### 2. Word Ladder (LeetCode 127)
- **Problem:** Transform one word into another by changing one letter at a time; each intermediate word must be in a dictionary. Find the shortest transformation sequence length.
- **Key insight:** Model as a graph: words are nodes, edges connect words that differ by one letter. BFS from the start word. Optimization: instead of comparing all word pairs O(n^2 * L), for each word generate all possible one-letter variations and check against a set of remaining words. Bidirectional BFS can dramatically speed this up — search from both start and end simultaneously.
- **Complexity:** O(n * L^2) time, O(n * L) space, where n = number of words, L = word length.

### 3. Rotting Oranges (LeetCode 994)
- **Problem:** In a grid, fresh oranges adjacent to rotten ones become rotten each minute. Find the minimum time for all oranges to rot, or -1 if impossible.
- **Key insight:** Multi-source BFS. Initialize the queue with ALL rotten oranges at time 0. Process level by level; each level represents one minute. After BFS completes, check if any fresh oranges remain.
- **Complexity:** O(m * n) time, O(m * n) space.

### 4. 01 Matrix (LeetCode 542)
- **Problem:** For each cell in a binary matrix, find the distance to the nearest 0.
- **Key insight:** Multi-source BFS starting from all 0-cells. Enqueue all 0s with distance 0. BFS outward: each 1-cell gets the distance of the first 0-wave that reaches it. This is much better than running BFS from each 1-cell individually.
- **Complexity:** O(m * n) time, O(m * n) space.

### 5. Open the Lock (LeetCode 752)
- **Problem:** A lock has 4 wheels (each 0-9). Start at "0000", reach the target, avoiding deadends. Find minimum turns.
- **Key insight:** State-space BFS. Each state is a 4-digit string. Each state has 8 neighbors (4 wheels, each can go up or down). Add deadends to the visited set before starting to avoid them entirely.
- **Complexity:** O(10^4 * 4) = O(1) time (bounded state space), O(10^4) space.

### 6. Minimum Knight Moves (LeetCode 1197)
- **Problem:** Find minimum moves for a chess knight to reach (x, y) from (0, 0) on an infinite board.
- **Key insight:** BFS from the origin, exploring all 8 knight-move neighbors. Optimization: use symmetry — only search in the first quadrant. Bidirectional BFS is very effective here.
- **Complexity:** O(max(|x|, |y|)^2) time in the worst case, though heuristic bounds tighten this.

### 7. Shortest Path with 0-1 BFS (Various)
- **Problem:** Find shortest path in a graph where edges have weight 0 or 1.
- **Key insight:** Use a deque instead of a regular queue. When processing a node, if an edge has weight 0, push the neighbor to the FRONT of the deque; if weight 1, push to the BACK. This maintains the invariant that the deque is sorted by distance from the source. Each node is processed at most once (check distance on dequeue). This avoids the O(E log V) cost of Dijkstra's.
- **Complexity:** O(V + E) time, O(V) space.

### 8. Shortest Bridge (LeetCode 934)
- **Problem:** Given a binary matrix with exactly two islands, find the shortest bridge (minimum flips from 0 to 1) connecting them.
- **Key insight:** Two-phase approach. (1) DFS/BFS to find all cells of one island and add them to the BFS queue. (2) Multi-source BFS from that entire island outward (through 0s) until reaching the other island. The BFS level when you hit the other island is the bridge length.
- **Complexity:** O(m * n) time, O(m * n) space.

## Common Mistakes

1. **Marking visited too late.** Mark a node as visited when you ENQUEUE it, not when you DEQUEUE it. If you wait until dequeue, the same node can be added to the queue multiple times by different parents, wasting time and potentially giving wrong results.

2. **Using BFS on weighted graphs.** BFS only guarantees shortest path when all edge weights are equal. For weighted graphs, use Dijkstra's (non-negative weights) or Bellman-Ford (negative weights allowed).

3. **Forgetting multi-source BFS.** When the problem asks for "distance from the nearest X," do NOT run BFS from each target cell independently. That is O(k * V) where k is the number of targets. Multi-source BFS initializes the queue with all target cells and runs a single BFS — O(V + E) total.

4. **Not considering state beyond position.** Some problems require tracking more than just the node/cell position. Example: "shortest path with at most k obstacles removed" — the state is `(row, col, obstacles_remaining)`. Using only `(row, col)` as the visited key gives wrong answers because you might reach a cell with different remaining obstacles.

5. **Integer overflow on grid distances.** When computing distances on large grids, make sure your distance variable can hold values up to m * n.

6. **Forgetting to handle unreachable targets.** BFS may terminate without reaching the target. Always check if the target was visited; otherwise return -1 or the appropriate sentinel.

7. **Bidirectional BFS implementation errors.** The termination condition is when the two frontiers share a node, not when one frontier reaches the other's source. Also, always expand the smaller frontier to minimize work.

## Key Takeaways

- BFS finds the shortest path in unweighted graphs because it explores nodes in order of increasing distance. The first time you reach a node is the shortest path.
- Multi-source BFS is a powerful variant: start from ALL sources simultaneously to find the nearest source for every node in a single O(V + E) pass.
- 0-1 BFS uses a deque to handle graphs with edge weights of only 0 and 1, achieving O(V + E) instead of Dijkstra's O(V + E log V).
- Always mark nodes as visited at enqueue time, not dequeue time, to avoid duplicate processing and incorrect results.
- When the "graph" is a state space (lock combinations, word transformations, puzzle configurations), BFS still finds the minimum number of state transitions, as long as each transition has equal cost.
