---
domain: dsa
topic: dynamic-programming-patterns
title: "Dynamic Programming Patterns"
level: intermediate
tags: [dp-patterns, knapsack, subsequence, interval-dp]
related: [dsa/dynamic-programming-intro, dsa/greedy]
references:
  - https://en.wikipedia.org/wiki/dynamic_programming_patterns
reviewed: false
last_reviewed: null
---

# Dynamic Programming Patterns

## What It Is
DP problems follow recognizable patterns based on the structure of their state and transitions. Once you identify the pattern, defining the state, recurrence, and base cases becomes mechanical. This document covers the most frequently tested DP patterns: 1D problems, 2D grid/string problems, knapsack variants, and interval DP. Each pattern has a template you can adapt.

## How It Works

### 1D DP: State depends on previous elements in a sequence

**Climbing Stairs**: You can climb 1 or 2 steps. How many ways to reach step n?
```
State: dp[i] = number of ways to reach step i
Recurrence: dp[i] = dp[i-1] + dp[i-2]
Base: dp[0] = 1, dp[1] = 1

n=4: dp = [1, 1, 2, 3, 5] → 5 ways
```
This is literally Fibonacci. O(n) time, O(1) space with two variables.

**House Robber**: Rob houses in a line; can't rob two adjacent houses. Maximize total money.
```
State: dp[i] = max money from houses 0..i
Recurrence: dp[i] = max(dp[i-1], dp[i-2] + nums[i])
  - Skip house i: dp[i-1]
  - Rob house i: dp[i-2] + nums[i] (can't rob i-1)
Base: dp[0] = nums[0], dp[1] = max(nums[0], nums[1])

nums = [2, 7, 9, 3, 1]
dp[0] = 2
dp[1] = max(2, 7) = 7
dp[2] = max(7, 2+9) = 11
dp[3] = max(11, 7+3) = 11
dp[4] = max(11, 11+1) = 12
```
O(n) time, O(1) space.

**House Robber II** (circular): First and last houses are adjacent. Run House Robber twice: once on houses [0..n-2], once on [1..n-1]. Take the maximum.

**Longest Increasing Subsequence (LIS)**:
```
State: dp[i] = length of LIS ending at index i
Recurrence: dp[i] = max(dp[j] + 1) for all j < i where nums[j] < nums[i]
Base: dp[i] = 1

nums = [10, 9, 2, 5, 3, 7, 101, 18]
dp   = [1,  1, 1, 2, 2, 3, 4,   4]
Answer: max(dp) = 4 → [2, 3, 7, 101] or [2, 5, 7, 101]
```
O(n^2) time. The O(n log n) solution uses binary search with a "tails" array.

