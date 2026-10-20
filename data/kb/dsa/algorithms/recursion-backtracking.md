---
domain: dsa
topic: recursion-backtracking
title: "Recursion and Backtracking"
level: intermediate
tags: [recursion, backtracking, permutations, combinations]
related: [dsa/dynamic-programming-intro, dsa/trees-binary]
references:
  - https://en.wikipedia.org/wiki/recursion_backtracking
reviewed: false
last_reviewed: null
---

# Recursion and Backtracking

## What It Is
**Recursion** is a technique where a function calls itself to solve smaller instances of the same problem. Every recursive solution has two components: a base case (the simplest instance that can be solved directly) and a recursive case (breaking the problem into smaller subproblems and combining their solutions).

**Backtracking** is a systematic method for exploring all possible configurations of a solution by building candidates incrementally and abandoning ("backtracking" from) a candidate as soon as it is determined that it cannot lead to a valid solution. It is essentially a depth-first search through the space of possible solutions, with pruning.

Backtracking is the engine behind solving permutations, combinations, subsets, constraint satisfaction problems (Sudoku, N-Queens), and many graph traversal problems.

## How It Works

### Recursion Mechanics
When a function calls itself, each call gets its own stack frame with its own local variables. The call stack grows with each recursive call and shrinks as calls return.

Example — Factorial:
```
factorial(4)
  → 4 * factorial(3)
    → 3 * factorial(2)
      → 2 * factorial(1)
        → return 1          # base case
      → return 2 * 1 = 2
    → return 3 * 2 = 6
  → return 4 * 6 = 24
```

The call stack at its deepest holds 4 frames. Each frame waits for the deeper call to return before it can complete its computation.

### Backtracking Template
```python
def backtrack(candidates, path, result):
    if is_solution(path):
        result.append(path[:])  # copy the current path
        return

    for candidate in get_candidates(candidates, path):
        if is_valid(candidate, path):  # pruning
            path.append(candidate)       # make choice
            backtrack(candidates, path, result)  # explore
            path.pop()                   # undo choice (backtrack)
```

The three critical steps in each recursive call:
1. **Choose**: Add a candidate to the current partial solution
2. **Explore**: Recurse with the updated partial solution
3. **Unchoose**: Remove the candidate to restore state for the next iteration

### Walkthrough — Generating All Subsets of [1, 2, 3]
```
backtrack(start=0, path=[])
  ├── include 1: backtrack(start=1, path=[1])
  │   ├── include 2: backtrack(start=2, path=[1,2])
  │   │   ├── include 3: backtrack(start=3, path=[1,2,3]) → record [1,2,3]
  │   │   └── skip 3: → record [1,2]
  │   └── skip 2, include 3: backtrack(start=3, path=[1,3]) → record [1,3]
  │   └── done → record [1]
  ├── skip 1, include 2: backtrack(start=2, path=[2])
  │   ├── include 3: backtrack(start=3, path=[2,3]) → record [2,3]
  │   └── skip 3: → record [2]
  └── skip 1,2, include 3: backtrack(start=3, path=[3]) → record [3]
  └── done → record []

Result: [[], [1], [1,2], [1,2,3], [1,3], [2], [2,3], [3]]
```

## Time & Space Complexity

| Problem | Time | Space | Why |
|---------|------|-------|-----|
| Subsets | O(2^n) | O(n) call stack | Each element is either included or not → 2^n subsets |
| Permutations | O(n! * n) | O(n) call stack | n! permutations, O(n) to copy each |
| Combinations (n choose k) | O(C(n,k) * k) | O(k) call stack | C(n,k) combinations, O(k) to copy each |
| N-Queens | O(n!) | O(n) | At most n choices for first row, n-1 for second, etc. (with pruning) |
| Sudoku | O(9^empty_cells) | O(empty_cells) | 9 choices per cell, pruned heavily |

**Space complexity** for recursion is determined by the maximum depth of the call stack. For problems on arrays of size n, this is typically O(n). Each stack frame stores local variables and the return address.

**Why exponential time?** Backtracking explores a tree of decisions. If each decision has b choices and the tree has depth d, the total nodes are O(b^d). Pruning reduces this in practice but doesn't change the worst case.

## When to Use

**Use recursion when:**
- The problem has a natural recursive structure (trees, divide-and-conquer, mathematical definitions like factorial/Fibonacci)
- The problem can be broken into identical smaller subproblems
- A clean recursive solution is more readable than an iterative one

**Use backtracking when:**
- You need to find **all** solutions (or one valid solution) in a combinatorial search space
- The solution is built incrementally, and partial solutions can be validated early (pruning)
- The problem involves choices at each step: include/exclude, place/don't place, assign/don't assign

**Use iteration instead when:**
- Recursion depth could exceed stack limits (e.g., n > 10,000 in Python with default limit)
- The problem is a simple linear traversal disguised as recursion (e.g., sum of array)
- Tail recursion can be converted to a loop for better performance

