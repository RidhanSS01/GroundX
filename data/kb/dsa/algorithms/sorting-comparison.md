---
domain: dsa
topic: sorting-comparison
title: "Comparison-Based Sorting Algorithms"
level: intermediate
tags: [merge-sort, quick-sort, heap-sort, comparison-sort]
related: [dsa/sorting-non-comparison, dsa/heaps, dsa/recursion-backtracking]
references:
  - https://en.wikipedia.org/wiki/sorting_comparison
reviewed: false
last_reviewed: null
---

# Comparison-Based Sorting Algorithms

## What It Is
Comparison-based sorting algorithms determine the order of elements by comparing pairs of elements using a comparison operator (typically less-than or greater-than). Every comparison-based sort must perform at least O(n log n) comparisons in the worst case — this is a proven theoretical lower bound. The six fundamental comparison sorts are bubble sort, selection sort, insertion sort, merge sort, quick sort, and heap sort.

## How It Works

### Bubble Sort
Repeatedly walks through the list, compares adjacent elements, and swaps them if they are in the wrong order. Each pass "bubbles" the largest unsorted element to its correct position.

Example: `[5, 3, 8, 1]`
- Pass 1: Compare (5,3)→swap→`[3,5,8,1]`, (5,8)→no swap, (8,1)→swap→`[3,5,1,8]`
- Pass 2: (3,5)→no swap, (5,1)→swap→`[3,1,5,8]`
- Pass 3: (3,1)→swap→`[1,3,5,8]`

Optimization: If no swaps occur in a pass, the array is sorted — stop early.

### Selection Sort
Finds the minimum element from the unsorted portion and places it at the beginning. Repeat for the remaining unsorted portion.

Example: `[29, 10, 14, 37, 13]`
- Find min (10), swap with index 0 → `[10, 29, 14, 37, 13]`
- Find min in [1..4] (13), swap with index 1 → `[10, 13, 14, 37, 29]`
- Find min in [2..4] (14), already at index 2
- Find min in [3..4] (29), swap with index 3 → `[10, 13, 14, 29, 37]`

### Insertion Sort
Builds the sorted array one element at a time by picking the next element and inserting it into its correct position among the already-sorted elements.

Example: `[5, 2, 4, 6, 1]`
- Take 2, insert before 5 → `[2, 5, 4, 6, 1]`
- Take 4, insert between 2 and 5 → `[2, 4, 5, 6, 1]`
- Take 6, already in position → `[2, 4, 5, 6, 1]`
- Take 1, insert at beginning → `[1, 2, 4, 5, 6]`

### Merge Sort
Divides the array in half recursively until each subarray has one element, then merges sorted subarrays back together.

Example: `[38, 27, 43, 3]`
- Split: `[38, 27]` and `[43, 3]`
- Split again: `[38]`, `[27]`, `[43]`, `[3]`
- Merge: `[27, 38]` and `[3, 43]`
- Merge: `[3, 27, 38, 43]`

The merge step uses two pointers, one for each sorted subarray, always picking the smaller element.

### Quick Sort
Picks a "pivot" element, partitions the array so all elements less than the pivot come before it and all greater come after, then recursively sorts the two partitions.

Example: `[10, 7, 8, 9, 1, 5]` with pivot 5
- Partition: `[1] [5] [10, 7, 8, 9]`
- Recurse on `[1]` (done) and `[10, 7, 8, 9]`
- Pick pivot 9: `[7, 8] [9] [10]`
- Continue recursively...

Pivot selection matters enormously. Median-of-three or randomized pivot avoids worst-case on sorted input.

### Heap Sort
Builds a max-heap from the array, then repeatedly extracts the maximum element and places it at the end.

- Build max-heap: O(n) using bottom-up heapify
- Extract max: swap root with last element, reduce heap size, sift down — O(log n) per extraction
- Repeat n times

## Time & Space Complexity

| Algorithm      | Best Case    | Average Case | Worst Case   | Space   | Stable? |
|----------------|-------------|-------------|-------------|---------|---------|
| Bubble Sort    | O(n)*       | O(n^2)      | O(n^2)      | O(1)    | Yes     |
| Selection Sort | O(n^2)      | O(n^2)      | O(n^2)      | O(1)    | No      |
| Insertion Sort | O(n)*       | O(n^2)      | O(n^2)      | O(1)    | Yes     |
| Merge Sort     | O(n log n)  | O(n log n)  | O(n log n)  | O(n)    | Yes     |
| Quick Sort     | O(n log n)  | O(n log n)  | O(n^2)      | O(log n)| No**    |
| Heap Sort      | O(n log n)  | O(n log n)  | O(n log n)  | O(1)    | No      |

