---
domain: dsa
topic: problem-solving-approach
title: "Problem-Solving Approach"
level: beginner
tags: [problem-solving, patterns, constraints, edge-cases]
related: [dsa/time-complexity, dsa/space-complexity]
references:
  - https://en.wikipedia.org/wiki/problem_solving_approach
reviewed: false
last_reviewed: null
---

# Problem-Solving Approach

## What It Is

A systematic framework for tackling unfamiliar DSA problems, especially in interviews. The biggest mistake candidates make is jumping straight to coding. The best interviewees follow a disciplined process: understand the problem deeply, explore examples, start with brute force, optimize deliberately, then code and test. This approach prevents wasted time on wrong solutions, demonstrates structured thinking, and catches edge cases early.

The framework has six phases: Understand, Examples, Brute Force, Optimize, Code, and Test. Spending more time on the first four phases makes the last two dramatically faster and less error-prone.

## How It Works

### Phase 1: Understand the Problem (2-3 minutes)

**Do not start solving until you can restate the problem in your own words.**

- Read the problem statement carefully. Read it again.
- Identify the inputs: What are their types, ranges, and constraints?
- Identify the output: What exactly should be returned?
- Clarify ambiguities. Ask questions:
  - "Can the input be empty?"
  - "Are there duplicates?"
  - "Is the input sorted?"
  - "What should I return if no solution exists?"
  - "Can values be negative?"
  - "Are we optimizing for time or space?"

**Why this matters:** Many wrong solutions come from misunderstanding the problem. A solution that handles negative numbers when the input is always positive wastes effort. A solution that assumes sorted input when it is not produces wrong results.

### Phase 2: Work Through Examples (2-3 minutes)

**Create your own examples, do not just rely on the given ones.**

- Start with a small, normal case. Walk through it manually.
- Try an edge case: empty input, single element, all same values.
- Try a case where the answer is at a boundary.
- If you think you see a pattern, test it against an example that might break it.

**Example for "Two Sum":** Given an array and a target, find two numbers that add to the target.
- Normal: `[2, 7, 11, 15]`, target = 9 -> indices [0, 1]
- Edge: `[3, 3]`, target = 6 -> same value used twice, different indices
- Edge: `[1]`, target = 1 -> no solution (need two numbers)
- Negative: `[-1, 4, 5]`, target = 3 -> [-1, 4] works

### Phase 3: Brute Force First (1-2 minutes)

**Always start with the simplest correct solution, even if it is slow.**

Why brute force first?
1. It confirms you understand the problem — if you cannot write brute force, you do not understand the problem.
2. It gives you a baseline to optimize from.
3. It shows the interviewer you can produce a working solution.
4. Some "optimized" solutions are just the brute force with a data structure change.

State the brute force approach, its time and space complexity, and why it is suboptimal. Do not code it yet (unless asked). Use it as a launching pad for optimization.

**Example:** "The brute force for Two Sum is to check every pair — O(n^2) time. Let me think about how to do better."

### Phase 4: Optimize (3-5 minutes)

This is where DSA knowledge pays off. Apply optimization strategies systematically:

**Strategy 1: Use a better data structure.**
- Can a hash map give O(1) lookups instead of O(n) scans?
- Can a heap give O(log n) min/max instead of O(n) scans?
- Can a trie give O(L) prefix lookup instead of scanning all strings?

**Strategy 2: Sort first.**
- Sorting costs O(n log n) but enables binary search, two pointers, and greedy approaches.
- If the current solution is O(n^2), sorting to O(n log n) is an improvement.

**Strategy 3: Identify the pattern.**
- Does the problem involve sliding windows, two pointers, or prefix sums?
- Is it a graph problem in disguise (BFS/DFS)?
- Does it have optimal substructure and overlapping subproblems (DP)?
- Is it an interval problem? A monotonic stack problem?

