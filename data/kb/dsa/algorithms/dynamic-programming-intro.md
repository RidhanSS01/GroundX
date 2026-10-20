---
domain: dsa
topic: dynamic-programming-intro
title: "Dynamic Programming — Introduction"
level: intermediate
tags: [dynamic-programming, memoization, tabulation, overlapping-subproblems]
related: [dsa/dynamic-programming-patterns, dsa/recursion-backtracking, dsa/greedy]
references:
  - https://en.wikipedia.org/wiki/dynamic_programming_intro
reviewed: false
last_reviewed: null
---

# Dynamic Programming — Introduction

## What It Is
Dynamic programming (DP) is an optimization technique that solves complex problems by breaking them into overlapping subproblems, solving each subproblem once, and storing the results to avoid redundant computation. It transforms exponential brute-force solutions into polynomial-time solutions.

Two properties must hold for DP to apply:
1. **Optimal substructure**: The optimal solution to the problem can be constructed from optimal solutions of its subproblems. (If the best path from A to C goes through B, then the A-to-B and B-to-C segments must also be optimal.)
2. **Overlapping subproblems**: The same subproblems are solved repeatedly in a naive recursive approach. (Unlike divide-and-conquer, where subproblems are independent — merge sort splits into different halves each time.)

DP is not a specific algorithm but a problem-solving paradigm — a way of structuring your solution. The hardest part is recognizing when to use it and defining the right state.

## How It Works

### The Fibonacci Example
Naive recursion for Fibonacci(5):
```
fib(5)
├── fib(4)
│   ├── fib(3)
│   │   ├── fib(2) ← computed here
│   │   └── fib(1)
│   └── fib(2)     ← and again here
└── fib(3)          ← and fib(3) again here
    ├── fib(2)      ← and fib(2) again
    └── fib(1)
```

`fib(2)` is computed 3 times, `fib(3)` is computed 2 times. The total number of calls grows exponentially: O(2^n).

### Approach 1: Memoization (Top-Down)
Start with the recursive solution. Add a cache (dictionary or array) to store results of subproblems. Before computing, check if the answer is already cached.

```python
memo = {}
def fib(n):
    if n <= 1:
        return n
    if n in memo:
        return memo[n]
    memo[n] = fib(n - 1) + fib(n - 2)
    return memo[n]
```

Each subproblem is solved exactly once. Total: O(n) time, O(n) space.

### Approach 2: Tabulation (Bottom-Up)
Build the solution iteratively from the smallest subproblems up. Fill a table (array) in an order that ensures each subproblem's dependencies are already solved.

```python
def fib(n):
    if n <= 1:
        return n
    dp = [0] * (n + 1)
    dp[1] = 1
    for i in range(2, n + 1):
        dp[i] = dp[i-1] + dp[i-2]
    return dp[n]
```

Same O(n) time and O(n) space, but no recursion overhead. Can often be space-optimized.

### Space Optimization
When the current state depends only on a fixed number of previous states, you don't need the full table.

```python
def fib(n):
    if n <= 1:
        return n
    prev2, prev1 = 0, 1
    for i in range(2, n + 1):
        curr = prev1 + prev2
        prev2 = prev1
        prev1 = curr
    return prev1
```

O(n) time, O(1) space.

## Time & Space Complexity

| Aspect | Memoization (Top-Down) | Tabulation (Bottom-Up) |
|--------|----------------------|----------------------|
| Time | O(number of states * time per state) | Same |
| Space | O(number of states) + O(recursion depth) | O(number of states), often reducible |
| Overhead | Function call overhead, hash map lookups | Array indexing (faster) |
| Computes | Only reachable states | All states in the table |

**Why does DP reduce exponential to polynomial?** Without DP, the recursion tree has exponential nodes because subproblems are recomputed. With DP, each of the n subproblems is solved once. If each subproblem takes O(1) work, total is O(n). If each takes O(n) work (e.g., trying all previous elements), total is O(n^2). The key formula: **Time = Number of distinct states x Work per state**.

## When to Use

**Signals that a problem needs DP:**
- "Find the minimum/maximum cost/value/length"
- "Count the number of ways to..."
- "Is it possible to...?" (reachability in a state space)
- "What is the longest/shortest...?"
- The problem involves making a sequence of decisions
- A greedy approach doesn't work because local choices affect future options
- The brute-force solution involves trying all combinations/permutations

**DP vs. Greedy:**
Greedy makes the locally optimal choice at each step and never reconsiders. DP considers all choices and picks the best overall. Use greedy when the greedy choice property holds (locally optimal implies globally optimal). Use DP when it doesn't.

Example: Coin change with coins [1, 3, 4], target 6. Greedy picks 4+1+1=3 coins. DP finds 3+3=2 coins. Greedy fails because picking 4 first is locally optimal but globally suboptimal.

