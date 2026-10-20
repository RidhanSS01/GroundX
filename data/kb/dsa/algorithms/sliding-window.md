---
domain: dsa
topic: sliding-window
title: "Sliding Window"
level: intermediate
tags: [sliding-window, subarray, window-size]
related: [dsa/two-pointers, dsa/arrays, dsa/strings]
references:
  - https://en.wikipedia.org/wiki/sliding_window
reviewed: false
last_reviewed: null
---

# Sliding Window

## What It Is
The sliding window technique maintains a contiguous subarray (or substring) defined by two pointers — a left and right boundary — that "slides" across the input. Instead of recalculating properties of the subarray from scratch each time, the window incrementally updates its state as the right pointer expands and the left pointer contracts. This transforms brute-force O(n^2) or O(n*k) solutions into O(n).

There are two main variants:
1. **Fixed-size window**: The window always has exactly k elements. Slide it one position at a time.
2. **Variable-size window**: The window expands (right pointer moves right) until a condition is violated, then contracts (left pointer moves right) until the condition is restored.

## How It Works

### Fixed-Size Window: Maximum Sum of Subarray of Size K
```
Array: [2, 1, 5, 1, 3, 2]  k = 3

Step 1: Window [2, 1, 5], sum = 8
Step 2: Slide → remove 2, add 1 → [1, 5, 1], sum = 7
Step 3: Slide → remove 1, add 3 → [5, 1, 3], sum = 9
Step 4: Slide → remove 5, add 2 → [1, 3, 2], sum = 6

Maximum sum = 9
```

Instead of summing k elements each time (O(nk)), we add the new element and subtract the departing one (O(1) per slide, O(n) total).

### Variable-Size Window: Smallest Subarray with Sum >= Target
```
Array: [2, 3, 1, 2, 4, 3]  Target: 7

right=0: sum=2, [2]
right=1: sum=5, [2,3]
right=2: sum=6, [2,3,1]
right=3: sum=8 >= 7, [2,3,1,2] → length 4
  shrink: left=1, sum=6, [3,1,2] → 6 < 7, stop
right=4: sum=10 >= 7, [3,1,2,4] → length 4
  shrink: left=2, sum=7 >= 7, [1,2,4] → length 3
  shrink: left=3, sum=6, [2,4] → 6 < 7, stop
right=5: sum=9 >= 7, [2,4,3] → length 3
  shrink: left=4, sum=7 >= 7, [4,3] → length 2
  shrink: left=5, sum=3, [3] → 3 < 7, stop

Minimum length = 2
```

### Variable-Size Window Template
```python
def sliding_window(s):
    left = 0
    window_state = {}  # hash map, counter, or other state
    result = 0  # or float('inf') for minimum

    for right in range(len(s)):
        # 1. Expand: add s[right] to window state
        update_state(window_state, s[right])

        # 2. Shrink: while window violates the constraint
        while window_is_invalid(window_state):
            # Remove s[left] from window state
            remove_from_state(window_state, s[left])
            left += 1

        # 3. Update result
        result = max(result, right - left + 1)  # or min for shortest

    return result
```

The template works because:
- Right pointer only moves forward → each element is added once
- Left pointer only moves forward → each element is removed at most once
- Total operations: O(2n) = O(n)

## Time & Space Complexity

| Pattern | Time | Space | Notes |
|---------|------|-------|-------|
| Fixed window | O(n) | O(1) or O(k) | O(1) for sum/avg, O(k) if storing window elements |
| Variable window (hash map) | O(n) | O(k) | k = alphabet size or number of distinct elements |
| Variable window (deque) | O(n) | O(k) | For sliding window maximum/minimum |
| Variable window (sorted) | O(n log k) | O(k) | If maintaining a sorted structure in the window |

**Why O(n) and not O(n^2)?** The left pointer never moves backward. Each element enters the window exactly once (when right advances) and leaves exactly once (when left advances). The total number of operations across all iterations is at most 2n.

## When to Use

Sliding window applies when:
- The problem involves **contiguous subarrays or substrings**
- You need to find a subarray/substring that satisfies some constraint (longest, shortest, containing specific elements)
- The constraint has a **monotonic property**: expanding the window can only make it "more violating" (or "less violating"), and shrinking works the opposite way

**Specific signals:**
- "Longest substring with at most K distinct characters"
- "Smallest subarray with sum >= X"
- "Maximum/minimum of all subarrays of size K"
- "Find all anagrams of pattern in string"
- "Longest substring without repeating characters"

**Do NOT use sliding window when:**
- The subarray doesn't need to be contiguous (use DP or greedy)
- The constraint isn't monotonic (e.g., "subarray with sum exactly K" for arrays with negative numbers — shrinking might increase or decrease the sum unpredictably)
- The elements can be rearranged (not a subarray problem)

## Common Patterns & Problems

