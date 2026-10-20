---
domain: dsa
topic: trees-advanced
title: "Advanced Trees"
level: beginner
tags: [avl, red-black-tree, b-tree, self-balancing]
related: [dsa/trees-bst, dsa/trees-binary]
references:
  - https://en.wikipedia.org/wiki/trees_advanced
reviewed: false
last_reviewed: null
---

# Advanced Trees

## What It Is

Advanced tree structures solve problems that basic binary trees and BSTs cannot handle efficiently. Each addresses a specific limitation:

- **AVL Trees:** Self-balancing BSTs that guarantee O(log n) operations by maintaining strict height balance.
- **Red-Black Trees:** Self-balancing BSTs with looser balance constraints than AVL, resulting in faster insertions/deletions at the cost of slightly taller trees.
- **B-Trees:** Multi-way search trees designed for disk-based storage, minimizing I/O operations. The backbone of databases and file systems.
- **Segment Trees:** Enable O(log n) range queries and point updates on arrays (sum, min, max over a range).
- **Fenwick Trees (Binary Indexed Trees):** A simpler, more space-efficient alternative to segment trees for prefix sum queries and point updates.

You will rarely implement AVL or Red-Black trees from scratch in interviews, but understanding when and why they are used is expected. Segment trees and Fenwick trees are more commonly asked in competitive programming and advanced interviews.

## How It Works

### AVL Trees

An AVL tree is a BST where the **balance factor** (height of left subtree minus height of right subtree) of every node is -1, 0, or 1.

When an insertion or deletion violates this balance, the tree performs **rotations** to restore it:

- **Left Rotation (LL case):** Right child becomes new root, original root becomes its left child.
- **Right Rotation (RR case):** Left child becomes new root, original root becomes its right child.
- **Left-Right Rotation (LR case):** Left rotate the left child, then right rotate the root.
- **Right-Left Rotation (RL case):** Right rotate the right child, then left rotate the root.

**Example — inserting 3, 2, 1 into an AVL tree:**

```
Insert 3:    3
Insert 2:    3       (balance factor of 3 = 1, OK)
            /
           2
Insert 1:    3       (balance factor of 3 = 2, violation!)
            /
           2
          /
         1

Right rotation at 3:
           2
          / \
         1   3       (balanced)
```

### Red-Black Trees

A Red-Black tree is a BST where each node is colored red or black, satisfying these rules:

