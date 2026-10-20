---
domain: dsa
topic: pattern-dfs-connected-components
title: "DFS and Connected Components"
level: intermediate
tags: [dfs, connected-components, flood-fill, islands]
related: [dsa/graphs-traversal, dsa/recursion-backtracking]
references:
  - https://en.wikipedia.org/wiki/pattern_dfs_connected_components
reviewed: false
last_reviewed: null
---

# DFS and Connected Components

## What It Is

Depth-First Search (DFS) is a graph traversal algorithm that explores as far as possible along each branch before backtracking. For connected components, DFS is used to identify groups of nodes that are reachable from each other. Each connected component is a maximal subgraph where every node can reach every other node.

The connected components pattern uses DFS (or BFS, or Union-Find) to partition a graph into its distinct connected groups. This is fundamental for counting islands, flood-filling regions, checking bipartiteness, and any problem where you need to identify or process separate groups within a graph.

## How It Works

**Counting connected components with DFS — step-by-step:**

Consider a grid representing islands:

```
1 1 0 0 0
1 1 0 0 0
0 0 1 0 0
0 0 0 1 1
```

1. Scan the grid cell by cell.
2. When we find an unvisited `1`, start a new DFS from that cell — this is a new island.
3. DFS visits all connected `1`s (up, down, left, right), marking them as visited.
4. Return to scanning. The next unvisited `1` starts another island.

Walk-through:
- (0,0) is `1` and unvisited. Start DFS. Visits (0,0), (0,1), (1,0), (1,1). Island count = 1.
- Continue scanning. (2,2) is `1` and unvisited. DFS visits only (2,2). Island count = 2.
- (3,3) is `1` and unvisited. DFS visits (3,3), (3,4). Island count = 3.

Result: 3 islands.

**DFS implementation choices:**
- **Recursive DFS:** Clean and intuitive. Uses the call stack. Risk of stack overflow on very deep graphs (Python default recursion limit is 1000).
- **Iterative DFS:** Uses an explicit stack. Avoids stack overflow. Slightly more verbose.
- **Marking visited:** Either use a separate visited set, or modify the grid in-place (e.g., change `1` to `0` after visiting). In-place modification saves space but destroys the input.

## Time & Space Complexity

| Operation | Time | Space | Why |
|-----------|------|-------|-----|
| DFS traversal (graph) | O(V + E) | O(V) | Visit each vertex/edge once; recursion stack |
| DFS traversal (grid m x n) | O(m * n) | O(m * n) | Visit each cell once; worst-case recursion depth |
| Count connected components | O(V + E) | O(V) | Full traversal with component counter |
| Flood fill | O(m * n) | O(m * n) | May visit all cells; recursion depth |
| Bipartite check | O(V + E) | O(V) | Color nodes during DFS |

**Why O(V + E)?** DFS visits each vertex exactly once (due to the visited check) and examines each edge once (or twice for undirected). The space is O(V) for the visited set and the recursion stack (which can be as deep as V in a worst-case path graph).

**Grid DFS space:** On a grid, the recursion depth can be O(m * n) in the worst case (a snaking path that visits every cell). This can cause stack overflow for large grids. Iterative DFS or BFS is safer.

## When to Use

- **Counting distinct groups:** "How many islands / connected components / groups are there?"
- **Flood fill:** "Color all connected cells of the same value" (think paint bucket tool).
- **Graph coloring / bipartite check:** "Can the graph be 2-colored such that no adjacent nodes share a color?"
- **Finding all nodes in a component:** "Return all cells belonging to the same region."
- **Checking connectivity:** "Are nodes A and B in the same component?"
- **Cycle detection in undirected graphs:** During DFS, if you encounter a visited node that is not the parent, there is a cycle.

**Use DFS instead of BFS when:** you do not need shortest path and want simpler recursive code, or you are doing topological sort or cycle detection.

**Use Union-Find instead of DFS when:** you need to dynamically merge components or answer "are X and Y connected?" queries efficiently after incremental edge additions. Union-Find supports efficient online (streaming) connectivity queries.

**Use BFS instead when:** you need shortest path, or the graph is very deep and you want to avoid stack overflow.

## Common Patterns & Problems

### 1. Number of Islands (LeetCode 200)
- **Problem:** Given a 2D grid of '1's (land) and '0's (water), count the number of islands. An island is surrounded by water and formed by connecting adjacent land cells horizontally or vertically.
- **Key insight:** Iterate through the grid. For each unvisited '1', run DFS to visit all connected land cells (mark them visited). Increment island count. Each DFS call discovers one complete island.
- **Complexity:** O(m * n) time, O(m * n) space (recursion stack in worst case).

### 2. Flood Fill (LeetCode 733)
- **Problem:** Given an image (grid), a starting pixel, and a new color, color the starting pixel and all connected pixels of the same original color with the new color.
- **Key insight:** DFS from the starting pixel, visiting only neighbors that match the original color. Change each visited pixel to the new color. Handle the edge case where the new color equals the original color (return immediately to avoid infinite recursion).
- **Complexity:** O(m * n) time, O(m * n) space.

