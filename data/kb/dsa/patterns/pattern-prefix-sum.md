---
domain: dsa
topic: pattern-prefix-sum
title: "Prefix Sum"
level: intermediate
tags: [prefix-sum, range-query, cumulative]
related: [dsa/arrays, dsa/sliding-window]
references:
  - https://en.wikipedia.org/wiki/pattern_prefix_sum
reviewed: false
last_reviewed: null
---

# Prefix Sum

## What It Is

A prefix sum (also called a cumulative sum) is a preprocessing technique that transforms an array into a new array where each element at index `i` stores the sum of all elements from index 0 to i in the original array. Once built, it allows you to compute the sum of any subarray in O(1) time, compared to O(n) for a naive approach.

The prefix sum is one of the most powerful "pre-compute once, query many times" patterns. It converts repeated range sum queries from O(n) per query to O(1) per query, at the cost of O(n) preprocessing time and space.

## How It Works

**Building the prefix sum array:**

Given array `nums = [2, 4, 1, 3, 5]`:

1. Create `prefix` array of size `n + 1`, initialized to 0. (Using size n+1 simplifies range queries by avoiding boundary checks.)
2. `prefix[0] = 0` (sum of zero elements)
3. `prefix[1] = prefix[0] + nums[0] = 0 + 2 = 2`
4. `prefix[2] = prefix[1] + nums[1] = 2 + 4 = 6`
5. `prefix[3] = prefix[2] + nums[2] = 6 + 1 = 7`
6. `prefix[4] = prefix[3] + nums[3] = 7 + 3 = 10`
7. `prefix[5] = prefix[4] + nums[4] = 10 + 5 = 15`

Result: `prefix = [0, 2, 6, 7, 10, 15]`

**Querying a range sum:**

Sum of `nums[1..3]` (elements at indices 1, 2, 3) = `prefix[4] - prefix[1]` = `10 - 2` = `8`.

General formula: `sum(nums[i..j]) = prefix[j+1] - prefix[i]`

This works because `prefix[j+1]` contains the sum of elements 0 through j, and `prefix[i]` contains the sum of elements 0 through i-1. Subtracting cancels the elements before i.

## Time & Space Complexity

| Operation | Time | Space | Why |
|-----------|------|-------|-----|
| Build prefix sum array | O(n) | O(n) | Single pass, one addition per element |
| Range sum query | O(1) | — | Two lookups and one subtraction |
| m range sum queries (naive) | O(n * m) | O(1) | Each query scans the range |
| m range sum queries (prefix sum) | O(n + m) | O(n) | O(n) build + O(1) per query |
| Build 2D prefix sum | O(m * n) | O(m * n) | Single pass over the matrix |
| 2D range sum query | O(1) | — | Four lookups, inclusion-exclusion |

**When does prefix sum pay off?** When you have multiple range sum queries. A single query is better done with a simple loop. The break-even point is roughly 2+ queries.

## When to Use

- **Multiple range sum queries on a static array:** The classic use case. Pre-build once, answer each query in O(1).
- **Subarray sum equals K:** "How many contiguous subarrays sum to K?" — combine prefix sums with a hash map.
- **Finding equilibrium index:** "Is there an index where left sum equals right sum?" — prefix sum lets you compute both sides in O(1).
- **Difference array (inverse of prefix sum):** When you need to apply many range updates and then read the final array. Add `val` at start index, subtract `val` at end+1 index, then compute prefix sum to get the result.
- **2D range queries on a matrix:** Sum of all elements in a sub-rectangle in O(1) after O(m*n) preprocessing.

**Use prefix sum instead of:**
- Segment tree / BIT, when the array is static (no updates). Prefix sum is simpler and faster.
- Brute force range sum, when you have more than a couple of queries.

**Use segment tree / BIT instead of prefix sum when:** the array is modified between queries (dynamic updates).

## Common Patterns & Problems

### 1. Range Sum Query — Immutable (LeetCode 303)
- **Problem:** Given an array, answer multiple queries for the sum of elements between indices i and j.
- **Key insight:** Build prefix sum array once. Each query is `prefix[j+1] - prefix[i]`.
- **Complexity:** O(n) preprocessing, O(1) per query.

### 2. Subarray Sum Equals K (LeetCode 560)
- **Problem:** Count the number of contiguous subarrays whose elements sum to k.
- **Key insight:** As you compute the running prefix sum, store each prefix sum in a hash map (value -> count). At each index, check if `current_prefix_sum - k` exists in the map. If it does, there are that many subarrays ending at the current index that sum to k. Initialize the map with `{0: 1}` to handle subarrays starting from index 0.
- **Complexity:** O(n) time, O(n) space.

