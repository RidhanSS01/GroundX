---
domain: dsa
topic: hash-maps
title: "Hash Maps"
level: beginner
tags: [hash-map, hash-table, collision, chaining, open-addressing]
related: [dsa/arrays, dsa/strings, dsa/time-complexity]
references:
  - https://en.wikipedia.org/wiki/hash_maps
reviewed: false
last_reviewed: null
---

# Hash Maps

## What It Is

A hash map (also called hash table, dictionary, or associative array) is a data structure that maps keys to values using a **hash function**. The hash function converts a key into an array index, allowing average-case O(1) lookup, insertion, and deletion. This makes hash maps one of the most frequently used data structures in both interviews and production code.

In different languages: Python's `dict`, Java's `HashMap`, C++'s `unordered_map`, JavaScript's `Map` (or plain objects for string keys).

A **hash set** is the same concept but stores only keys (no values). It answers "does this element exist?" in O(1). Python's `set`, Java's `HashSet`.

## How It Works

**Step-by-step mechanics:**

1. **Hash function:** Takes a key (e.g., the string `"alice"`) and produces an integer (e.g., `394812`).
2. **Index mapping:** The integer is mapped to an array index using modulo: `index = hash("alice") % array_size`. If the array has 16 slots and the hash is 394812, the index is `394812 % 16 = 12`.
3. **Store:** Place the key-value pair at that index.
4. **Retrieve:** Hash the key again, go to the computed index, return the value.

**Collision handling** — when two different keys hash to the same index:

### Chaining (Separate Chaining)
Each array slot holds a linked list (or another collection). Colliding entries are appended to the list at that index.
- **Lookup:** Hash to index, then traverse the list to find the exact key. Average O(1) if the list stays short. Worst case O(n) if all keys collide.
- **Pros:** Simple, gracefully handles high load.
- **Cons:** Extra memory for list pointers, poor cache locality.

### Open Addressing
All entries are stored directly in the array. On collision, probe for the next open slot.
- **Linear probing:** Check index+1, index+2, etc. Simple but causes clustering (clumps of occupied slots).
- **Quadratic probing:** Check index+1, index+4, index+9, etc. Reduces clustering.
- **Double hashing:** Use a second hash function to determine probe step size. Best distribution.
- **Pros:** Better cache locality (no linked lists), less memory overhead.
- **Cons:** Performance degrades as the table fills up. Deletion requires "tombstone" markers.

### Load Factor and Resizing
The **load factor** is `n / capacity` (number of entries / array size). When it exceeds a threshold (typically 0.75), the hash map resizes:
1. Allocate a new array (usually 2x the size).
2. Rehash every existing entry into the new array.
3. Discard the old array.

Resizing is O(n), but it happens infrequently enough that amortized insertion remains O(1).

## Time & Space Complexity

| Operation | Average | Worst Case | Why |
|---|---|---|---|
| Insert | O(1) | O(n) | O(1) with good hash function; O(n) if all keys collide |
| Lookup | O(1) | O(n) | Same reasoning as insert |
| Delete | O(1) | O(n) | Same reasoning as insert |
| Iteration | O(n + m) | O(n + m) | n entries, m capacity (must visit empty slots too) |

**Space:** O(n) for n entries, plus overhead for the underlying array (which is larger than n due to load factor < 1).

**Why average O(1):** With a good hash function and reasonable load factor, collisions are rare. Each bucket contains on average 1 or fewer elements, making lookup constant time. The worst case (all elements in one bucket) is theoretical with proper hash functions.

## When to Use

- **Fast lookup by key** — the primary use case. "Have I seen this before?" → O(1).
- **Counting frequencies** — count occurrences of each element in O(n).
- **Grouping elements** — group by some computed key (anagram grouping, categorization).
- **Removing duplicates** — convert to a set.
- **Caching / memoization** — store computed results keyed by input.
- **Two-sum and complement problems** — store values with their indices for instant complement lookup.

**Use a tree map (balanced BST) instead when:**
- You need keys in sorted order.
- You need range queries (all keys between A and B).
- You need guaranteed O(log n) worst case (no O(n) degradation).

**Use an array instead when:**
- Keys are integers in a small, known range (e.g., character frequencies for ASCII — use `int[128]`).