**Maximum Subarray (Kadane's Algorithm)**:
```
State: dp[i] = maximum sum subarray ending at index i
Recurrence: dp[i] = max(nums[i], dp[i-1] + nums[i])
  - Either start a new subarray at i, or extend the previous one
Base: dp[0] = nums[0]

nums = [-2, 1, -3, 4, -1, 2, 1, -5, 4]
dp   = [-2, 1, -2, 4,  3, 5, 6,  1, 5]
Answer: max(dp) = 6 → [4, -1, 2, 1]
```
O(n) time, O(1) space. Kadane's is the textbook example of 1D DP space optimization.

### 2D DP: Grid Problems

**Unique Paths**: Count paths from top-left to bottom-right, moving only right or down.
```
State: dp[i][j] = number of paths to reach cell (i, j)
Recurrence: dp[i][j] = dp[i-1][j] + dp[i][j-1]
Base: dp[0][j] = 1, dp[i][0] = 1 (only one way along edges)

3x3 grid:
1  1  1
1  2  3
1  3  6 → 6 paths
```
O(m*n) time. Space can be reduced to O(n) using a single row.

**Minimum Path Sum**: Same grid, find path with minimum sum.
```
dp[i][j] = grid[i][j] + min(dp[i-1][j], dp[i][j-1])
```

**Unique Paths with Obstacles**: Same as unique paths, but blocked cells have dp[i][j] = 0.

### 2D DP: String Problems

**Longest Common Subsequence (LCS)**:
```
State: dp[i][j] = length of LCS of text1[0..i-1] and text2[0..j-1]
Recurrence:
  if text1[i-1] == text2[j-1]: dp[i][j] = dp[i-1][j-1] + 1
  else: dp[i][j] = max(dp[i-1][j], dp[i][j-1])
Base: dp[0][j] = 0, dp[i][0] = 0

text1 = "abcde", text2 = "ace"
     ""  a  c  e
""  [ 0  0  0  0 ]
a   [ 0  1  1  1 ]
b   [ 0  1  1  1 ]
c   [ 0  1  2  2 ]
d   [ 0  1  2  2 ]
e   [ 0  1  2  3 ]
Answer: 3 → "ace"
```
O(m*n) time and space. Space reducible to O(min(m,n)).

**Edit Distance (Levenshtein Distance)**: Minimum operations (insert, delete, replace) to convert word1 to word2.
```
State: dp[i][j] = edit distance between word1[0..i-1] and word2[0..j-1]
Recurrence:
  if word1[i-1] == word2[j-1]: dp[i][j] = dp[i-1][j-1]  (no operation needed)
  else: dp[i][j] = 1 + min(
    dp[i-1][j],    # delete from word1
    dp[i][j-1],    # insert into word1
    dp[i-1][j-1]   # replace
  )
Base: dp[i][0] = i (delete all), dp[0][j] = j (insert all)

word1 = "horse", word2 = "ros"
      ""  r  o  s
""  [  0  1  2  3 ]
h   [  1  1  2  3 ]
o   [  2  2  1  2 ]
r   [  3  2  2  2 ]
s   [  4  3  3  2 ]
e   [  5  4  4  3 ]
Answer: 3
```
O(m*n) time and space.

**Longest Palindromic Subsequence**: LPS of string s = LCS of s and reverse(s). Alternatively:
```
dp[i][j] = length of longest palindromic subsequence in s[i..j]
if s[i] == s[j]: dp[i][j] = dp[i+1][j-1] + 2
else: dp[i][j] = max(dp[i+1][j], dp[i][j-1])
```
Fill diagonally (by length of substring). O(n^2).

### Knapsack Problems

**0/1 Knapsack**: Given n items with weights and values, and a capacity W, maximize value without exceeding capacity. Each item used at most once.
```
State: dp[i][w] = max value using first i items with capacity w
Recurrence:
  dp[i][w] = max(
    dp[i-1][w],              # skip item i
    dp[i-1][w-weight[i]] + value[i]  # take item i (if weight[i] <= w)
  )
Base: dp[0][w] = 0 for all w

items: weights=[1,3,4,5], values=[1,4,5,7], W=7
dp table (rows=items, cols=capacity 0..7):
       0  1  2  3  4  5  6  7
none:  0  0  0  0  0  0  0  0
w=1:   0  1  1  1  1  1  1  1
w=3:   0  1  1  4  5  5  5  5
w=4:   0  1  1  4  5  6  6  9
w=5:   0  1  1  4  5  7  8  9
Answer: 9 (items with weight 3 and 4, values 4+5)
```
O(n*W) time and space. Space reducible to O(W) by filling right-to-left in the capacity dimension.

**Unbounded Knapsack**: Each item can be used unlimited times.
```
dp[w] = max value with capacity w
dp[w] = max(dp[w], dp[w - weight[i]] + value[i]) for each item i

Fill left-to-right (allows reuse, unlike 0/1 which fills right-to-left).
```

**Coin Change (minimum coins)**: This is unbounded knapsack where all "values" are 1 (each coin costs 1 coin) and you minimize.
```
dp[amount] = min(dp[amount - coin] + 1) for each coin
```

**Coin Change 2 (count ways)**: Count combinations summing to target.
```
dp[amount] = sum(dp[amount - coin]) for each coin
Iterate coins in outer loop to avoid counting permutations as different combinations.
```

**Subset Sum / Partition Equal Subset Sum**: Can you partition an array into two subsets with equal sum? This is 0/1 knapsack with target = sum/2.
```
dp[j] = true if a subset summing to j exists
dp[j] = dp[j] or dp[j - nums[i]]
```

### Interval DP

**Matrix Chain Multiplication**: Given matrices with dimensions, find the optimal parenthesization to minimize multiplication cost.
```
State: dp[i][j] = minimum cost to multiply matrices i through j
Recurrence: dp[i][j] = min(dp[i][k] + dp[k+1][j] + cost(i,k,j)) for k in [i, j-1]
Base: dp[i][i] = 0 (single matrix, no multiplication)
```

**Burst Balloons**: Burst all balloons to maximize coins. Bursting balloon i earns `nums[left] * nums[i] * nums[right]`.
```
State: dp[i][j] = max coins from bursting all balloons in (i, j) exclusive
Recurrence: dp[i][j] = max(dp[i][k] + dp[k][j] + nums[i]*nums[k]*nums[j]) for k in (i, j)
  Think of k as the LAST balloon to burst in the interval.
```

**Palindrome Partitioning II**: Minimum cuts to partition a string into palindromes.
```
dp[i] = minimum cuts for s[0..i]
dp[i] = min(dp[j-1] + 1) for all j where s[j..i] is a palindrome
Precompute palindrome table to check s[j..i] in O(1).
```

Interval DP problems always iterate by interval length (from small to large), as longer intervals depend on shorter ones.

## Time & Space Complexity

| Pattern | Time | Space | Key Dimension |
|---------|------|-------|---------------|
| 1D (Climbing Stairs, House Robber) | O(n) | O(1) | Single sequence |
| 1D (LIS) | O(n^2) or O(n log n) | O(n) | All previous elements |
| 2D Grid (Unique Paths) | O(m*n) | O(n) | Grid cells |
| 2D String (LCS, Edit Distance) | O(m*n) | O(min(m,n)) | Two string indices |
| 0/1 Knapsack | O(n*W) | O(W) | Items x capacity |
| Unbounded Knapsack | O(n*W) | O(W) | Items x capacity |
| Interval DP | O(n^3) | O(n^2) | Interval endpoints |

## When to Use

- **1D DP**: Problem involves decisions along a sequence where each decision depends on a fixed number of previous decisions. Look for: "maximum/minimum considering elements up to i."
- **2D Grid DP**: Pathfinding in a grid with constraints. Look for: movement restrictions (only right/down), obstacles, costs.
- **2D String DP**: Comparing/transforming two strings. Look for: "longest common X," "edit distance," "interleaving."
- **Knapsack**: Choosing items subject to a budget/capacity constraint. Look for: "maximize value with weight limit," "can we reach exact target sum," "number of ways to make amount."
- **Interval DP**: Optimal strategy for a range that is divided into subranges. Look for: "minimum cost to merge," "optimal parenthesization," "game theory on subarrays."

## Common Mistakes

1. **Wrong outer loop for coin change variants**: For counting combinations (not permutations), coins must be the outer loop and amounts the inner loop. Reversing them counts different orderings as distinct.

2. **0/1 knapsack space optimization direction**: When reducing to 1D, iterate capacity **right-to-left** for 0/1 knapsack (each item used once) and **left-to-right** for unbounded knapsack. Getting this backward allows items to be used multiple times (or prevents reuse) incorrectly.

3. **Interval DP iteration order**: You must iterate by interval length, not by starting index. `dp[i][j]` depends on `dp[i][k]` and `dp[k+1][j]` where k is between i and j, so shorter intervals must be computed first.

4. **Forgetting to initialize properly**: For "minimum" problems, initialize dp values to infinity (not zero). For "count" problems, dp[0] is usually 1 (one way to make zero), not 0.

5. **LCS/Edit Distance off-by-one**: `dp[i][j]` typically represents the answer for `text1[0..i-1]` and `text2[0..j-1]` (1-indexed DP with 0 as the empty-string base case). Accessing `text1[i]` instead of `text1[i-1]` is a silent bug.

## Key Takeaways

- Most DP problems fall into a few patterns: **1D sequence**, **2D grid/string**, **knapsack**, or **interval**. Recognizing the pattern is half the battle.
- **Knapsack** is everywhere in disguise: subset sum, coin change, partition problems, even some scheduling problems are knapsack variants.
- Space optimization is almost always possible: 2D tables that depend only on the previous row reduce to 1D; 1D tables that depend only on two previous values reduce to O(1).
- **Interval DP** is the least intuitive pattern but follows a consistent template: iterate by length, try all split points, combine subintervals.
- To master DP patterns, solve these problems in order: Climbing Stairs, House Robber, Coin Change, LCS, Edit Distance, 0/1 Knapsack, then Burst Balloons.
