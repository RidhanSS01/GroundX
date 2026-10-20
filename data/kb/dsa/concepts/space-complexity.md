---
domain: dsa
topic: space-complexity
title: "Space Complexity"
level: beginner
tags: [space-complexity, auxiliary-space, in-place, stack-space]
related: [dsa/time-complexity, dsa/problem-solving-approach]
references:
  - https://en.wikipedia.org/wiki/space_complexity
reviewed: false
last_reviewed: null
---

# Space Complexity

## What It Is

Space complexity measures the total amount of memory an algorithm uses as a function of input size. Like time complexity, it is expressed using asymptotic notation (Big-O). Space complexity answers: "How much extra memory does this algorithm need beyond the input itself?"

There are two important distinctions:
- **Auxiliary space:** Extra memory used by the algorithm, NOT including the input. This is what most people mean when they discuss space complexity in interviews.
- **Total space:** Auxiliary space PLUS the space for the input. Relevant when discussing the overall memory footprint.

For example, merge sort takes O(n) auxiliary space (for the temporary arrays during merging) and O(n) total space. Insertion sort takes O(1) auxiliary space (it sorts in-place) and O(n) total space.

In interviews, when asked "what is the space complexity?", they almost always mean auxiliary space.

## How It Works

**Counting space usage:**

Space is consumed by:
1. **Variables and data structures:** Arrays, hash maps, stacks, queues. An array of size n uses O(n) space.
2. **Recursion call stack:** Each recursive call adds a frame to the call stack. A recursion depth of d uses O(d) space, even if no explicit data structures are created.
3. **Output space:** Some definitions include the output; others exclude it. Clarify with your interviewer. In most discussions, output space is excluded.

**Walk-through — analyzing space for different approaches to finding duplicates:**

Given an array of n integers, determine if any value appears twice.

**Approach 1 — Brute force (nested loops):**
```
for i in range(n):
    for j in range(i+1, n):
        if nums[i] == nums[j]: return True
```
Auxiliary space: O(1). Only uses loop variables.

**Approach 2 — Hash set:**
```
seen = set()
for num in nums:
    if num in seen: return True
    seen.add(num)
```
Auxiliary space: O(n). The set can hold up to n elements.

**Approach 3 — Sort first:**
```
nums.sort()
for i in range(1, n):
    if nums[i] == nums[i-1]: return True
```
Auxiliary space: O(1) if the sort is in-place (like heapsort), O(n) if the sort uses extra space (like merge sort), or O(log n) for the recursion stack in quicksort/introsort. Modifies the input.

This illustrates the central space-time tradeoff: Approach 1 uses O(1) space but O(n^2) time. Approach 2 uses O(n) space but O(n) time. Approach 3 balances in between.

## Time & Space Complexity

**Space usage of common data structures:**

| Data Structure | Space | Notes |
|----------------|-------|-------|
| Array / List of n elements | O(n) | Contiguous memory |
| Hash Map / Hash Set of n entries | O(n) | Plus overhead for load factor |
| Stack / Queue of n elements | O(n) | |
| Linked List of n nodes | O(n) | Extra pointer storage per node |
| Binary Tree of n nodes | O(n) | Plus left/right pointers |
| Adjacency List (V vertices, E edges) | O(V + E) | |
| Adjacency Matrix (V vertices) | O(V^2) | Sparse graphs waste space |
| 2D matrix (m x n) | O(m * n) | |
| Trie of n strings, max length L | O(n * L * alphabet_size) | Worst case |

**Space from recursion:**

| Algorithm | Max Recursion Depth | Stack Space |
|-----------|-------------------|-------------|
| Binary search | O(log n) | O(log n) |
| Merge sort | O(log n) | O(log n) + O(n) merge buffer |
| Quick sort (balanced) | O(log n) | O(log n) |
| Quick sort (worst) | O(n) | O(n) |
| DFS on tree | O(h) where h = height | O(n) worst for skewed tree |
| DFS on graph | O(V) | O(V) |
| Fibonacci naive | O(n) | O(n) |
| Generating subsets | O(n) | O(n) recursion + O(2^n) output |

## When to Use

Space complexity matters when:
- **Memory is constrained:** Embedded systems, large datasets that barely fit in RAM.
- **Choosing between algorithms:** In-place sorting (heapsort O(1) extra) vs. merge sort (O(n) extra).
- **Interview discussions:** Being able to articulate the space-time tradeoff is essential.
- **Scaling decisions:** An O(n^2) space algorithm for n=10^5 needs 10 GB+ of memory.

**Key decision points:**
- If you can solve it in O(1) space with the same time complexity, do it.
- If O(1) space requires worse time complexity, state the tradeoff and ask which is preferred.
- If the problem says "do it in-place," O(1) auxiliary space is required.

## Common Patterns & Problems

### 1. In-Place Algorithms

An in-place algorithm uses O(1) auxiliary space — it works by modifying the input directly rather than creating new data structures.

**Examples:**
- **Reverse an array:** Swap elements from both ends toward the middle. O(1) space.
- **Dutch National Flag (3-way partition):** Sort an array of 0s, 1s, 2s using three pointers. O(1) space.
- **Remove duplicates from sorted array:** Overwrite duplicates with a write pointer. O(1) space.
- **Rotate array by k positions:** Three reverses (reverse all, reverse first k, reverse last n-k). O(1) space.