## Common Patterns & Problems

### Two-Sum Pattern
Given an array and target, find two elements that sum to target.
- **Approach:** For each element `x`, check if `target - x` exists in the hash map. If yes, return the pair. Otherwise, insert `x` with its index.
- **Complexity:** O(n) time, O(n) space.
- **Variations:** Three-sum (sort + two pointers, or hash map), four-sum, two-sum with sorted array, subarray sum equals K.

### Frequency Counting
Count occurrences of each element.
- Build a frequency map in one pass: `freq[element] += 1`.
- **Top K Frequent Elements:** Count frequencies, then use a heap of size K or bucket sort (index = frequency). O(n log k) with heap, O(n) with bucket sort.
- **First Unique Character:** Count frequencies, then scan string again to find first with count 1. O(n).
- **Valid Anagram:** Two strings are anagrams iff their frequency maps are identical. O(n).

### Grouping Pattern
Group elements by a computed key.
- **Group Anagrams:** Key = sorted string (or character frequency tuple). All anagrams share the same key. O(n * k log k) where k is max string length.
- **Group by remainder:** For divisibility problems, group numbers by `num % k`.

### Subarray Sum Equals K (Prefix Sum + Hash Map)
Find the number of contiguous subarrays that sum to K.
- Maintain a running prefix sum. Store counts of each prefix sum in a hash map. At each position, check if `prefix_sum - k` exists in the map.
- **Complexity:** O(n) time, O(n) space.
- **Key insight:** If `prefix_sum[j] - prefix_sum[i] == k`, then the subarray from i+1 to j sums to k.

### Sliding Window with Hash Map
Track character frequencies in a window.
- **Minimum Window Substring:** Expand window right, track frequencies. When all target characters are covered, shrink from left. O(n).
- **Longest Substring Without Repeating Characters:** Map characters to their last-seen index. When a repeat is found, jump left pointer past the previous occurrence. O(n).

### LRU Cache (Hash Map + Doubly Linked List)
Design a cache that evicts the least recently used item when full.
- **Hash map** maps keys to linked list nodes for O(1) access.
- **Doubly linked list** maintains access order. Most recent at head, least recent at tail.
- On access: move node to head. On insert when full: remove tail node, delete from map.
- **Complexity:** O(1) for both get and put.

### Consistent Hashing
Not typically an interview algorithm problem, but a system design concept. Distributes keys across servers such that adding/removing a server only remaps a small fraction of keys.

## Common Mistakes

1. **Mutating keys after insertion** — If you use a mutable object as a key and then change it, its hash changes. The hash map can no longer find it. In Python, only immutable types (strings, tuples, frozensets) can be dictionary keys.

2. **Assuming order** — Regular hash maps do not guarantee insertion order. Python 3.7+ dicts maintain insertion order, but this is implementation-specific. Java's `HashMap` does not. Use `OrderedDict` or `LinkedHashMap` when order matters.

3. **Overcomplicating with hash maps when arrays suffice** — If keys are characters (a-z), use `int[26]` instead of a hash map. It is faster and uses less memory.

4. **Hash collision performance** — While rare, adversarial inputs can cause all keys to collide, degrading to O(n) per operation. Python and Java use randomized hashing to mitigate this. In interviews, assume O(1) unless asked about worst case.

5. **Not initializing default values** — Accessing a missing key throws an error (Java, C++) or `KeyError` (Python). Use `defaultdict`, `setdefault()`, `getOrDefault()`, or check existence first.

6. **Space overhead** — Hash maps use significantly more memory than arrays (typically 2-3x the raw data size due to load factor, pointers, and entry objects). For large datasets with integer keys in a known range, prefer arrays.

## Key Takeaways

- Hash maps provide average O(1) lookup, insertion, and deletion — the go-to structure for "fast lookup" problems.
- The two-sum pattern (store complements) and frequency counting are the two most common hash map applications in interviews.
- Prefix sum + hash map transforms subarray sum problems from O(n^2) to O(n).
- Understand collision resolution (chaining vs open addressing) and the role of load factor — these are common conceptual questions.
- When keys are bounded integers (characters, small ranges), use a fixed-size array instead of a hash map for better performance.