**Use DP instead when:**
- Subproblems overlap (the same subproblem is solved multiple times) — backtracking will be exponentially slower without memoization

## Common Patterns & Problems

### Pattern 1: Subsets
Generate all subsets of a set. At each element, make a binary choice: include it or skip it.
- Implementation: Iterate through elements, for each starting index, add element to path, recurse with next index, then remove.
- With duplicates: Sort the array first. Skip element if `nums[i] == nums[i-1]` and `i > start` (to avoid duplicate subsets).
- Complexity: O(2^n * n)

### Pattern 2: Permutations
Generate all orderings of a set. At each position, choose from remaining elements.
- Implementation: Use a `used` boolean array or swap elements in-place.
- With duplicates: Sort first. Skip if `nums[i] == nums[i-1]` and `used[i-1] == false` (meaning the previous identical element was unselected at this level, so we'd generate a duplicate).
- Complexity: O(n! * n)

### Pattern 3: Combinations
Choose k elements from n. Similar to subsets but with a fixed-size constraint.
- Implementation: Like subsets, but only record when `path.length == k`. Prune when remaining elements aren't enough to reach k.
- Pruning: If `n - start + 1 < k - len(path)`, stop early — not enough elements left.
- Complexity: O(C(n,k) * k)

### Pattern 4: Combination Sum
Find combinations that sum to a target. Elements may be reused (unbounded) or used once.
- Unbounded: Recurse with the same start index (allowing reuse of current element).
- Bounded (each element used once): Recurse with start + 1.
- Key pruning: Sort the array. If current element exceeds remaining target, break — all subsequent elements are larger.
- Complexity: Depends on branching factor and depth; generally exponential.

### Pattern 5: N-Queens
Place n queens on an n x n board so no two attack each other.
- Row by row: Place one queen per row. For each row, try each column.
- Pruning: Track occupied columns, occupied diagonals (row - col), and occupied anti-diagonals (row + col) using sets.
- Key insight: Only one queen per row, so you never need to check row conflicts.
- Complexity: O(n!) with pruning

### Pattern 6: Word Search
Given a 2D grid of characters, find if a word exists by following adjacent (up/down/left/right) cells.
- Backtracking: At each cell, try all four directions. Mark cells as visited to avoid cycles.
- Key pattern: Modify the grid in-place (mark with '#') to track visited cells, restore on backtrack.
- Complexity: O(m * n * 4^L) where L is word length

### Pattern 7: Generate Parentheses
Generate all valid combinations of n pairs of parentheses.
- Choices: At each position, add '(' if open_count < n, add ')' if close_count < open_count.
- The constraint (close < open) is the pruning rule that ensures validity.
- Complexity: O(4^n / sqrt(n)) — the nth Catalan number

## Common Mistakes

1. **Forgetting to undo the choice (backtrack)**: If you modify state (append to path, mark as visited) before recursing, you must undo it after the recursive call returns. This is the most common backtracking bug.

2. **Passing mutable objects without copying**: When recording a solution, `result.append(path)` stores a reference to the same list that will be modified later. Always copy: `result.append(path[:])` or `result.append(list(path))`.

3. **Not handling duplicates properly**: For inputs like `[1, 1, 2]`, generating subsets or permutations without duplicate-skipping logic produces duplicate results. Sort first, then skip elements where `nums[i] == nums[i-1]` at the appropriate condition.

4. **Stack overflow from deep recursion**: Python's default recursion limit is 1000. For problems with deep recursion (n > 1000), either increase `sys.setrecursionlimit()` or convert to an iterative approach with an explicit stack.

5. **Inefficient pruning (or no pruning)**: Backtracking without pruning explores the entire search tree. Always check if the current partial solution can possibly lead to a valid complete solution before recursing.

6. **Confusing subsets vs. combinations vs. permutations**: Subsets are unordered, any size. Combinations are unordered, fixed size k. Permutations are ordered, all elements. Each has a different template and recurrence.

7. **Modifying the iteration variable during recursion**: In `for i in range(start, n)`, calling `backtrack(i)` vs. `backtrack(i+1)` has fundamentally different meanings (allow reuse vs. don't). Getting this wrong is a subtle but critical error.

## Key Takeaways

- **Recursion** = function calls itself with smaller input + base case that stops the recursion. Visualize it as a tree of calls.
- **Backtracking** = build a solution incrementally, explore via recursion, undo choices when they don't lead to a valid solution. The template is: choose, explore, unchoose.
- The three core combinatorial problems — **subsets, permutations, combinations** — are the foundation. Master their templates and duplicate-handling variants.
- **Pruning** is what makes backtracking practical. Without it, you're doing brute-force enumeration. Identify invalid partial solutions early and cut the search.
- Backtracking explores O(b^d) states in the worst case. When subproblems overlap, add memoization to convert backtracking into dynamic programming.