### 3. Max Area of Island (LeetCode 695)
- **Problem:** Find the island with the largest area (number of cells).
- **Key insight:** Same as Number of Islands, but each DFS returns the count of cells visited. Track the maximum across all DFS calls.
- **Complexity:** O(m * n) time, O(m * n) space.

### 4. Is Graph Bipartite? (LeetCode 785)
- **Problem:** Determine if an undirected graph is bipartite (can be 2-colored so no adjacent nodes share a color).
- **Key insight:** Use DFS with coloring. Assign color 0 to the start node. For each neighbor, if uncolored, assign the opposite color and DFS. If already colored with the same color as the current node, the graph is not bipartite. Run on each unvisited node to handle disconnected graphs.
- **Complexity:** O(V + E) time, O(V) space.

### 5. Surrounded Regions (LeetCode 130)
- **Problem:** Capture all 'O' regions that are completely surrounded by 'X' (not touching the border).
- **Key insight:** Reverse thinking. Instead of finding surrounded regions (hard), find unsurrounded ones (easy). Run DFS from every 'O' on the border — these are NOT surrounded. Mark them as safe. After processing all borders, any remaining 'O' is surrounded and should be flipped to 'X'.
- **Complexity:** O(m * n) time, O(m * n) space.

### 6. Number of Connected Components in an Undirected Graph (LeetCode 323)
- **Problem:** Given n nodes and a list of edges, count the number of connected components.
- **Key insight:** Build an adjacency list. Run DFS from each unvisited node, marking all reachable nodes. Each DFS call from the outer loop represents one component. Alternatively, use Union-Find for a cleaner solution.
- **Complexity:** O(V + E) time, O(V + E) space.

### 7. Clone Graph (LeetCode 133)
- **Problem:** Given a reference to a node in an undirected connected graph, return a deep copy.
- **Key insight:** DFS with a hash map from original node to cloned node. When visiting a node, create its clone. For each neighbor, if already cloned (in the map), use the clone; otherwise, recursively clone the neighbor. The map serves as both the "visited" set and the clone registry.
- **Complexity:** O(V + E) time, O(V) space.

### 8. Accounts Merge (LeetCode 721)
- **Problem:** Given accounts (name + emails), merge accounts that share any email.
- **Key insight:** Build a graph where emails are nodes and edges connect emails belonging to the same account. Run DFS to find connected components — each component is one person's merged account. Union-Find is also a natural fit here.
- **Complexity:** O(n * k * log(n * k)) time (sorting emails), O(n * k) space, where n = accounts and k = max emails per account.

### 9. Course Schedule (LeetCode 207) — Cycle Detection in Directed Graphs
- **Problem:** Given course prerequisites, determine if all courses can be finished (no circular dependency).
- **Key insight:** Model as a directed graph. Detect cycles using DFS with three states: unvisited (white), in-progress (gray), completed (black). If DFS reaches a gray node, there is a cycle. This three-state approach is essential for directed graph cycle detection (the two-state approach only works for undirected graphs).
- **Complexity:** O(V + E) time, O(V) space.

## Common Mistakes

1. **Stack overflow with recursive DFS on large grids.** A 1000x1000 grid can produce a recursion depth of 1,000,000. Use iterative DFS or BFS for large inputs. In Python, you can increase the recursion limit with `sys.setrecursionlimit()`, but iterative is safer.

2. **Forgetting to handle disconnected graphs.** A single DFS from one node only visits its component. To find all components, you must iterate over ALL nodes and start DFS from each unvisited one.

3. **Using two-state visited for directed graph cycle detection.** In undirected graphs, a back-edge to any visited node (other than the parent) indicates a cycle. In directed graphs, this is wrong — you must distinguish between nodes that are currently being explored (in the recursion stack) and nodes that are fully processed. Use three states: unvisited, in-progress, completed.

4. **Not checking bounds in grid DFS.** Before accessing `grid[r][c]`, verify `0 <= r < rows` and `0 <= c < cols`. Missing bounds checks cause index-out-of-range errors.

5. **Modifying grid and then needing original values.** If you mark visited by overwriting grid values, you cannot later distinguish between originally empty cells and visited cells. Use a separate visited structure if you need the original grid intact.

6. **Infinite recursion in flood fill.** If the target color equals the replacement color, the recursion never terminates (every visited cell still matches the condition). Check this upfront.

7. **Confusing DFS traversal order with processing order.** DFS visits nodes in a specific order, but the problem might require processing in reverse-finishing-order (topological sort). Do not assume DFS visit order is the answer.

## Key Takeaways

- DFS + connected components is the go-to approach for "count the groups" and "find all elements in a group" problems. Iterate over all nodes, DFS from each unvisited one, and each DFS discovers one complete component.
- For grid problems, DFS explores in all 4 (or 8) directions from each cell. Mark cells as visited immediately to prevent revisiting. The grid itself can serve as the visited structure if mutation is acceptable.
- Bipartite checking uses DFS with 2-coloring: assign alternating colors during traversal, and detect conflicts. A graph is bipartite if and only if it contains no odd-length cycle.
- For directed graphs, use three-state DFS (white/gray/black) for cycle detection. Two-state DFS only works correctly for undirected graphs.
- When components change dynamically (edges added over time), Union-Find is more efficient than re-running DFS. For static graphs, DFS is simpler and equally fast.