1. Root is black.
2. No two consecutive red nodes (a red node's children must be black).
3. Every path from root to a null leaf has the same number of black nodes (black-height).

These rules guarantee that the longest path is at most twice the shortest, bounding the height to O(log n). Rebalancing uses rotations and recoloring.

**AVL vs Red-Black:**
- AVL trees are more strictly balanced: lookup is slightly faster.
- Red-Black trees do fewer rotations on insert/delete: modification is slightly faster.
- Java's `TreeMap`, C++'s `std::map`, and Linux's CFS scheduler use Red-Black trees.

### B-Trees

A B-tree of order m allows each node to have up to m children and m-1 keys. All leaves are at the same depth.

**Why B-trees for databases:** Disk reads are expensive. A B-tree node is sized to match a disk page (e.g., 4KB), so reading one node is one disk I/O. With a branching factor of, say, 1000, a tree of height 3 can hold 1 billion keys — meaning any lookup requires at most 3 disk reads.

**B+ trees** (the variant used in practice) store all data in leaf nodes and link leaves together for efficient range scans. Internal nodes store only keys for routing.

### Segment Trees

A segment tree is a binary tree built over an array where each node represents an interval (segment) of the array.

**Example — range sum on array `[1, 3, 5, 7, 9, 11]`:**

```
                  [0-5]: 36
                /          \
          [0-2]: 9        [3-5]: 27
          /    \          /      \
     [0-1]: 4  [2]: 5  [3-4]: 16  [5]: 11
     /    \             /      \
  [0]: 1  [1]: 3    [3]: 7  [4]: 9
```

- **Build:** O(n). Create nodes bottom-up, each storing the sum (or min/max) of its range.
- **Query (sum of range [2, 4]):** Start at root. If current range is completely within [2, 4], return value. If no overlap, return 0. Otherwise, query both children and combine. O(log n).
- **Update (change index 3 to 10):** Update the leaf, then propagate changes up to root. O(log n).

**Lazy propagation:** When you need range updates (e.g., add 5 to all elements in [2, 4]), propagate updates lazily — mark a node as "pending" and only push the update down when its children are queried. This keeps range updates at O(log n).

### Fenwick Trees (Binary Indexed Trees)

A Fenwick tree is an array-based structure that supports:
- **Point update:** Add a value to an index. O(log n).
- **Prefix sum query:** Sum of elements from index 0 to i. O(log n).

The key trick is using binary representation of indices. Each index `i` in the Fenwick array stores the sum of a specific range of the original array, determined by the lowest set bit of `i`.

- **Update index i:** Add to position i, then move to `i + (i & -i)` (add lowest set bit), repeat until out of bounds.
- **Query prefix sum to i:** Add value at position i, then move to `i - (i & -i)` (remove lowest set bit), repeat until 0.

**Range sum [L, R]:** Compute `prefix(R) - prefix(L-1)`.

Fenwick trees are simpler to implement than segment trees (about 10 lines of code) and use less memory, but they only support operations that have an inverse (like sum). For range min/max, you need a segment tree.

## Time & Space Complexity

| Structure | Search | Insert | Delete | Space | Notes |
|---|---|---|---|---|---|
| AVL Tree | O(log n) | O(log n) | O(log n) | O(n) | Guaranteed balanced, up to 2 rotations per insert |
| Red-Black Tree | O(log n) | O(log n) | O(log n) | O(n) | At most 2 rotations per insert, 3 per delete |
| B-Tree (order m) | O(log_m n) | O(log_m n) | O(log_m n) | O(n) | Height is O(log_m n), optimized for disk I/O |
| Segment Tree | O(log n) query | O(log n) update | N/A | O(4n) | Supports range queries and point/range updates |
| Fenwick Tree | O(log n) prefix query | O(log n) update | N/A | O(n) | Simpler than segment tree, less flexible |

## When to Use

- **AVL Tree:** When you need guaranteed O(log n) lookups and the dataset has more reads than writes (e.g., dictionary lookups).
- **Red-Black Tree:** When insertions and deletions are frequent. This is why most standard library implementations use Red-Black trees — they balance the tree with fewer structural changes.
- **B-Tree / B+ Tree:** When data lives on disk and minimizing I/O is critical. Databases (PostgreSQL, MySQL) and file systems (NTFS, ext4) use B+ trees.
- **Segment Tree:** When you need repeated range queries (sum, min, max) on a mutable array. Classic use cases: range sum with updates, range minimum query, counting inversions.
- **Fenwick Tree:** When you need prefix sums with point updates and want a simpler implementation than a segment tree. If you also need range updates or non-invertible operations (min/max), use a segment tree instead.

## Common Patterns & Problems

### Range Sum Query — Mutable
Given an array, support `update(i, val)` and `sumRange(l, r)`.
- **Segment tree:** Build in O(n), update and query in O(log n).
- **Fenwick tree:** Same complexities, simpler code.
- **Naive approach:** Update is O(1), query is O(n). Prefix array: query is O(1), update is O(n). Both structures balance these to O(log n) each.

### Count of Smaller Numbers After Self
For each element in an array, count how many elements to its right are smaller.
- Process from right to left. Use a Fenwick tree indexed by value (after coordinate compression). For each element, query prefix sum up to value-1, then update the tree at the current value.
- O(n log n) time.

### Range Minimum Query (RMQ)
Find the minimum in a range [L, R].
- **Segment tree:** O(log n) per query, O(n) build. Supports updates.
- **Sparse table:** O(1) per query, O(n log n) build. Does not support updates.
- Choose based on whether the data is mutable.

### Interval Scheduling / Interval Trees
When you need to efficiently find all intervals that overlap with a query point or interval.
- **Interval tree:** A balanced BST augmented with max endpoint in subtree. Query is O(log n + k) where k is the number of overlapping intervals.

### Order Statistics
Find the kth smallest element or the rank of an element in a dynamic set.
- **Augmented BST (AVL or Red-Black):** Each node stores the size of its subtree. Select and rank operations are O(log n).
- **Fenwick tree:** Can also support this with coordinate compression.

## Common Mistakes

1. **Trying to implement AVL/Red-Black from scratch in an interview** — Unless specifically asked, use the concept and the standard library implementation. Focus on knowing when to use them and their guarantees.

2. **Confusing segment tree size** — A segment tree for an array of size n needs up to 4n nodes (not 2n). The reason is that the tree is built on the next power of 2 >= n, and has internal + leaf nodes.

3. **Off-by-one in Fenwick tree** — Fenwick trees are 1-indexed. Index 0 doesn't work because `0 & -0 = 0`, creating an infinite loop. Always add 1 to convert from 0-indexed arrays.

4. **Forgetting lazy propagation** — If a segment tree needs range updates, lazy propagation is essential. Without it, range updates are O(n).

5. **Using a segment tree when a simpler structure suffices** — If you only need prefix sums with no updates, a prefix sum array is O(1) per query. If you only need point updates and prefix queries, a Fenwick tree is simpler. Reach for segment trees only when you need both range queries and updates (or range updates with lazy propagation).

6. **Misunderstanding B-tree node capacity** — A B-tree of order m has at most m children and m-1 keys per node. The minimum fill is ceil(m/2) children (except root). Getting this wrong in system design discussions is a red flag.

## Key Takeaways

- AVL and Red-Black trees guarantee O(log n) for all BST operations. AVL is better for read-heavy workloads; Red-Black is better for write-heavy. Know which your language's standard library uses.
- B-trees are optimized for disk-based access patterns. Understanding them is essential for database and system design interviews.
- Segment trees handle range queries with point or range updates in O(log n). They are the go-to structure when you need to repeatedly query aggregates over subranges of a mutable array.
- Fenwick trees are a simpler, space-efficient alternative to segment trees for prefix sum + point update problems. They require about 10 lines of code to implement.
- In interviews, you will rarely need to implement self-balancing trees from scratch, but you must understand their guarantees and trade-offs. For segment trees and Fenwick trees, be prepared to implement them.