*Bubble and insertion sort achieve O(n) on already-sorted input because they detect no swaps/shifts needed.

**Quick sort's space is O(log n) for the recursion stack (with tail-call optimization). Worst case recursion depth is O(n).

**Why O(n^2) for bubble/selection/insertion?** Each requires examining the unsorted portion (O(n)) for each of n elements. Nested iteration yields quadratic behavior.

**Why O(n log n) for merge/quick/heap?** These divide the problem in half (log n levels) and do O(n) work per level. This is the theoretical minimum for comparison-based sorting.

## When to Use

- **Insertion Sort**: Best for small arrays (n < 20-50) or nearly sorted data. Many library sort implementations switch to insertion sort for small subarrays. It's also great for online sorting — processing elements as they arrive.
- **Merge Sort**: When you need guaranteed O(n log n) and stability matters (sorting objects by a key while preserving original order of ties). Default in Python (`sorted()`/`list.sort()`) and Java (for objects). Preferred for linked list sorting since merging linked lists needs no extra space.
- **Quick Sort**: Default choice for in-memory sorting of primitives. Generally fastest in practice due to cache locality and small constant factors. Used in C's `qsort`, Java's `Arrays.sort()` for primitives.
- **Heap Sort**: When you need O(n log n) guaranteed with O(1) extra space and don't care about stability. Rarely used standalone — more commonly the heap data structure is used for priority queues.
- **Bubble Sort / Selection Sort**: Almost never in production. Useful only for teaching or when code simplicity matters more than performance on tiny inputs. Selection sort makes the minimum number of swaps (O(n)), which matters if writes are expensive.

## Common Patterns & Problems

**Sort and scan**: Sort the array, then use a linear scan to find duplicates, closest pairs, or missing elements. O(n log n) total.
- Example: Find if any two elements sum to target → sort + two pointers. O(n log n).

**Custom comparator sorting**: Sort objects by a computed key. For example, sorting intervals by start time before interval merging.
- Key insight: Most problems that say "sort by X" are solvable with a custom comparator.

**Merge sort for inversion counting**: Count the number of pairs (i, j) where i < j but arr[i] > arr[j]. Modified merge sort counts inversions during the merge step. O(n log n).

**Quick select (Kth largest)**: Uses quicksort's partition to find the kth largest element in expected O(n) time without fully sorting.

**Sort stability for multi-key sorting**: Sort by secondary key first, then by primary key with a stable sort. Both orderings are preserved.

## Common Mistakes

1. **Choosing quicksort for adversarial input**: If the input can be crafted by an attacker, quicksort with poor pivot selection is O(n^2). Use randomized pivot or switch to merge/heap sort.

2. **Forgetting stability requirements**: If you sort a list of employees by name and then by department, an unstable sort will scramble the name ordering within departments. Merge sort or TimSort preserves it.

3. **Using O(n^2) sorts on large data**: Insertion sort on 10^6 elements takes ~10^12 operations. Never use quadratic sorts beyond small subarrays.

4. **Ignoring the constant factor**: Quick sort with O(n log n) average beats merge sort in practice for arrays despite the same asymptotic complexity, because of cache behavior and fewer data movements.

5. **Quick sort worst case on sorted arrays**: The naive "pick first/last element as pivot" strategy degrades to O(n^2) on sorted or reverse-sorted arrays. Always use randomized or median-of-three pivot.

6. **Off-by-one errors in partition**: The Lomuto and Hoare partition schemes have subtle boundary conditions. Getting the partition index wrong leads to infinite recursion or incorrect results.

## Key Takeaways

- **O(n log n) is the floor** for comparison-based sorting — you cannot do better in the general case.
- **Quick sort** is the practical default for in-memory sorting; **merge sort** when stability or guaranteed worst-case matters.
- **Insertion sort** is the secret weapon for small or nearly-sorted arrays — real-world hybrid sorts (TimSort, IntroSort) rely on it.
- **Stability** means equal elements retain their original relative order — this matters more often than people think, especially when sorting by multiple keys.
- Know which sorts are in-place (selection, insertion, heap, quick) vs. require extra memory (merge) — this affects practical usage in memory-constrained environments.