**Strategy 4: Reduce the search space.**
- Can binary search eliminate half the possibilities each step?
- Can you prune branches in a backtracking solution?
- Can memoization avoid recomputing overlapping subproblems?

**Strategy 5: Work backward or transform the problem.**
- Can you solve an equivalent but simpler problem?
- Can you reformulate: "count subarrays with sum = k" becomes "find prefix sums that differ by k."
- Can you use complementary counting: "count invalid" = "count total - count valid."

**Strategy 6: Pre-compute.**
- Prefix sums for range queries.
- Frequency maps for counting queries.
- Precompute sorted order, cumulative statistics, or next-greater-element arrays.

### Phase 5: Code (10-15 minutes)

**Now — and only now — write the code.**

Guidelines:
- Use meaningful variable names. `left`, `right`, `count`, `result` instead of `i`, `j`, `c`, `r`.
- Write modular code. If a helper function makes the code cleaner, use one.
- Talk through your code as you write it. Explain what each block does and why.
- Do not optimize prematurely. Get a clean, correct solution first.

**Structure your code:**
1. Handle edge cases upfront (empty input, invalid arguments).
2. Initialize data structures and variables.
3. Main algorithm loop or recursion.
4. Return the result.

### Phase 6: Test and Verify (2-3 minutes)

**Do not say "done" without testing.**

- Trace through your code with a small example. Step through line by line. Verify each variable's value.
- Check edge cases: empty input, single element, all duplicates, sorted vs. reverse sorted, negative numbers, zeros.
- Check off-by-one errors: loop bounds, array indices, string lengths.
- Check return values: are you returning the right type? Index vs. value? Count vs. list?

**Common bugs caught during testing:**
- Forgetting to return the result.
- Wrong loop boundary (< vs <=, or wrong start/end).
- Not initializing variables (result starts at 0 when it should start at infinity, or vice versa).
- Accessing array out of bounds.

## Time & Space Complexity

The problem-solving approach itself has no complexity — it is a meta-strategy. But knowing how to quickly estimate complexity is part of the process:

**Quick estimation rules:**
- Single loop over n elements: O(n)
- Nested loop: O(n^2) or O(n * m)
- Loop with halving: O(log n)
- Recursion with branching factor b and depth d: O(b^d)
- Processing n elements with a heap: O(n log n)
- Sorting + linear scan: O(n log n)

**Use input constraints to guide target complexity:**
- n <= 10^4: O(n^2) might work
- n <= 10^5: O(n log n) is needed
- n <= 10^6: O(n) is needed

## When to Use

This framework applies to every unfamiliar problem. The time allocation shifts based on difficulty:

- **Easy problems (< 15 min):** Phases 1-3 are quick. The brute force is often the intended solution, or one optimization step away.
- **Medium problems (15-25 min):** Spend more time on Phase 4. The optimization step is the core of the problem.
- **Hard problems (25-40 min):** Phase 4 may require combining two patterns, a non-obvious transformation, or a complex data structure. Brute force is essential to build intuition.

## Common Patterns & Problems

### Pattern Recognition Checklist

When you are stuck at Phase 4, run through this checklist:

**Input type signals:**
- **Sorted array** -> Binary search, two pointers
- **Unsorted array** -> Hash map, sorting, or sliding window
- **String** -> Hash map (frequency), two pointers, sliding window, trie
- **Linked list** -> Fast/slow pointers, reversal, dummy head
- **Tree** -> DFS (recursive), BFS (level-order), path problems
- **Graph** -> BFS (shortest path), DFS (components, cycles), topological sort
- **Matrix/grid** -> BFS/DFS for traversal, DP for paths

