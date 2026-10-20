---
domain: dsa
topic: heaps
title: "Heaps"
level: beginner
tags: [heap, priority-queue, binary-heap, heapify]
related: [dsa/trees-binary, dsa/sorting-comparison, dsa/graph-shortest-path]
references:
  - https://en.wikipedia.org/wiki/heaps
reviewed: false
last_reviewed: null
---

# Heaps

## What It Is

A heap is a complete binary tree that satisfies the **heap property:**

- **Min-Heap:** Every parent is less than or equal to its children. The root is the minimum element.
- **Max-Heap:** Every parent is greater than or equal to its children. The root is the maximum element.

A heap is not a fully sorted structure — it only guarantees the root is the min (or max). The left and right children have no ordering relationship with each other. This partial ordering is what makes heaps efficient: they maintain "just enough" order to quickly extract the extreme element.

A **priority queue** is the abstract data type (interface), and a heap is its most common implementation. Python's `heapq` module, Java's `PriorityQueue`, and C++'s `priority_queue` all use heaps internally.

## How It Works

Heaps are stored as arrays (not linked tree nodes). For a node at index `i`:
- **Left child:** `2i + 1`
- **Right child:** `2i + 2`
- **Parent:** `(i - 1) // 2`

This array representation is possible because heaps are **complete** binary trees — every level is fully filled except possibly the last, which is filled left to right. No gaps, no wasted space.

**Example min-heap as array:** `[1, 3, 5, 7, 9, 8, 6]`

```
         1
        / \
       3   5
      / \ / \
     7  9 8  6
```

### Insert (Push)

1. Add the new element at the end of the array (next available position in the last level).
2. **Bubble up (sift up):** Compare with parent. If smaller (min-heap), swap with parent. Repeat until heap property is satisfied or root is reached.

**Insert 2 into `[1, 3, 5, 7, 9, 8, 6]`:**
- Place at end: `[1, 3, 5, 7, 9, 8, 6, 2]`
- Index 7, parent at index 3 (value 7). 2 < 7, swap: `[1, 3, 5, 2, 9, 8, 6, 7]`
- Index 3, parent at index 1 (value 3). 2 < 3, swap: `[1, 2, 5, 3, 9, 8, 6, 7]`
- Index 1, parent at index 0 (value 1). 2 > 1, stop.

**Time:** O(log n) — at most the height of the tree.

### Extract Min/Max (Pop)

1. The root is the answer (min or max).
2. Replace the root with the last element in the array.
3. **Bubble down (sift down):** Compare with children. Swap with the smaller child (min-heap). Repeat until heap property is satisfied or a leaf is reached.

**Extract min from `[1, 2, 5, 3, 9, 8, 6, 7]`:**
- Remove 1. Replace root with last element (7): `[7, 2, 5, 3, 9, 8, 6]`
- Compare 7 with children 2 and 5. Swap with 2: `[2, 7, 5, 3, 9, 8, 6]`
- Compare 7 with children 3 and 9. Swap with 3: `[2, 3, 5, 7, 9, 8, 6]`
- Node 7 at index 3, children at indices 7 (out of bounds). Stop.

**Time:** O(log n).

### Heapify (Build Heap)

Convert an unsorted array into a heap.

**Naive approach:** Insert elements one by one. O(n log n).

**Optimal approach:** Start from the last non-leaf node (index `n/2 - 1`) and sift down each node. This is O(n) — not O(n log n) — because most nodes are near the bottom and need very few swaps. Mathematically, the sum of work is n/2 * 0 + n/4 * 1 + n/8 * 2 + ... which converges to O(n).

## Time & Space Complexity

| Operation | Complexity | Why |
|---|---|---|
| Insert (push) | O(log n) | Bubble up at most h levels |
| Extract min/max (pop) | O(log n) | Bubble down at most h levels |
| Peek min/max | O(1) | Root of the heap |
| Build heap (heapify) | O(n) | Bottom-up sift down |
| Search for arbitrary element | O(n) | Heap is not ordered for arbitrary search |
| Delete arbitrary element | O(n) find + O(log n) remove | Must find it first |
| Heap sort | O(n log n) | Build heap O(n) + n extractions O(log n) each |

**Space:** O(n) for the array. No additional pointers needed (unlike tree nodes).

## When to Use

- **You need the K largest/smallest elements** — maintain a heap of size K. O(n log k).
- **You need the min or max repeatedly** — heaps give O(1) peek and O(log n) extract.
- **You're merging K sorted lists** — min-heap of size K to always get the next smallest.
- **You need a running median** — two heaps (max-heap for lower half, min-heap for upper half).
- **Priority-based processing** — Dijkstra's algorithm, task scheduling, event-driven simulation.

