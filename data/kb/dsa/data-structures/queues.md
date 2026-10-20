---
domain: dsa
topic: queues
title: "Queues"
level: beginner
tags: [queue, fifo, deque, priority-queue]
related: [dsa/stacks, dsa/linked-lists, dsa/heaps]
references:
  - https://en.wikipedia.org/wiki/queues
reviewed: false
last_reviewed: null
---

# Queues

## What It Is

A queue is a linear data structure that follows the **First-In, First-Out (FIFO)** principle. The first element added is the first one removed — like a line at a grocery store. Elements are added at the rear (enqueue) and removed from the front (dequeue).

Variants include:

- **Simple Queue:** Basic FIFO. Add at rear, remove from front.
- **Circular Queue:** The rear wraps around to the front when space is available, avoiding wasted space in array-based implementations.
- **Deque (Double-Ended Queue):** Allows insertion and removal from both front and rear. Python's `collections.deque`, Java's `ArrayDeque`.
- **Priority Queue:** Elements are dequeued based on priority, not insertion order. Implemented with a heap (covered in the heaps document).

## How It Works

**Basic queue operations:**

```
enqueue(1): [1]          <- front is 1, rear is 1
enqueue(2): [1, 2]       <- front is 1, rear is 2
enqueue(3): [1, 2, 3]    <- front is 1, rear is 3
dequeue():  [2, 3]       <- returns 1, front is now 2
peek():     [2, 3]       <- returns 2, queue unchanged
dequeue():  [3]          <- returns 2, front is now 3
```

**Circular queue walkthrough:**

Array of capacity 5 with `front` and `rear` pointers:

1. Enqueue 1, 2, 3, 4: `[1, 2, 3, 4, _]`, front=0, rear=3
2. Dequeue 1, 2: `[_, _, 3, 4, _]`, front=2, rear=3
3. Enqueue 5, 6: `[6, _, 3, 4, 5]`, front=2, rear=0 (rear wraps around)

The wrap-around uses modular arithmetic: `rear = (rear + 1) % capacity`. This reuses the space freed by dequeues without shifting elements.

**Implementation options:**

1. **Array-based (circular):** Fixed capacity, O(1) enqueue/dequeue using modular arithmetic. No dynamic resizing unless you build it.
2. **Linked list-based:** Maintain head (front) and tail (rear) pointers. Enqueue at tail, dequeue at head. Both O(1). Unbounded capacity.
3. **Two-stack-based:** Push onto one stack, pop from the other. When the pop stack is empty, transfer all elements from the push stack (reversing order). Amortized O(1) per operation.

## Time & Space Complexity

| Operation | Queue | Deque | Why |
|---|---|---|---|
| Enqueue / Push back | O(1) | O(1) | Append at rear |
| Dequeue / Pop front | O(1) | O(1) | Remove from front |
| Push front | N/A | O(1) | Deque allows front insertion |
| Pop back | N/A | O(1) | Deque allows rear removal |
| Peek front | O(1) | O(1) | Read front element |
| Peek back | O(1)* | O(1) | Read rear element |
| Search | O(n) | O(n) | Must traverse |

*If rear pointer is maintained.

**Space:** O(n) for n elements. Circular queue uses exactly the allocated capacity; linked list queue uses extra space for pointers.

## When to Use

- **BFS (Breadth-First Search)** — queues are inseparable from BFS. Enqueue neighbors at each level, dequeue to process. This is the most common interview use.
- **Level-order processing** — processing items level by level in trees, graphs, or any layered structure.
- **Task scheduling** — round-robin scheduling, print queues, CPU scheduling.
- **Buffer between producer and consumer** — message queues, stream processing.
- **Sliding window maximum/minimum** — monotonic deque pattern.

**Use a stack instead when:** you need LIFO ordering (DFS, undo operations, parentheses matching).
**Use a priority queue instead when:** elements should be processed by priority rather than arrival order.

## Common Patterns & Problems

### BFS — Level-Order Traversal
BFS on a tree processes nodes level by level.
- Enqueue root. While queue is not empty, process all nodes at the current level (dequeue `size` nodes), enqueue their children.
- The "process one level at a time" pattern uses `level_size = len(queue)` at the start of each iteration.
- **Complexity:** O(n) time, O(w) space where w is the maximum width of the tree.
- **Variations:** Zigzag level order (alternate direction per level), right side view (last node of each level), level averages.