### 3. Contiguous Array (LeetCode 525)
- **Problem:** Find the longest contiguous subarray with equal numbers of 0s and 1s.
- **Key insight:** Replace all 0s with -1s. Now the problem becomes "find the longest subarray with sum 0." Use prefix sum + hash map: store the first occurrence of each prefix sum value. When you see the same prefix sum again, the subarray between those two indices has sum 0.
- **Complexity:** O(n) time, O(n) space.

### 4. Product of Array Except Self (LeetCode 238)
- **Problem:** Return an array where each element is the product of all elements except itself, without using division.
- **Key insight:** Use prefix products and suffix products. `result[i] = prefix_product[i] * suffix_product[i]`. Can be done in O(1) extra space by computing one direction into the result array, then sweeping the other direction with a running product.
- **Complexity:** O(n) time, O(1) extra space.

### 5. 2D Range Sum Query — Immutable (LeetCode 304)
- **Problem:** Given a 2D matrix, answer multiple queries for the sum of elements in a sub-rectangle.
- **Key insight:** Build a 2D prefix sum matrix where `prefix[i][j]` = sum of all elements in the rectangle from (0,0) to (i-1,j-1). Use inclusion-exclusion to query any sub-rectangle: `sum = prefix[r2+1][c2+1] - prefix[r1][c2+1] - prefix[r2+1][c1] + prefix[r1][c1]`.
- **Complexity:** O(m*n) preprocessing, O(1) per query.

### 6. Minimum Size Subarray Sum (LeetCode 209)
- **Problem:** Find the minimal length subarray whose sum is at least target.
- **Key insight:** While this can be solved with prefix sum + binary search (O(n log n)), the optimal approach uses the sliding window technique (O(n)) because all numbers are positive. Prefix sum + binary search is useful when the array contains negative numbers and the sliding window invariant breaks.
- **Complexity:** O(n) with sliding window, O(n log n) with prefix sum + binary search.

### 7. Difference Array for Range Updates
- **Problem:** Apply many operations of "add value v to all elements from index l to r" and return the final array.
- **Key insight:** Instead of updating each element in the range (O(n) per update), maintain a difference array: add v at index l and subtract v at index r+1. After all updates, compute the prefix sum of the difference array to get the final values.
- **Complexity:** O(1) per update, O(n) to compute the final array.

## Common Mistakes

1. **Off-by-one errors in the prefix array size.** Using size `n+1` with `prefix[0] = 0` is the cleanest approach. It avoids special-casing queries that start at index 0. The formula becomes `sum(i, j) = prefix[j+1] - prefix[i]`.

2. **Forgetting to initialize the hash map with `{0: 1}` for subarray sum problems.** Without this, you miss subarrays that start from index 0. The initial entry represents the empty prefix.

3. **Applying prefix sum to problems with updates.** If the array changes between queries, prefix sum is invalid after each change. Use a segment tree or binary indexed tree (Fenwick tree) instead.

4. **Integer overflow in prefix sums.** For large arrays with large values, the prefix sum can overflow 32-bit integers. Use 64-bit integers (long in Java, no issue in Python).

5. **Confusing prefix sum with sliding window.** If you need the sum of a fixed-size window, a sliding window (add right, subtract left) is simpler and uses O(1) space. Prefix sum is better for arbitrary range queries.

6. **2D prefix sum inclusion-exclusion errors.** The formula has four terms with specific signs. Draw it out: you subtract two overlapping rectangles, but their overlap (the top-left corner) gets subtracted twice, so you add it back once.

## Key Takeaways

- Prefix sum trades O(n) preprocessing time and space for O(1) range sum queries. It is the right tool whenever you have multiple range queries on a static array.
- The combination of prefix sum + hash map solves "count subarrays with sum K" in O(n) — a technique that appears in many variations (sum equals K, sum divisible by K, equal 0s and 1s).
- The difference array is the inverse of prefix sum: it makes range updates O(1) and reconstruction O(n), ideal for batch range update problems.
- For 2D problems, the inclusion-exclusion principle extends prefix sums to matrices with O(1) rectangle sum queries.
- Always use a prefix array of size n+1 starting with 0 to avoid off-by-one errors and boundary special cases.