**DP vs. Backtracking:**
Backtracking explores all possibilities and is typically exponential. DP is applicable when the search space has overlapping subproblems — memoizing the backtracking solution converts it to DP. If subproblems don't overlap (e.g., N-Queens), DP doesn't help.

**Memoization vs. Tabulation:**
- **Memoization** is easier to implement — just add caching to a recursive solution. It computes only needed states (good when the state space is sparse). Risk: stack overflow for deep recursion.
- **Tabulation** is generally faster (no function call overhead, better cache performance). It allows space optimization more naturally. Requires figuring out the correct fill order.

**Rule of thumb**: Start with memoization for clarity, convert to tabulation if performance matters.

## Common Patterns & Problems

### Identifying the State
The state is the minimum information needed to describe the current situation so you can make a decision. Common state dimensions:
- **Index in array/string**: dp[i] = answer considering elements 0..i
- **Two indices**: dp[i][j] = answer for subarray/substring from i to j
- **Index + capacity/budget**: dp[i][w] = answer considering first i items with capacity w
- **Index + previous choice**: dp[i][last] = answer at position i given the last choice was `last`

### The Four Steps to Solve Any DP Problem
1. **Define the state**: What does `dp[i]` (or `dp[i][j]`) represent? Be precise.
2. **Find the recurrence**: How does `dp[i]` relate to smaller subproblems? What decisions are being made?
3. **Determine base cases**: What are the simplest subproblems you can solve directly?
4. **Determine the computation order**: Fill the table so dependencies are computed first. (For 1D, usually left-to-right. For 2D, often row-by-row or diagonally.)

### Example: Coin Change
Given coins of certain denominations, find the minimum number of coins to make a target amount.

**State**: `dp[amount]` = minimum coins needed to make `amount`
**Recurrence**: `dp[amount] = min(dp[amount - coin] + 1)` for each coin
**Base case**: `dp[0] = 0` (zero coins needed for amount zero)
**Order**: Fill from `dp[1]` to `dp[target]`

```
Coins: [1, 3, 4], Target: 6
dp[0] = 0
dp[1] = dp[0] + 1 = 1  (use coin 1)
dp[2] = dp[1] + 1 = 2  (use coin 1)
dp[3] = min(dp[2]+1, dp[0]+1) = 1  (use coin 3)
dp[4] = min(dp[3]+1, dp[1]+1, dp[0]+1) = 1  (use coin 4)
dp[5] = min(dp[4]+1, dp[2]+1, dp[1]+1) = 2
dp[6] = min(dp[5]+1, dp[3]+1, dp[2]+1) = 2  (use coin 3 twice)
```

### Example: Longest Increasing Subsequence (LIS)
**State**: `dp[i]` = length of the longest increasing subsequence ending at index i
**Recurrence**: `dp[i] = max(dp[j] + 1)` for all j < i where `nums[j] < nums[i]`
**Base case**: `dp[i] = 1` (each element is a subsequence of length 1)
**Answer**: `max(dp[i])` for all i

This is O(n^2). An O(n log n) solution exists using binary search with a patience sorting approach, but the O(n^2) DP is the foundational version.

## Common Mistakes

1. **Wrong state definition**: If your state doesn't capture enough information, the recurrence will be wrong. For example, in the "house robber" problem, dp[i] must represent the maximum money considering houses 0..i, not just whether house i is robbed.

2. **Missing base cases**: Forgetting dp[0] or initializing incorrectly leads to cascading errors. Always think about the smallest possible input.

3. **Wrong computation order**: In tabulation, computing dp[i] before its dependencies dp[i-1], dp[i-2], etc. gives wrong results. Ensure dependencies are filled first.

4. **Not returning the right thing**: The answer might be dp[n], dp[n-1], max(dp), or dp[0][n-1] depending on the problem. Make sure your state definition matches what you return.

5. **Confusing "number of ways" with "min/max value"**: "Count ways" uses addition (dp[i] = sum of dp[subproblems]). "Min/max" uses min/max. Mixing these up is a common error.

6. **Applying DP when greedy works**: DP is more general but slower. If the problem has the greedy choice property (e.g., activity selection, fractional knapsack), use greedy for O(n log n) instead of O(n^2) DP.

7. **Not considering space optimization**: Many DP solutions can reduce space from O(n^2) to O(n) or from O(n) to O(1) by observing that only a few previous rows/values are needed.

## Key Takeaways

- DP = recursion + memoization (or equivalently, filling a table bottom-up). It works when subproblems overlap and optimal substructure exists.
- The hardest part is **defining the state** — what does dp[i] mean? Once you have that, the recurrence usually follows.
- **Time = states x work per state**. If you have n states and each does O(1) work, it's O(n). If each examines all previous states, it's O(n^2).
- Start with memoized recursion for correctness, then convert to tabulation for performance, then optimize space if possible.
- If you can solve a problem greedily, do so — DP is the fallback when greedy fails, which you can often verify by finding a counterexample to the greedy approach.
