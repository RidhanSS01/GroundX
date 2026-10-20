---
domain: dsa
topic: disjoint-set
title: "Disjoint Set (Union-Find)"
level: beginner
tags: [union-find, disjoint-set, path-compression, union-by-rank]
related: [dsa/graphs-representation, dsa/graph-mst]
references:
  - https://en.wikipedia.org/wiki/disjoint_set
reviewed: false
last_reviewed: null
---

# Disjoint Set (Union-Find)

## What It Is

A Disjoint Set (also called Union-Find) is a data structure that tracks a collection of non-overlapping sets. It supports two primary operations:

- **Find(x):** Determine which set element x belongs to (returns the set's representative, or "root").
- **Union(x, y):** Merge the sets containing x and y into a single set.

The key insight is that Union-Find answers connectivity questions — "are x and y in the same group?" — in nearly O(1) time after initial setup. This makes it the ideal tool for problems involving grouping, connected components, and cycle detection in undirected graphs.

Union-Find is one of the most elegant data structures in computer science. With two simple optimizations (path compression and union by rank), it achieves an amortized time complexity so close to O(1) that it's considered effectively constant for all practical purposes.

## How It Works

Each element points to a parent. The **root** of each tree is the representative of that set. Initially, every element is its own parent (each element is its own set).

**Initial state (5 elements, each its own set):**
```
parent: [0, 1, 2, 3, 4]
rank:   [0, 0, 0, 0, 0]

Sets: {0}, {1}, {2}, {3}, {4}
```

### Union(0, 1) — merge sets containing 0 and 1

1. Find root of 0 -> 0
2. Find root of 1 -> 1
3. Make one root point to the other. Using union by rank, attach the shorter tree under the taller tree. Both have rank 0, so pick one (say, make 1's parent = 0, increment rank of 0).

```
parent: [0, 0, 2, 3, 4]
rank:   [1, 0, 0, 0, 0]

Sets: {0, 1}, {2}, {3}, {4}
    Tree: 0
          |
          1
```

### Union(2, 3) — merge sets containing 2 and 3

```
parent: [0, 0, 2, 2, 4]
rank:   [1, 0, 1, 0, 0]

Sets: {0, 1}, {2, 3}, {4}
```

### Union(0, 3) — merge sets containing 0 and 3

1. Find root of 0 -> 0
2. Find root of 3 -> parent[3] = 2, parent[2] = 2. Root is 2.
3. Union by rank: rank[0] = 1, rank[2] = 1. Equal ranks, so make 2 point to 0, increment rank of 0.

```
parent: [0, 0, 0, 2, 4]
rank:   [2, 0, 1, 0, 0]

Sets: {0, 1, 2, 3}, {4}
    Tree:   0
           / \
          1   2
              |
              3
```

### Find(3) with path compression

Without path compression: find(3) -> parent is 2 -> parent is 0 -> root is 0. Traversed 2 edges.

**With path compression:** After finding the root, point every node along the path directly to the root.

After `find(3)`:
```
parent: [0, 0, 0, 0, 4]  <- node 3 now points directly to 0

    Tree:   0
          / | \
         1  2  3
```

Next time `find(3)` is called, it's O(1) — direct parent is the root.

### The Two Optimizations

**Path Compression:** During `find(x)`, make every node on the path point directly to the root. This flattens the tree, so future finds are faster.

```python
def find(x):
    if parent[x] != x:
        parent[x] = find(parent[x])  # Recursive path compression
    return parent[x]
```

**Union by Rank (or Size):** When merging two trees, attach the shorter (lower rank) tree under the taller (higher rank) tree. This prevents the tree from becoming a long chain.

```python
def union(x, y):
    root_x, root_y = find(x), find(y)
    if root_x == root_y:
        return False  # Already in the same set
    if rank[root_x] < rank[root_y]:
        parent[root_x] = root_y
    elif rank[root_x] > rank[root_y]:
        parent[root_y] = root_x
    else:
        parent[root_y] = root_x
        rank[root_x] += 1
    return True  # Merged successfully
```

## Time & Space Complexity

| Operation | Without optimizations | With path compression + union by rank |
|---|---|---|
| Find | O(n) worst case | O(alpha(n)) amortized |
| Union | O(n) worst case | O(alpha(n)) amortized |
| Connected (find + compare) | O(n) worst case | O(alpha(n)) amortized |

**alpha(n)** is the **inverse Ackermann function.** It grows so slowly that for any practical input size (even 10^80, the number of atoms in the universe), alpha(n) <= 4. For all intents and purposes, operations are O(1).

**Space:** O(n) for the parent and rank arrays.

**Without optimizations:** A naive union can create a linear chain (like a linked list), making find O(n). Path compression alone gives O(log n) amortized. Union by rank alone gives O(log n). Together, they give O(alpha(n)).

## When to Use

- **Connected components** — determine if two nodes are in the same component, or count the number of components. Faster than BFS/DFS when processing edges one at a time.
- **Cycle detection in undirected graphs** — if union(u, v) finds that u and v already have the same root, adding edge (u, v) would create a cycle.
- **Kruskal's MST algorithm** — sort edges by weight, add each edge if it doesn't create a cycle (checked via union-find).
- **Dynamic connectivity** — elements are connected/disconnected over time, and you need to answer "are x and y connected?" queries.
- **Accounts merge / grouping** — merge groups based on shared attributes (e.g., shared email addresses).

**Use BFS/DFS instead when:**
- You need the actual path between two nodes (union-find only answers connectivity, not path).
- You need shortest path information.
- The graph is given all at once and you only need to traverse it once.

**Use union-find instead of BFS/DFS when:**
- Edges are added incrementally and you need connectivity checks between additions.
- You're processing edges in some order (like by weight for MST).

## Common Patterns & Problems

### Number of Connected Components
Given n nodes and a list of edges, find the number of connected components.
- Initialize n sets. For each edge (u, v), union(u, v). Count the number of distinct roots.
- **Complexity:** O(n + E * alpha(n)) which is effectively O(n + E).
- **Alternative:** BFS/DFS in O(n + E). Union-Find is often cleaner when edges are given as a list.

### Redundant Connection (Cycle Detection)
Given a graph that is a tree plus one extra edge, find the edge that creates the cycle.
- Process edges in order. For each edge (u, v), if find(u) == find(v), this edge creates a cycle — return it.
- **Complexity:** O(E * alpha(n)).
- **Key insight:** In a tree with n nodes, there are exactly n-1 edges. The nth edge creates a cycle.

### Accounts Merge
Given a list of accounts where each account has a name and a list of emails, merge accounts that share at least one email.
- Map each email to an ID. For each account, union all its emails together. Group emails by their root. Reconstruct accounts.
- **Complexity:** O(n * k * alpha(n * k)) where k is emails per account.
- This is a classic union-find grouping problem — the shared email is the "edge" connecting accounts.

### Kruskal's Minimum Spanning Tree
Find the MST of a weighted graph.
1. Sort all edges by weight.
2. For each edge (u, v, w) in sorted order: if find(u) != find(v), add the edge to MST and union(u, v). Otherwise, skip (it would create a cycle).
3. Stop when MST has V-1 edges.
- **Complexity:** O(E log E + E * alpha(V)) = O(E log E). Sorting dominates.

### Earliest Time When Everyone Becomes Friends
Given a list of friendship events with timestamps, find the earliest time when all people are connected.
- Sort events by timestamp. Process each event with union. After each union, check if the number of components is 1 (everyone is connected). Return the timestamp.
- **Complexity:** O(E log E + E * alpha(n)).
- **Tracking component count:** Initialize `count = n`. Each successful union (where roots differ) decrements count by 1.

### Number of Islands II
Given a grid, land cells are added one at a time. After each addition, report the number of islands.
- Each cell is a potential node. When a land cell is added, union it with all adjacent land cells. Track the component count.
- **Complexity:** O(k * alpha(m*n)) per addition, where k is number of additions.
- This problem is hard with BFS/DFS (re-traversal needed after each addition) but natural with union-find.

### Graph Valid Tree
Determine if a graph with n nodes and given edges forms a valid tree.
- A tree has exactly n-1 edges and is connected. Process each edge with union. If any union finds a cycle (same root), return false. After all edges, check that there's exactly 1 component.
- **Complexity:** O(E * alpha(n)).

### Longest Consecutive Sequence
Find the length of the longest consecutive sequence in an unsorted array.
- For each number, union it with number+1 and number-1 if they exist. Track set sizes. Return the maximum set size.
- **Alternative (and often simpler):** Use a hash set and expand from each number that is the start of a sequence. O(n).

## Common Mistakes

1. **Forgetting path compression** — Without it, find can degrade to O(n), making the overall algorithm much slower. Always include path compression in your find function.

2. **Forgetting union by rank** — Without it, naive union can create a linear chain. While path compression alone gives O(log n) amortized, the combination gives O(alpha(n)).

3. **Not checking if roots are the same before union** — `union(x, y)` should first check `if root_x == root_y: return`. Without this check, you might count a "successful" union that didn't actually merge anything, leading to wrong component counts.

4. **Not tracking component count** — Many problems need the number of components. Initialize `count = n`, decrement on each successful union. Don't recount by scanning all roots (that's O(n) each time).

5. **Using union-find for directed graphs** — Union-find works on undirected graphs. For directed graph cycle detection, use DFS with 3-color marking. Union-find doesn't respect edge direction.

6. **Confusing rank with size** — Rank and size are two different union strategies. Rank tracks tree height (doesn't change with path compression). Size tracks the number of elements (union by size attaches smaller tree to larger). Both work, but don't mix them.

7. **Index mapping for non-integer elements** — When elements are strings, coordinates, or other types, map them to integer indices first. Use a hash map: `id[element] = next_available_id`.

## Key Takeaways

- Union-Find answers "are x and y in the same group?" in effectively O(1) amortized time with path compression and union by rank.
- The two optimizations — path compression (flatten trees during find) and union by rank (attach shorter tree to taller) — are essential. Without them, performance degrades to O(n) per operation.
- Union-Find excels at incremental connectivity problems: edges are added one at a time, and you need connectivity queries between additions. BFS/DFS is better for one-shot traversals.
- Cycle detection in undirected graphs: if `find(u) == find(v)` before processing edge (u, v), adding that edge creates a cycle. This is the foundation of Kruskal's algorithm.
- Always track the component count by decrementing on each successful union, rather than recomputing it by scanning all elements.
