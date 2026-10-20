---
domain: dsa
topic: sorting-non-comparison
title: "Non-Comparison Sorting Algorithms"
level: intermediate
tags: [counting-sort, radix-sort, bucket-sort, linear-time]
related: [dsa/sorting-comparison, dsa/arrays]
references:
  - https://en.wikipedia.org/wiki/sorting_non_comparison
reviewed: false
last_reviewed: null
---

# Non-Comparison Sorting Algorithms

## What It Is
Non-comparison sorting algorithms sort elements without comparing pairs of elements directly. Instead, they exploit properties of the data itself — like the range of values, the number of digits, or the distribution of elements — to place elements in sorted order. This allows them to break the O(n log n) theoretical lower bound that applies to all comparison-based sorts. The three main non-comparison sorts are counting sort, radix sort, and bucket sort.

The trade-off: these algorithms impose constraints on the input. They work only on integers (or data reducible to integers) within a known range, and their space/time depends on the range of values, not just the number of elements.

## How It Works

### Counting Sort
Counts the occurrences of each distinct value, then uses those counts to place elements directly into their sorted positions.

Example: `[4, 2, 2, 8, 3, 3, 1]`, range 1 to 8

Step 1 — Count occurrences:
```
Value:  1  2  3  4  5  6  7  8
Count:  1  2  2  1  0  0  0  1
```

Step 2 — Compute cumulative (prefix) sums:
```
Value:  1  2  3  4  5  6  7  8
Cumul:  1  3  5  6  6  6  6  7
```

Step 3 — Place elements: Walk the input array right-to-left (for stability). For element 1, cumulative count is 1, so place at index 0, decrement count. For element 3, cumulative count is 5, place at index 4, decrement. Continue until all elements are placed.

Result: `[1, 2, 2, 3, 3, 4, 8]`

The right-to-left traversal preserves the relative order of equal elements, making counting sort **stable**.

### Radix Sort
Sorts numbers digit by digit, from least significant digit (LSD) to most significant digit (MSD), using a stable sort (typically counting sort) as the subroutine for each digit.

Example: `[170, 45, 75, 90, 802, 24, 2, 66]`

Sort by ones digit (using counting sort):
`[170, 90, 802, 2, 24, 45, 75, 66]`

Sort by tens digit:
`[802, 2, 24, 45, 66, 170, 75, 90]`

Sort by hundreds digit:
`[2, 24, 45, 66, 75, 90, 170, 802]`

Key insight: Because counting sort is stable, sorting by less significant digits first does not disrupt the ordering established by later (more significant) digit passes.

MSD radix sort works from the most significant digit down, recursing into groups with the same prefix. LSD is simpler and more common for fixed-length integers.

### Bucket Sort
Distributes elements into a fixed number of "buckets" based on their value range, sorts each bucket individually (often with insertion sort), then concatenates the buckets.

Example: `[0.78, 0.17, 0.39, 0.26, 0.72, 0.94, 0.21, 0.12, 0.23, 0.68]`

Create 10 buckets for ranges [0, 0.1), [0.1, 0.2), ..., [0.9, 1.0):
```
Bucket 0: []
Bucket 1: [0.17, 0.12]
Bucket 2: [0.26, 0.21, 0.23]
Bucket 3: [0.39]
Bucket 6: [0.68]
Bucket 7: [0.78, 0.72]
Bucket 9: [0.94]
```

Sort each bucket with insertion sort, then concatenate:
`[0.12, 0.17, 0.21, 0.23, 0.26, 0.39, 0.68, 0.72, 0.78, 0.94]`

Bucket sort works best when input is **uniformly distributed** across the range — each bucket gets roughly the same number of elements.

## Time & Space Complexity

| Algorithm      | Time (Best)  | Time (Average) | Time (Worst) | Space    | Stable? |
|----------------|-------------|---------------|-------------|----------|---------|
| Counting Sort  | O(n + k)    | O(n + k)      | O(n + k)    | O(n + k) | Yes     |
| Radix Sort     | O(d(n + k)) | O(d(n + k))   | O(d(n + k)) | O(n + k) | Yes     |
| Bucket Sort    | O(n + k)    | O(n + k)      | O(n^2)      | O(n + k) | Yes*    |

Where:
- **n** = number of elements
- **k** = range of input values (for counting sort) or base/number of buckets
- **d** = number of digits in the maximum value

**Why O(n + k) for counting sort?** One pass through the input to count (O(n)), one pass through the count array to compute prefix sums (O(k)), one pass to place elements (O(n)). If k is O(n), total is O(n). If k >> n, the algorithm degrades.

