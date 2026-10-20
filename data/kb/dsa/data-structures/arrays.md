---
domain: dsa
topic: arrays
title: "Arrays"
level: beginner
tags: [array, dynamic-array, contiguous-memory]
related: [dsa/linked-lists, dsa/time-complexity]
references:
  - https://en.wikipedia.org/wiki/arrays
reviewed: false
last_reviewed: null
---

# Arrays

## What It Is

An array is a contiguous block of memory that stores elements of the same type, accessible by index in constant time. It is the most fundamental data structure in computer science — nearly every other structure is built on top of it or compared against it.

There are two flavors:

- **Static arrays** have a fixed size determined at creation. You cannot grow or shrink them. Think C-style `int arr[10]`.
- **Dynamic arrays** (like Python's `list`, Java's `ArrayList`, C++'s `vector`) automatically resize when they run out of space. Under the hood, they allocate a larger static array (typically 2x the current capacity), copy elements over, and discard the old one.

## How It Works

Memory is allocated as a single contiguous block. If an array starts at memory address `0x100` and each element is 4 bytes, then `arr[3]` lives at `0x100 + 3 * 4 = 0x10C`. This arithmetic is why random access is O(1) — the CPU can jump directly to any index without scanning.

**Dynamic array resizing example:**

1. Start with capacity 4: `[1, 2, 3, 4]`
2. Insert 5 — no room. Allocate new array of capacity 8.
3. Copy `[1, 2, 3, 4]` to new array, then append 5: `[1, 2, 3, 4, 5, _, _, _]`
4. The old array is freed.

This copy is expensive (O(n)), but it happens rarely enough that the **amortized** cost of each append is O(1). The key insight: if you double capacity each time, the total cost of n appends is about 2n copies, so each append averages out to O(1).

## Time & Space Complexity

| Operation | Static Array | Dynamic Array | Why |
|---|---|---|---|
| Access by index | O(1) | O(1) | Direct address calculation |
| Search (unsorted) | O(n) | O(n) | Must scan each element |
| Search (sorted) | O(log n) | O(log n) | Binary search |
| Insert at end | N/A | O(1) amortized | Occasional resize is O(n), but amortized O(1) |
| Insert at index i | O(n) | O(n) | Must shift elements right |
| Delete at end | N/A | O(1) | Just decrement size |
| Delete at index i | O(n) | O(n) | Must shift elements left |

**Space:** O(n) for n elements. Dynamic arrays may use up to 2n space due to over-allocation.

## When to Use

- **You need fast random access** — arrays are unbeatable for index-based lookups.
- **You know the size ahead of time** (or close to it) — avoids wasted capacity.
- **You're iterating sequentially** — arrays have excellent cache locality since elements sit next to each other in memory. Linked lists scatter nodes across memory, causing cache misses.
- **You need a simple, low-overhead container** — arrays have no pointer overhead per element (unlike linked lists or trees).

**Use something else when:**
- You need frequent insertions/deletions in the middle — consider a linked list.
- You need fast lookups by value — consider a hash map.
- You need sorted data with fast insert/delete — consider a balanced BST or heap.

## Common Patterns & Problems

### Two Pointers
Used on sorted arrays or when you need to find pairs/subarrays.
- **Two Sum (sorted):** Left pointer at start, right at end. Move left right if sum too small, right left if too large. O(n).
- **Remove Duplicates in-place:** Slow pointer tracks write position, fast pointer scans. O(n) time, O(1) space.
- **Container With Most Water:** Two pointers from ends, move the shorter line inward. O(n).

### Sliding Window
Maintain a window `[left, right]` over the array, expanding and contracting based on conditions.
- **Maximum Sum Subarray of Size K:** Slide a fixed window, subtract outgoing element, add incoming. O(n).
- **Longest Substring Without Repeating Characters:** Expand right until duplicate, then shrink left. O(n).
- **Minimum Window Substring:** Expand right until valid, then shrink left to minimize. O(n).

### Prefix Sum
Precompute cumulative sums so any subarray sum is `prefix[j] - prefix[i]` in O(1).
- **Subarray Sum Equals K:** Use a hash map to store prefix sum frequencies. Check if `current_prefix - k` exists. O(n) time, O(n) space.
- **Range Sum Query:** Build prefix array once in O(n), answer each query in O(1).

### Kadane's Algorithm
Find the maximum sum contiguous subarray.
- Track `current_max = max(nums[i], current_max + nums[i])` and `global_max = max(global_max, current_max)`.
- O(n) time, O(1) space. The key insight: if the running sum goes negative, it's better to start fresh from the current element.

### Binary Search Variations
On sorted arrays, binary search extends far beyond simple "find element."
- **Find first/last occurrence:** Continue searching left/right after finding a match.
- **Search in rotated sorted array:** Determine which half is sorted, then decide direction.
- **Find peak element:** Compare mid with neighbors to determine direction.

### Dutch National Flag (3-way partition)
Sort an array containing only 0s, 1s, and 2s in one pass.
- Three pointers: `low`, `mid`, `high`. Swap elements to their correct regions. O(n) time, O(1) space.

## Common Mistakes

1. **Off-by-one errors** — Array indices go from 0 to n-1. Accessing `arr[n]` is out of bounds. This is the single most common bug in array problems.

2. **Not handling empty arrays** — Always check `if len(arr) == 0` before accessing elements. Forgetting this causes runtime errors on edge cases.

3. **Modifying an array while iterating** — Inserting or deleting during a forward pass shifts indices and causes skipped or double-processed elements. Iterate backwards for deletions, or use a separate output array.

4. **Forgetting amortized complexity** — A single dynamic array append can be O(n), which matters in real-time systems. If you need guaranteed O(1) insert, pre-allocate.

5. **Using the wrong data structure** — If you're constantly inserting at the front of a Python list, that's O(n) each time. Use `collections.deque` instead.

6. **Integer overflow in index calculations** — When computing `mid = (left + right) / 2` in binary search, use `mid = left + (right - left) / 2` to avoid overflow in languages with fixed-width integers.

## Key Takeaways

- Arrays give O(1) random access and excellent cache performance, making them the default choice for ordered collections.
- Dynamic arrays trade occasional O(n) resizes for amortized O(1) appends — understand why this works.
- Master the core patterns: two pointers, sliding window, prefix sum, Kadane's, and binary search variations. These solve the majority of array interview problems.
- Always handle edge cases: empty arrays, single elements, all-same elements, arrays with negative numbers.
- When mid-array insertions/deletions dominate your workload, arrays are the wrong tool — switch to linked lists or other structures.