In-place algorithms are harder to implement correctly but use minimal memory. They modify the input, which may or may not be acceptable.

### 2. Recursion Stack Space

Every recursive call consumes stack memory. This is often the hidden space cost that candidates forget to mention.

**Controlling recursion depth:**
- **Tail recursion:** Some languages (not Python, not Java) optimize tail calls to O(1) stack space. In practice, convert to iteration.
- **Iterative conversion:** Any recursive algorithm can be converted to iterative using an explicit stack. This makes the space cost visible and avoidable if the algorithm does not need to "remember" the call hierarchy.
- **Balanced recursion:** Quicksort can be implemented to recurse on the smaller partition first and iterate on the larger, bounding recursion depth to O(log n).

**Example — DFS space analysis:**
DFS on a balanced binary tree: recursion depth = O(log n). DFS on a skewed tree (essentially a linked list): recursion depth = O(n). When the problem says "tree could be skewed," the space is O(n).

### 3. Space-Time Tradeoffs

Many optimizations trade space for time:

| Technique | Space Cost | Time Savings |
|-----------|-----------|-------------|
| Hash map for O(1) lookup | O(n) | Avoids O(n) scan per query |
| Memoization / DP table | O(n) or O(n^2) | Avoids recomputing subproblems |
| Prefix sum array | O(n) | O(1) range queries vs O(n) |
| Trie for prefix matching | O(n * L) | O(L) lookup vs O(n * L) brute force |
| Adjacency list vs matrix | O(V + E) vs O(V^2) | Sparse graphs save space with list |
| Bit manipulation | O(1) | Encode boolean arrays as bits |

**When to prefer time over space:** Most interview problems and production systems. Memory is cheaper than CPU time, and O(n) space is usually acceptable.

**When to prefer space over time:** Extremely large datasets (n > 10^8), embedded systems, or when the problem explicitly asks for O(1) space.

### 4. Space Optimization in Dynamic Programming

Many DP problems have a 2D table but only need the previous row to compute the current row. This reduces space from O(n * m) to O(min(n, m)).

**Example — Longest Common Subsequence:**
- Full DP table: O(n * m) space.
- Optimized: keep only two rows (previous and current): O(min(n, m)) space.
- The tradeoff: you lose the ability to reconstruct the actual subsequence (not just its length).

**Example — 0/1 Knapsack:**
- Full DP table: O(n * W) space.
- Optimized: single 1D array of size W+1, filled in reverse order: O(W) space.

**Example — Fibonacci:**
- DP table: O(n) space.
- Optimized: keep only the last two values: O(1) space.

### 5. Bit Manipulation for Space Reduction

When each element needs only a boolean (visited/not visited) or a small integer, bits can replace full integers or booleans:

- A boolean array of 32 elements can be replaced by a single 32-bit integer.
- A visited set for a graph with <= 20 nodes can be a bitmask.
- Subset enumeration for n <= 20 elements uses bitmask DP with O(2^n) states, each state encoded as an integer.

This reduces space by a factor of 32 or 64 compared to using boolean arrays.

## Common Mistakes

1. **Forgetting recursion stack space.** A recursive solution might create no explicit data structures but still use O(n) space due to the call stack. Always account for recursion depth.

2. **Claiming O(1) space when sorting with library functions.** Python's `sorted()` creates a new list — O(n) space. Java's `Arrays.sort()` uses O(log n) for primitives (dual-pivot quicksort) but O(n) for objects (TimSort). Know your language.

3. **Not accounting for the output.** If the problem asks you to return a list of n elements, the output itself is O(n). Usually this is not counted against you, but be prepared to discuss it.

4. **Confusing auxiliary space with total space.** If you create a copy of the input array, that is O(n) auxiliary space. If you modify the input in-place, auxiliary space is O(1), but you have destroyed the original data.

5. **Forgetting hash map overhead.** A hash map storing n entries uses more than n units of memory. The load factor (typically 0.75) means the underlying array is larger than n, and each entry has overhead for the hash, key, value, and linked-list/tree pointers. For rough analysis, O(n) is correct, but the constant factor is significant for very large n.

6. **Ignoring string space in string problems.** Building a new string of length n costs O(n) space. In languages where strings are immutable (Java, Python), concatenation in a loop creates a new string each time — O(n) space per concatenation, O(n^2) total. Use StringBuilder or list joins instead.

7. **Not mentioning space when asked for complexity.** Always state both time and space complexity. "This solution is O(n log n) time and O(n) space" is a complete answer. Only stating time is incomplete.

## Key Takeaways

- Space complexity measures extra memory used by the algorithm. In interviews, this means auxiliary space — memory beyond the input and output.
- Recursion depth is a hidden space cost. Every recursive call adds a frame to the stack. A recursion depth of n means O(n) space, even without any data structures.
- In-place algorithms use O(1) auxiliary space by modifying the input. They are preferred when the problem allows input mutation and space is a concern.
- The most common space-time tradeoff: use O(n) extra space (hash map, DP table, prefix sum) to reduce time from O(n^2) to O(n). This tradeoff is almost always worth making.
- For DP problems, check if you can reduce space from O(n^2) to O(n) by keeping only the necessary rows or states. This is one of the most frequently asked follow-up optimizations in interviews.