### BFS — Shortest Path in Unweighted Graph
BFS naturally finds the shortest path in an unweighted graph because it explores all nodes at distance d before distance d+1.
- Enqueue start node with distance 0. Mark as visited. For each dequeued node, enqueue unvisited neighbors with distance+1.
- The first time you reach the target is the shortest path.
- **Complexity:** O(V + E) time, O(V) space.

### BFS — Multi-Source BFS
Start BFS from multiple sources simultaneously.
- **Rotting Oranges:** Enqueue all rotten oranges initially. BFS expands rot layer by layer. The number of BFS levels is the answer.
- **Walls and Gates:** Enqueue all gates. BFS fills in distances to nearest gate.
- **Key insight:** Multi-source BFS is the same as adding a virtual source node connected to all starting points.

### Sliding Window Maximum (Monotonic Deque)
Given an array and window size k, find the maximum in each window position.
- Maintain a deque of indices in decreasing order of their values. When sliding the window:
  1. Remove indices from the front that are outside the window.
  2. Remove indices from the back that point to values smaller than the incoming element (they can never be the max).
  3. Push the new index to the back.
  4. The front of the deque is the maximum for the current window.
- **Complexity:** O(n) time — each element is added and removed from the deque at most once. O(k) space for the deque.
- This same pattern works for sliding window minimum (maintain increasing deque).

### Implement Queue Using Stacks
Use two stacks: `push_stack` and `pop_stack`.
- **Enqueue:** Push onto `push_stack`. O(1).
- **Dequeue:** If `pop_stack` is empty, transfer all elements from `push_stack` (which reverses them). Pop from `pop_stack`.
- **Amortized O(1):** Each element is moved at most once from push to pop stack. Total cost for n operations is O(n).
- This is a classic interview question that tests understanding of how two LIFOs can create a FIFO.

### Implement Stack Using Queues
Two approaches:
1. **Costly push:** On push, enqueue to empty queue, then transfer all from the other queue. Push is O(n), pop is O(1).
2. **Costly pop:** On pop, transfer all except last element to the other queue. Push is O(1), pop is O(n).
- Less practical than queue-using-stacks, but frequently asked.

### Design Hit Counter
Count hits in the past 5 minutes (300 seconds).
- Use a queue of timestamps. On `hit(t)`, enqueue t. On `getHits(t)`, dequeue all timestamps older than `t - 300`, return queue size.
- O(1) amortized hit, O(n) worst case getHits. Can optimize with circular buffer of size 300.

## Common Mistakes

1. **Forgetting to mark nodes as visited in BFS** — Without marking visited before enqueuing (not after dequeuing), nodes get added to the queue multiple times. This wastes time and can cause infinite loops in cyclic graphs.

2. **Visiting after dequeue vs before enqueue** — Mark nodes as visited when you enqueue them, not when you dequeue them. Marking on dequeue allows duplicate enqueues.

3. **Not tracking level boundaries in BFS** — If you need level-specific information (level count, level grouping), capture `level_size = len(queue)` before processing each level, then process exactly that many nodes.

4. **Using a Python list as a queue** — `list.pop(0)` is O(n) because it shifts all elements. Use `collections.deque` which gives O(1) `popleft()`.

5. **Circular queue full vs empty ambiguity** — When `front == rear`, is the queue full or empty? Standard solution: waste one slot (queue is full when `(rear + 1) % capacity == front`), or keep a separate count.

6. **Wrong monotonic deque direction** — For sliding window maximum, maintain a decreasing deque. For minimum, maintain an increasing deque. Confusing them gives wrong results.

## Key Takeaways

- Queues provide FIFO ordering. Their primary interview use is BFS — if you see "shortest path in unweighted graph" or "level-order," think queue.
- The monotonic deque is a powerful pattern that solves sliding window maximum/minimum in O(n), far better than the naive O(nk) approach.
- Multi-source BFS starts from all sources simultaneously and is the key technique for "spreading" problems (rotting oranges, fire escape, etc.).
- In Python, always use `collections.deque` for queue operations — never `list.pop(0)`.
- The two-stack queue implementation demonstrates an elegant amortized O(1) technique and is a frequently asked design question.
