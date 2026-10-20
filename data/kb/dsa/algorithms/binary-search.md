---
domain: dsa
topic: binary-search
title: "Binary Search"
level: intermediate
tags: [binary-search, sorted-array, logarithmic]
related: [dsa/arrays, dsa/sorting-comparison, dsa/two-pointers]
references:
  - https://en.wikipedia.org/wiki/binary_search
reviewed: false
last_reviewed: null
---

# Binary Search

## What It Is
Binary search is a divide-and-conquer algorithm that finds a target value (or a boundary) within a sorted sequence by repeatedly halving the search space. At each step, it compares the target to the middle element and eliminates the half where the target cannot lie. It reduces the search space from n to 1 in O(log n) steps.

Beyond simple "find this value," binary search is a general technique for any problem where you can define a monotonic predicate — a condition that flips from false to true (or true to false) at some point — and you want to find that transition point.

## How It Works

### Standard Binary Search (find exact value)
```
Array: [1, 3, 5, 7, 9, 11, 13, 15]
Target: 9

Step 1: lo=0, hi=7, mid=3 → arr[3]=7 < 9 → lo=4
Step 2: lo=4, hi=7, mid=5 → arr[5]=11 > 9 → hi=4
Step 3: lo=4, hi=4, mid=4 → arr[4]=9 = target → found at index 4
```

### Finding Left Boundary (first occurrence)
When duplicates exist, find the leftmost index where `arr[mid] >= target`:
```
Array: [1, 3, 5, 5, 5, 7, 9]
Target: 5

Step 1: lo=0, hi=6, mid=3 → arr[3]=5 >= 5 → hi=3
Step 2: lo=0, hi=3, mid=1 → arr[1]=3 < 5 → lo=2
Step 3: lo=2, hi=3, mid=2 → arr[2]=5 >= 5 → hi=2
Step 4: lo=2, hi=2 → answer is index 2
```

### Finding Right Boundary (last occurrence)
Find the rightmost index where `arr[mid] <= target`, or equivalently, find the first index where `arr[mid] > target` and subtract 1.

### Template Pattern
The cleanest binary search template uses the invariant that `lo` always points to a "false" value and `hi` always points to a "true" value (or vice versa):

```
lo, hi = -1, n  # lo is always false, hi is always true
while hi - lo > 1:
    mid = lo + (hi - lo) // 2
    if condition(mid):
        hi = mid
    else:
        lo = mid
# hi is the first index where condition is true
```

This template avoids off-by-one errors because:
- The loop invariant is maintained: `lo` is always in the "false" region, `hi` is always in the "true" region
- The loop terminates when `hi - lo == 1`, meaning hi is the answer
- No `lo = mid + 1` or `hi = mid - 1` needed — the boundaries are exclusive

## Time & Space Complexity

| Operation | Time | Space |
|-----------|------|-------|
| Standard search | O(log n) | O(1) iterative, O(log n) recursive |
| Find left/right boundary | O(log n) | O(1) |
| Binary search on answer | O(log(range) * cost_of_check) | Depends on check function |

**Why O(log n)?** Each comparison eliminates half the remaining elements. Starting with n elements: n → n/2 → n/4 → ... → 1. The number of halvings is log2(n).

**Important**: `mid = lo + (hi - lo) // 2` avoids integer overflow that `(lo + hi) // 2` can cause when lo + hi exceeds integer limits.

## When to Use

- **Sorted array lookups**: The classic use case — find an element or its insertion point in O(log n).
- **Monotonic predicate / binary search on answer**: When you have a yes/no question that transitions from false→true as the parameter increases, binary search finds the transition point. Examples: "What's the minimum capacity to ship all packages in D days?" or "What's the smallest number that satisfies X?"
- **Search in rotated sorted arrays**: The sorted property is partially preserved, allowing a modified binary search.
- **Finding peaks/valleys**: In a bitonic sequence (increases then decreases), binary search finds the peak.
- **Minimizing/maximizing a value subject to a constraint**: When the feasibility function is monotonic in the answer.