**Problem type signals:**
- **"Find all / generate all"** -> Backtracking
- **"Find optimal (min/max)"** -> DP, greedy, or binary search on answer
- **"Find shortest path"** -> BFS (unweighted), Dijkstra (weighted)
- **"Count ways"** -> DP
- **"Top K / Kth largest"** -> Heap, quickselect, bucket sort
- **"Subarray/substring with property"** -> Sliding window, prefix sum, hash map
- **"Intervals / ranges"** -> Sort + sweep, merge intervals
- **"Parentheses / nested structure"** -> Stack
- **"Connected / reachable"** -> Union-Find, DFS, BFS

### Worked Example: Longest Substring Without Repeating Characters

**Phase 1 — Understand:** Given a string, find the length of the longest substring without repeating characters. Input: string. Output: integer (length). Can the string be empty? (Yes, return 0.) Characters: ASCII? Unicode?

**Phase 2 — Examples:**
- "abcabcbb" -> "abc" = 3
- "bbbbb" -> "b" = 1
- "" -> 0
- "abcdef" -> 6 (entire string)
- "aab" -> "ab" = 2

**Phase 3 — Brute Force:** Check every possible substring, verify no duplicates (using a set). O(n^3) time — O(n^2) substrings, O(n) to check each.

**Phase 4 — Optimize:** The brute force rechecks characters unnecessarily. Use a sliding window: expand right pointer, track characters in a set. When a duplicate is found, shrink from the left until the duplicate is removed. Each character is added and removed at most once. O(n) time, O(min(n, alphabet)) space.

**Phase 5 — Code:** Implement with left pointer, right pointer, hash set, and max_length tracker.

**Phase 6 — Test:** Trace through "abcabcbb" step by step. Verify left pointer moves correctly when 'a' is seen again at index 3.

## Common Mistakes

1. **Jumping to code too early.** The number one mistake. Writing code before understanding the problem leads to rewrites, bugs, and wasted time. In a 45-minute interview, spending 10 minutes thinking and 15 minutes coding beats spending 5 minutes thinking and 30 minutes debugging.

2. **Skipping brute force.** Even if you see the optimal solution, mention brute force. It shows completeness and gives you a fallback. If your optimized solution has a bug, you can revert to brute force and still have a working answer.

3. **Trying to find the optimal solution immediately.** Optimization is iterative. Go from O(n^3) to O(n^2) to O(n). Each step teaches you something about the problem's structure. Trying to jump to O(n) immediately often leads to overcomplicated or wrong solutions.

4. **Not communicating your thought process.** The interviewer cannot read your mind. Narrate: "I am considering using a hash map because I need O(1) lookups. The key would be the element, the value would be the index. Let me trace through an example to verify."

5. **Ignoring constraints.** The constraints tell you the expected complexity. If n = 10^6, your O(n^2) idea will not work. Use constraints to filter candidate approaches before investing time in them.

6. **Getting stuck on one approach.** If an approach is not working after 5 minutes, step back. Ask: "What am I assuming that might be wrong?" Try a completely different angle. The switch from "iterate through elements" to "binary search on the answer" is a different way of thinking about the same problem.

7. **Perfectionism over progress.** A working O(n log n) solution that you can code correctly is better than an O(n) solution you cannot implement without bugs. Get a correct solution first, optimize second.

8. **Not testing.** "It looks right" is not testing. Trace through the code with a concrete example. Check boundary conditions. A 2-minute trace saves 10 minutes of debugging.

## Key Takeaways

- Follow the six-phase framework: Understand, Examples, Brute Force, Optimize, Code, Test. Spending more time thinking reduces total time by avoiding rewrites and bugs.
- Always start with brute force. It confirms understanding, provides a baseline, and ensures you have at least one working solution. Then optimize deliberately.
- Use the pattern recognition checklist when stuck. The input type and problem type together narrow the candidates to 2-3 techniques. Try each against your examples.
- Communicate constantly during interviews. State your approach, justify your choices, flag concerns, and narrate your code. The process matters as much as the solution.
- Use input constraints to determine the target complexity before you start optimizing. A solution that does not fit the constraint is not worth pursuing, no matter how elegant.