### Pattern 1: Fixed Window with Hash Map — Find All Anagrams
Given string s and pattern p, find all start indices of p's anagrams in s. Maintain a frequency count of the window and compare with p's frequency count.
- Key insight: Use a "matches" counter that tracks how many characters have the correct frequency. When matches equals the number of distinct characters in p, you've found an anagram.
- Complexity: O(n) time, O(1) space (at most 26 characters)

### Pattern 2: Variable Window — Longest Substring Without Repeating Characters
Expand right, adding characters to a hash set. When a duplicate is found, shrink from the left until the duplicate is removed.
- Key insight: Use a hash map storing the last index of each character. When a repeat is found, jump left directly to `max(left, last_index + 1)`.
- Complexity: O(n) time, O(min(n, alphabet_size)) space

### Pattern 3: Variable Window — Longest Substring with At Most K Distinct Characters
Expand right, tracking character frequencies in a hash map. When the number of distinct characters exceeds K, shrink from the left.
- Variant: "Fruits into Baskets" (at most 2 types) is the same problem with K=2.
- Complexity: O(n) time, O(K) space

### Pattern 4: Variable Window — Minimum Window Substring
Find the shortest substring of s that contains all characters of t. Expand right until all characters of t are covered, then shrink left to minimize the window while maintaining coverage.
- Key insight: Use two hash maps — one for t's frequencies, one for the window. Track how many characters are "satisfied" (window count >= required count).
- Complexity: O(n + m) time, O(alphabet_size) space
- This is arguably the most important sliding window problem for interviews.

### Pattern 5: Fixed Window with Deque — Sliding Window Maximum
Find the maximum element in every window of size k. Use a monotonic deque (decreasing) that stores indices. The front of the deque is always the index of the maximum element in the current window.
- When adding element at index i: remove all indices from the back of the deque whose values are <= arr[i] (they'll never be the max). Add i.
- When sliding: if the front index is out of the window (< left), remove it.
- Complexity: O(n) time, O(k) space

### Pattern 6: Variable Window — Subarray Product Less Than K
Find the count of contiguous subarrays where the product of all elements is less than K. Expand right (multiply), shrink left (divide) when product >= K. The count of valid subarrays ending at right is `right - left + 1`.
- Key insight: Each new right position adds `right - left + 1` new valid subarrays.
- Complexity: O(n) time, O(1) space

### Pattern 7: Variable Window — Longest Repeating Character Replacement
Given a string and integer k, find the longest substring where you can replace at most k characters to make all characters the same. Track the count of the most frequent character in the window. If `window_size - max_freq > k`, shrink.
- Key insight: You don't need to decrease `max_freq` when shrinking — even if it's slightly stale, it can only cause the window to be slightly smaller than optimal, never incorrect, because valid windows with a higher `max_freq` will be found when that character appears more.
- Complexity: O(n) time, O(1) space

## Common Mistakes

1. **Not shrinking enough**: The inner while loop must shrink until the constraint is satisfied, not just shrink once. Using `if` instead of `while` for the shrink step is a common bug.

2. **Updating result at the wrong time**: For "longest" problems, update result after the window is valid (after shrinking). For "shortest" problems, update result while shrinking (each valid state during shrinking is a candidate).

3. **Using sliding window with negative numbers for sum problems**: If the array contains negative numbers, shrinking the window can increase the sum. The monotonic property breaks. Use prefix sums + hash map instead, or a different approach entirely.

4. **Off-by-one in window size**: The size of window [left, right] inclusive is `right - left + 1`, not `right - left`. This affects both the condition check and the result calculation.

5. **Forgetting to handle the initial window**: For fixed-size windows, you need to build the initial window of size k before you start sliding. For variable windows, the left pointer shouldn't move before the right pointer has moved far enough.

6. **Hash map not cleaned up on shrink**: When the left pointer moves past a character and its count drops to zero, you may need to remove it from the map entirely (not just decrement) if you're checking `len(map)` for the number of distinct elements.

7. **Confusing "at most K" with "exactly K"**: "Exactly K distinct" is solved as `at_most(K) - at_most(K-1)`. Don't try to maintain exactly K directly — the shrinking logic becomes much harder.

## Key Takeaways

- Sliding window converts O(n^2) brute force into O(n) by incrementally maintaining window state instead of recalculating from scratch.
- **Fixed window**: slide one step at a time, add right, remove left. **Variable window**: expand right until invalid, shrink left until valid.
- The hash-map-based variable window template solves a huge class of substring/subarray problems — memorize it.
- Sliding window requires a **monotonic constraint**: expanding always moves toward violating the constraint, shrinking always moves toward satisfying it. If this property doesn't hold, sliding window won't work.
- **Minimum Window Substring** is the gold standard sliding window problem. If you can solve it cleanly, you can solve nearly any sliding window variant.