**Use linear search instead when:**
- The data is unsorted and sorting isn't worth it
- The array is very small (n < ~30, where the overhead of binary search isn't justified)
- You need to find all occurrences (binary search finds one, then you expand linearly — though you can binary search for boundaries)

## Common Patterns & Problems

### Pattern 1: Search in Rotated Sorted Array
Array `[4, 5, 6, 7, 0, 1, 2]` — sorted, then rotated. At each step, one half is definitely sorted. Check if the target falls in the sorted half; if so, search there; otherwise search the other half.
- Key insight: Compare `arr[mid]` with `arr[lo]` to determine which half is sorted.
- Complexity: O(log n)

### Pattern 2: Binary Search on Answer (Bisect on Answer)
"What is the minimum value of X such that some condition holds?"

Example — Koko Eating Bananas: Given piles of bananas and h hours, find the minimum eating speed k.
- Search space: k ranges from 1 to max(piles)
- Predicate: can Koko finish all piles at speed k within h hours?
- Binary search on k: if feasible, try smaller k; if not, try larger k.
- Complexity: O(n * log(max_pile))

Example — Split Array Largest Sum: Split array into m subarrays minimizing the largest sum.
- Search space: answer ranges from max(arr) to sum(arr)
- Predicate: can we split into <= m subarrays with each sum <= target?
- Complexity: O(n * log(sum - max))

### Pattern 3: Finding Boundaries (bisect_left / bisect_right)
Find the insertion point in a sorted array. `bisect_left(arr, x)` returns the leftmost position where x can be inserted to keep the array sorted (first index where `arr[i] >= x`). `bisect_right(arr, x)` returns the rightmost such position (first index where `arr[i] > x`).
- Count occurrences of x: `bisect_right(arr, x) - bisect_left(arr, x)`
- Find range of values in [lo, hi]: `bisect_left(arr, lo)` to `bisect_right(arr, hi)`

### Pattern 4: Peak Element
Find any element that is greater than its neighbors. Compare `arr[mid]` with `arr[mid+1]`: if `arr[mid] < arr[mid+1]`, a peak exists to the right; otherwise, to the left.
- Key insight: The array doesn't need to be sorted — just needs the "mountain" property locally.
- Complexity: O(log n)

### Pattern 5: Search in 2D Matrix
Matrix where each row and column is sorted. Start from the top-right (or bottom-left) corner: if current > target, move left; if current < target, move down.
- Complexity: O(m + n) for m x n matrix
- Alternative: Treat as a 1D array if rows are fully sorted end-to-end → standard binary search O(log(m*n))

### Pattern 6: Finding Square Root
Find floor(sqrt(n)): binary search for the largest x where x*x <= n.
- Search space: [0, n]
- Complexity: O(log n)

## Common Mistakes

1. **Infinite loops from incorrect boundary updates**: The most common bug. If you write `lo = mid` instead of `lo = mid + 1` with `mid = (lo + hi) // 2`, the loop never terminates when `hi - lo == 1`. Use the template with exclusive boundaries to avoid this entirely.

2. **Integer overflow in mid calculation**: `(lo + hi) / 2` overflows when lo + hi > INT_MAX. Always use `lo + (hi - lo) / 2`.

3. **Wrong comparison direction**: In "binary search on answer" problems, it's easy to mix up whether you should search left or right when the predicate is true. Draw out the false/true regions on paper first.

4. **Off-by-one in search bounds**: Should your initial range be `[0, n-1]` or `[0, n]`? Should the answer be `lo`, `hi`, or `mid`? This depends on your template — be consistent.

5. **Assuming strict sorting**: Binary search with duplicates requires careful handling. "Find target" might return any occurrence; "find first/last occurrence" requires a specific variant.

6. **Applying binary search to non-monotonic predicates**: Binary search only works when the search space has a monotonic property — all false values are on one side, all true values on the other. If the condition oscillates, binary search gives wrong answers.

7. **Forgetting to check if the answer exists**: After binary search converges, verify that `arr[result]` actually equals the target. The algorithm finds where the target should be, not necessarily where it is.

## Key Takeaways

- Binary search is not just "find element in sorted array" — it's a general framework for finding the boundary of any monotonic predicate over a search space.
- **Binary search on answer** is one of the most powerful interview patterns: if you can frame "minimize X subject to constraint Y" as a monotonic feasibility check, binary search solves it.
- Use the exclusive-boundary template (`lo` always false, `hi` always true, terminate when `hi - lo == 1`) to eliminate off-by-one errors.
- Always compute mid as `lo + (hi - lo) / 2` to prevent overflow.
- When you see "sorted," "minimum/maximum that satisfies," or "find the boundary," think binary search.
