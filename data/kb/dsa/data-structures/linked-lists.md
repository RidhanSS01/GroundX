---
domain: dsa
topic: linked-lists
title: "Linked Lists"
level: beginner
tags: [linked-list, singly-linked, doubly-linked, node]
related: [dsa/arrays, dsa/stacks, dsa/queues]
references:
  - https://en.wikipedia.org/wiki/linked_lists
reviewed: false
last_reviewed: null
---

# Linked Lists

## What It Is

A linked list is a linear data structure where each element (node) contains data and a pointer (reference) to the next node. Unlike arrays, linked list nodes are scattered across memory — they are not contiguous. This gives linked lists O(1) insertion and deletion at known positions, but sacrifices O(1) random access.

There are three main variants:

- **Singly Linked List:** Each node points to the next node. Traversal is one-direction only. The last node points to `null`.
- **Doubly Linked List:** Each node has pointers to both the next and previous nodes. Allows bidirectional traversal. Used in LRU caches and browser history.
- **Circular Linked List:** The last node points back to the first, forming a loop. Used in round-robin scheduling and circular buffers.

## How It Works

A singly linked list with values `[1, 2, 3]`:

```
head -> [1 | next] -> [2 | next] -> [3 | null]
```

**Insertion at head (O(1)):**
1. Create new node with value 0.
2. Set `new_node.next = head`.
3. Set `head = new_node`.
Result: `head -> [0 | next] -> [1 | next] -> [2 | next] -> [3 | null]`

**Deletion of node with value 2 (O(n) to find, O(1) to remove):**
1. Traverse to find the node before 2 (node with value 1).
2. Set `prev.next = prev.next.next` (skip over node 2).
Result: `head -> [0 | next] -> [1 | next] -> [3 | null]`

**Why a dummy head node helps:** Many linked list operations require special-casing the head node (e.g., deleting the head). A dummy (sentinel) node before the real head eliminates these special cases. You return `dummy.next` as the result.

## Time & Space Complexity

| Operation | Singly | Doubly | Why |
|---|---|---|---|
| Access by index | O(n) | O(n) | Must traverse from head |
| Search | O(n) | O(n) | Must traverse sequentially |
| Insert at head | O(1) | O(1) | Just update pointers |
| Insert at tail | O(n) or O(1)* | O(1)* | O(1) if tail pointer is maintained |
| Insert after given node | O(1) | O(1) | Update neighbor pointers |
| Delete head | O(1) | O(1) | Update head pointer |
| Delete given node | O(n) | O(1) | Singly: need previous. Doubly: have prev pointer |
| Delete by value | O(n) | O(n) | Must search first |

*With a tail pointer maintained separately.

**Space:** O(n) for n nodes. Each node has overhead for pointer(s): one pointer for singly, two for doubly linked.

## When to Use

- **Frequent insertions/deletions at arbitrary positions** — if you already have a reference to the node, removal is O(1) in a doubly linked list.
- **When you don't need random access** — if you only traverse sequentially, the lack of indexing doesn't matter.
- **Implementing stacks and queues** — linked lists make natural implementations with O(1) push/pop.
- **LRU Cache** — a doubly linked list combined with a hash map gives O(1) access, insertion, and eviction.

**Use arrays instead when:**
- You need frequent random access by index.
- Cache performance matters (arrays have better locality).
- Memory overhead per element is a concern (no pointer storage).

## Common Patterns & Problems

### Fast and Slow Pointers (Floyd's Tortoise and Hare)

This is the single most important linked list technique. Two pointers traverse the list — slow moves one step, fast moves two steps.

- **Cycle Detection:** If fast and slow meet, there is a cycle. If fast reaches null, there is no cycle. O(n) time, O(1) space.
- **Find Cycle Start:** After detection, reset one pointer to head. Move both one step at a time. They meet at the cycle start. Mathematical proof involves modular arithmetic on the cycle length.
- **Find Middle Node:** When fast reaches the end, slow is at the middle. For even-length lists, slow is at the first of the two middle nodes (or second, depending on initialization — be careful).
- **Find Kth Node From End:** Move fast K steps ahead, then move both one step at a time. When fast reaches null, slow is at the Kth node from end.

### Reversal Patterns

- **Reverse Entire List (iterative):** Maintain three pointers: `prev`, `curr`, `next_node`. At each step, point `curr.next` to `prev`, advance all three. O(n) time, O(1) space.
- **Reverse Entire List (recursive):** Base case: single node or null. Recursive call on `head.next`, then set `head.next.next = head` and `head.next = null`. O(n) time, O(n) space (call stack).
- **Reverse Between Positions m and n:** Find the node at position m-1, reverse the sublist from m to n, reconnect. Tricky pointer management — draw it out.
- **Reverse in K-Groups:** Reverse every k nodes. Count k nodes ahead, reverse that segment, connect to next segment. Used in LeetCode "Reverse Nodes in k-Group."

### Merge Operations

- **Merge Two Sorted Lists:** Standard merge procedure. Use a dummy head, compare current nodes from each list, attach smaller one. O(n + m) time, O(1) space.
- **Merge K Sorted Lists:** Use a min-heap of size k to efficiently select the next smallest node. O(n log k) time where n is total nodes.
- **Sort a Linked List:** Merge sort is the natural choice for linked lists (no random access needed). Find middle with fast/slow, recursively sort halves, merge. O(n log n) time, O(log n) space for recursion stack.

### Intersection and Overlap

- **Intersection of Two Lists:** If two lists converge, find the intersection node. Calculate lengths, advance the longer list by the difference, then walk both simultaneously. They meet at the intersection. O(n + m) time, O(1) space.

### Rearrangement

- **Palindrome Check:** Find middle, reverse second half, compare with first half, optionally restore. O(n) time, O(1) space.
- **Reorder List (L0 -> Ln -> L1 -> Ln-1 -> ...):** Find middle, reverse second half, interleave (merge alternating). O(n) time, O(1) space.
- **Partition List:** Given value x, all nodes less than x come before nodes greater than or equal to x. Maintain two separate lists (less and greater-equal), then connect them.

## Common Mistakes

1. **Losing references** — When you reassign `node.next`, the old next node becomes unreachable if you haven't saved a reference. Always save `next_node = curr.next` before modifying `curr.next`.

2. **Forgetting to handle the head** — Deletion or insertion at the head requires updating the head pointer itself. A dummy/sentinel node avoids this entirely.

3. **Null pointer exceptions** — Accessing `.next` on a null node crashes. Always check `if node is not None` before accessing `node.next`.

4. **Not handling single-node or empty lists** — Edge cases like an empty list (head is null) or a single-node list (head.next is null) often need special handling or break algorithms that assume at least two nodes.

5. **Infinite loops in cycle problems** — If you don't check for null properly in the fast/slow algorithm, you can loop forever when there is no cycle.

6. **Forgetting to terminate the list** — After operations like reversal or partitioning, the last node's `next` must be set to null. Forgetting this creates cycles.

## Key Takeaways

- Linked lists trade random access (O(n)) for efficient insertion/deletion at known positions (O(1)).
- The fast/slow pointer technique solves cycle detection, finding middles, and finding kth-from-end — all in O(1) space.
- Always use a dummy head node to simplify edge cases involving the head of the list.
- Reversal is the most tested linked list operation — practice both iterative and recursive versions until they are automatic.
- In real-world code, linked lists are less common than arrays due to poor cache performance, but they remain essential in interviews and for specific use cases like LRU caches.
