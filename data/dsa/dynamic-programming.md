# Dynamic Programming

Dynamic programming (DP) is an algorithmic technique that solves complex problems by breaking them into smaller overlapping subproblems, solving each subproblem only once, and storing the results to avoid redundant computation. It is applicable when a problem has two key properties: optimal substructure and overlapping subproblems.

## Key Concepts

### Optimal Substructure

A problem has optimal substructure if the optimal solution can be constructed from optimal solutions of its subproblems. For example, the shortest path from A to C through B is the shortest path from A to B plus the shortest path from B to C.

### Overlapping Subproblems

A problem has overlapping subproblems when the same subproblems are solved multiple times. For example, computing Fibonacci(5) requires Fibonacci(3) twice. Without DP, a recursive solution recomputes these, leading to exponential time complexity.

## Two Approaches

### Top-Down (Memoization)

Start with the original problem, break it down recursively, and cache results as they are computed. Uses recursion with a hash map or array to store solved subproblems.

Advantages: Only solves subproblems that are actually needed. More intuitive if the recursive structure is natural.

### Bottom-Up (Tabulation)

Start with the smallest subproblems, solve them first, and build up to the original problem iteratively. Uses a table (usually an array) filled in order.

Advantages: No recursion overhead. Often more space-efficient since you can discard old rows of the table.

## Classic DP Problems

### Fibonacci Numbers

The simplest DP example. `fib(n) = fib(n-1) + fib(n-2)`.

- Naive recursion: O(2^n) time.
- With memoization: O(n) time, O(n) space.
- Bottom-up with space optimization: O(n) time, O(1) space — just track the previous two values.

### 0/1 Knapsack

Given items with weights and values, find the maximum value achievable within a weight limit, where each item can be taken or left.

- State: `dp[i][w]` = max value using items 1..i with weight limit w.
- Transition: `dp[i][w] = max(dp[i-1][w], dp[i-1][w-weight[i]] + value[i])`.
- Time: O(n * W), Space: O(n * W), optimizable to O(W).

### Longest Common Subsequence (LCS)

Find the longest subsequence common to two strings.

- State: `dp[i][j]` = LCS length of first i characters and first j characters.
- Transition: If characters match, `dp[i][j] = dp[i-1][j-1] + 1`. Otherwise, `dp[i][j] = max(dp[i-1][j], dp[i][j-1])`.
- Time: O(m * n), Space: O(m * n), optimizable to O(min(m, n)).

### Coin Change

Find the minimum number of coins to make a given amount.

- State: `dp[amount]` = minimum coins needed.
- Transition: `dp[a] = min(dp[a - coin] + 1)` for each coin denomination.
- Time: O(amount * coins), Space: O(amount).

## How to Identify DP Problems

Look for these signals:
- The problem asks for the minimum, maximum, or count of ways.
- A greedy approach doesn't work because local optimal choices don't lead to global optimal.
- The problem can be broken into subproblems of the same structure.
- You notice repeated computation in a recursive solution.

## Steps to Solve a DP Problem

1. **Define the state:** What does `dp[i]` (or `dp[i][j]`) represent?
2. **Find the transition:** How does `dp[i]` relate to smaller subproblems?
3. **Set base cases:** What are the smallest subproblems you can solve directly?
4. **Determine the order:** Which subproblems must be solved before others?
5. **Optimize space:** Can you reduce the table to fewer rows or a single array?

## Time and Space Complexity

DP transforms exponential brute-force solutions into polynomial ones. The time complexity is typically the number of states multiplied by the time per transition. The space complexity is the size of the DP table, which can often be optimized when each state depends only on a constant number of previous states.

Dynamic programming is one of the most powerful techniques in competitive programming and coding interviews. Mastering it requires practice with many problem types: sequence DP, interval DP, tree DP, bitmask DP, and digit DP.