**Why O(d(n + k)) for radix sort?** We run counting sort d times, once per digit. For 32-bit integers with base 256, d = 4 and k = 256, so runtime is effectively O(4n) = O(n).

**Why O(n^2) worst case for bucket sort?** If all elements fall into one bucket, the inner sort (insertion sort) runs on all n elements: O(n^2). With uniform distribution, each bucket has O(1) elements, giving O(n) total.

*Bucket sort stability depends on the inner sort being stable.

## When to Use

- **Counting Sort**: When values are non-negative integers in a small, known range. Perfect for sorting characters (k = 128 or 256), ages (k = 150), or grades (k = 100). Avoid when k >> n — sorting 10 values in range [0, 10^9] wastes gigabytes of memory.

- **Radix Sort**: When sorting large arrays of integers or fixed-length strings. Particularly effective for 32-bit or 64-bit integers using base-256 (4 or 8 passes). Beats O(n log n) sorts when d is small relative to log n. Used in practice for sorting database keys, IP addresses, and suffixes in suffix array construction.

- **Bucket Sort**: When input is uniformly distributed over a known range, especially floating-point numbers in [0, 1). Also useful as a conceptual framework — many distributed sorting algorithms are bucket sorts at heart.

**Use comparison sorts instead when:**
- The range of values is unknown or very large relative to n
- Memory is constrained (non-comparison sorts need O(n + k) extra space)
- The data type doesn't reduce cleanly to integers (complex objects with multi-field comparators)
- n is small — the overhead of setting up buckets/count arrays isn't worth it

## Common Patterns & Problems

**Frequency-based sorting**: Count occurrences and reconstruct. Problems like "sort an array where values are in [0, 1000]" are directly counting sort.
- Key insight: Build count array, iterate through it. O(n + k).

**Sort strings of equal length**: Radix sort from the last character to the first, using counting sort on characters. O(d * n) where d is string length.
- Used in suffix array construction (SA-IS algorithm).

**Maximum gap problem**: Given n unsorted numbers, find the maximum difference between successive elements in sorted form. Use bucket sort with n-1 buckets spanning [min, max]. The maximum gap must cross a bucket boundary, so only track min/max per bucket. O(n) time, O(n) space.

**Sort colors (Dutch National Flag)**: Given array with values 0, 1, 2, sort in-place. This is a 3-way partition, a degenerate counting sort with k=3. O(n) time, O(1) space.

**Top K frequent elements**: Use counting sort on frequencies (range is [1, n]) to avoid O(n log n) heap-based approaches. Build frequency array, then bucket-sort by frequency. O(n).

**Sorting linked lists by value range**: When node values are in a known range, counting sort avoids the O(n log n) of merge sort on linked lists.

## Common Mistakes

1. **Applying counting sort when k >> n**: Sorting 100 elements with values up to 10^9 creates a billion-entry count array. Always check that k is reasonable relative to n.

2. **Forgetting stability in radix sort**: LSD radix sort only works correctly if the per-digit sort is stable. Using an unstable subroutine (like quicksort) breaks the algorithm entirely.

3. **Assuming uniform distribution for bucket sort**: If elements cluster (e.g., all values near 0.5), most land in one bucket, and the O(n^2) worst case hits. Verify distribution or use a different algorithm.

4. **Off-by-one in bucket assignment**: For bucket sort on [0, 1), the bucket index is `floor(value * num_buckets)`. A value of exactly 1.0 overflows — handle the boundary.

5. **Ignoring negative numbers**: Standard counting sort and radix sort assume non-negative values. For negatives, either offset all values by the minimum (counting sort) or sort negative and positive numbers separately (radix sort), reversing the negative portion.

6. **Treating radix sort as always faster**: Radix sort's O(dn) is only better than O(n log n) when d < log n. For very large integers (arbitrary precision), d can be proportional to log(max_value), making radix sort O(n log(max_value)) — comparable to or worse than comparison sorts.

## Key Takeaways

- Non-comparison sorts break the O(n log n) barrier by exploiting the structure of the data, but require constraints on input (integer values, known range, uniform distribution).
- **Counting sort** is the building block — learn it cold. Radix sort is just repeated counting sort on digit positions.
- **Radix sort** is the practical workhorse for sorting large integer or fixed-length string arrays, achieving effective O(n) with a small constant number of passes.
- **Bucket sort** shines on uniformly distributed data but degrades badly on skewed input.
- Always check that the range (k) or number of digits (d) makes the non-comparison approach worthwhile — when k >> n, comparison sorts win.