**Use a sorted array instead when:** data is static and you just need the Kth element — use quickselect (O(n) average). Or use sorting (O(n log n)) when you need all elements in order.
**Use a balanced BST instead when:** you need both min and max, or arbitrary element deletion in O(log n).

## Common Patterns & Problems

### Top K Elements
Find the K largest (or smallest) elements from a collection.
- **Min-heap of size K (for K largest):** Iterate through elements. If heap size < K, push. Otherwise, if element > heap top, pop top and push element. Final heap contains K largest.
- **Complexity:** O(n log k) time, O(k) space.
- **Variation — K Closest Points to Origin:** Use a max-heap of size K, keyed by distance. O(n log k).
- **Alternative — Quickselect:** O(n) average but O(n^2) worst case. Better when you need only the Kth element, not all K.

### Merge K Sorted Lists
Given K sorted linked lists, merge them into one sorted list.
- Push the head of each list into a min-heap. Pop the smallest, add to result, push that node's next.
- **Complexity:** O(n log k) where n is total elements. Each of the n elements is pushed and popped once, each operation is O(log k).
- This is more efficient than merging pairs repeatedly, which is O(n log k) but with a worse constant.

### Running Median (Median Maintenance)
Maintain the median as elements are inserted one by one.
- **Two heaps:** A max-heap for the lower half, a min-heap for the upper half.
- **Invariant:** Max-heap size equals min-heap size (even total) or is one larger (odd total).
- **Insert:** If element <= max-heap top, push to max-heap. Else push to min-heap. Rebalance if sizes differ by more than 1.
- **Get median:** If sizes are equal, average of both tops. Otherwise, max-heap top.
- **Complexity:** O(log n) insert, O(1) median query.

### Kth Largest Element in a Stream
Design a class that returns the Kth largest element after each insertion.
- Maintain a min-heap of size K. The top is always the Kth largest.
- On insert: if heap size < K, push. If new element > heap top, pop and push. Return heap top.
- **Complexity:** O(log k) per insertion.

### Task Scheduler
Given tasks with cooldown periods, find the minimum time to complete all tasks.
- Use a max-heap to always process the most frequent task. After processing, the task goes into a cooldown queue. When cooldown expires, push back into the heap.
- **Complexity:** O(n log 26) = O(n) since there are at most 26 distinct tasks.

### Heap Sort
Sort an array using a heap.
1. Build a max-heap from the array. O(n).
2. Repeatedly extract the max, place it at the end of the array, and reduce heap size. Each extraction is O(log n), done n times.
- **Complexity:** O(n log n) time, O(1) extra space (in-place).
- **Comparison:** Unlike merge sort (O(n) extra space) and quicksort (O(n^2) worst case), heap sort is O(n log n) worst case and in-place. But it has poor cache locality, making it slower in practice than quicksort.

### Reorganize String
Rearrange a string so that no two adjacent characters are the same.
- Use a max-heap to always place the most frequent character. After placing, hold the character out of the heap for one round (to avoid adjacency), then re-insert.
- If the most frequent character has count > (n+1)/2, it's impossible.
- **Complexity:** O(n log 26) = O(n).

## Common Mistakes

1. **Confusing min-heap and max-heap usage** — For Top K largest, use a min-heap of size K (so you can efficiently discard elements smaller than the Kth largest). Using a max-heap of size n works but is less efficient. For Top K smallest, use a max-heap of size K. This inversion trips people up.

2. **Python's heapq is a min-heap only** — To simulate a max-heap, negate values: push `-val` and negate on pop. Don't forget to negate both on insert and extract.

3. **Not maintaining heap size for Top K** — If you push all n elements without popping, the heap grows to size n and operations become O(log n) instead of O(log k).

4. **Assuming heaps support efficient arbitrary deletion** — Finding an arbitrary element in a heap is O(n). If you need to delete by value, consider a "lazy deletion" approach (mark as deleted, skip on pop) or use a balanced BST instead.

5. **Forgetting heapify is O(n), not O(n log n)** — Building a heap from an unsorted array is O(n). This matters for heap sort's analysis and for interview explanations.

6. **Custom comparison in priority queues** — In Python, `heapq` compares tuples element by element. To sort by priority then by name: push `(priority, name)`. If priorities can tie and names aren't comparable, add a tiebreaker: `(priority, counter, name)`.

## Key Takeaways

- Heaps provide O(1) access to the min (or max) and O(log n) insert/extract. They are the standard implementation for priority queues.
- Top K problems are the bread and butter of heap interview questions. Use a min-heap of size K for K largest, max-heap of size K for K smallest.
- The two-heap technique (max-heap + min-heap) elegantly solves the running median problem in O(log n) per insertion.
- Building a heap from an unsorted array is O(n), not O(n log n). This is a commonly tested fact.
- Heaps are not fully sorted — they only guarantee the root is the extreme element. Don't use them when you need arbitrary element access or full ordering.
