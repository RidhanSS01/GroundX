---
domain: dsa
topic: pattern-stack-monotonic
title: "Monotonic Stack"
level: intermediate
tags: [monotonic-stack, next-greater, histogram]
related: [dsa/stacks, dsa/arrays]
references:
  - https://en.wikipedia.org/wiki/pattern_stack_monotonic
reviewed: false
last_reviewed: null
---

# Monotonic Stack

## What It Is

A monotonic stack is a stack that maintains its elements in either strictly increasing or strictly decreasing order from bottom to top. When a new element violates the ordering, elements are popped from the stack until the invariant is restored. This "cleanup on push" mechanism efficiently solves problems that ask: "for each element, what is the nearest larger (or smaller) element to its left or right?"

The monotonic stack turns what would be O(n^2) nested-loop searches into O(n) single-pass solutions. Despite each element potentially causing pops, every element is pushed and popped at most once, giving amortized O(1) cost per element.

## How It Works

**Finding the Next Greater Element — walk-through:**

Given `nums = [2, 1, 2, 4, 3]`, find the next greater element for each position.

We use a stack that holds indices, maintaining a decreasing order of values from bottom to top. We iterate left to right:

| Step | i | nums[i] | Stack (indices) | Stack (values) | Action | Result |
|------|---|---------|-----------------|----------------|--------|--------|
| 0 | 0 | 2 | [] | [] | Push 0 | [-1,-1,-1,-1,-1] |
| 1 | 1 | 1 | [0] | [2] | 1 < 2, push 1 | [-1,-1,-1,-1,-1] |
| 2 | 2 | 2 | [0,1] | [2,1] | 2 > 1, pop 1: result[1]=2. 2 <= 2, stop. Push 2 | [-1,2,-1,-1,-1] |
| 3 | 3 | 4 | [0,2] | [2,2] | 4 > 2, pop 2: result[2]=4. 4 > 2, pop 0: result[0]=4. Push 3 | [4,2,4,-1,-1] |
| 4 | 4 | 3 | [3] | [4] | 3 < 4, push 4 | [4,2,4,-1,-1] |

Remaining in stack (indices 3, 4) have no next greater element: result[3] = -1, result[4] = -1.

Final result: `[4, 2, 4, -1, -1]`

**The invariant:** After processing each element, the stack contains indices of elements that have not yet found their next greater element, in decreasing order of their values.

## Time & Space Complexity

| Operation | Time | Space | Why |
|-----------|------|-------|-----|
| Next greater element | O(n) | O(n) | Each element pushed and popped at most once |
| Next smaller element | O(n) | O(n) | Same reasoning, opposite comparison |
| Largest rectangle in histogram | O(n) | O(n) | Each bar pushed/popped once |
| Daily temperatures | O(n) | O(n) | Same as next greater element |

**Why O(n) despite the inner while loop?** Each of the n elements is pushed onto the stack exactly once and popped at most once. The total number of pushes and pops across all iterations is at most 2n. This is an amortized analysis — individual iterations may do multiple pops, but the total work is bounded.

## When to Use

- **Next greater / smaller element:** "For each element, find the nearest element to its right (or left) that is greater (or smaller)."
- **Stock span / days until warmer:** "How many consecutive days before today had a lower price?"
- **Histogram problems:** "Find the largest rectangle that can be formed in a histogram."
- **Trapping rain water:** "How much water can be trapped between bars?" (can also use two pointers)
- **Remove K digits:** "Remove k digits to make the remaining number smallest."

**Use monotonic stack instead of brute force when:** you need the nearest greater/smaller element for ALL positions. Brute force is O(n^2); monotonic stack is O(n).

**Use a monotonic deque instead when:** you need the min/max in a sliding window of fixed size (sliding window maximum). The deque extends the concept to handle both front and back operations.

## Common Patterns & Problems

### 1. Next Greater Element I (LeetCode 496)
- **Problem:** For each element in a subset, find its next greater element in the full array.
- **Key insight:** Process the full array with a monotonic decreasing stack. When you pop an element (it found its next greater), record the mapping in a hash map. Query the map for each element in the subset.
- **Complexity:** O(n) time, O(n) space.

### 2. Daily Temperatures (LeetCode 739)
- **Problem:** For each day, find how many days until a warmer temperature. Output the number of days, not the temperature.
- **Key insight:** Maintain a decreasing stack of indices. When the current temperature is greater than the stack top's temperature, pop and compute the difference in indices: `result[popped] = i - popped`.
- **Complexity:** O(n) time, O(n) space.

### 3. Largest Rectangle in Histogram (LeetCode 84)
- **Problem:** Find the largest rectangle that can be formed under a histogram.
- **Key insight:** For each bar, we need to know how far it can extend left and right before hitting a shorter bar. Use a monotonic increasing stack. When we pop a bar (because the current bar is shorter), the popped bar's rectangle extends from the new stack top + 1 to i - 1. Width = `i - stack[-1] - 1` (or `i` if stack is empty). Area = `height[popped] * width`. Track the maximum area.
- **Complexity:** O(n) time, O(n) space.

### 4. Stock Span Problem (LeetCode 901)
- **Problem:** For each day, find the number of consecutive days (including today) where the price was less than or equal to today's price.
- **Key insight:** Maintain a decreasing stack of (price, index) pairs. When the current price is >= stack top, pop. The span is `current_index - stack_top_index` (or `current_index + 1` if stack is empty).
- **Complexity:** O(1) amortized per call, O(n) space.

### 5. Trapping Rain Water (LeetCode 42)
- **Problem:** Given elevation bars, compute how much water can be trapped.
- **Key insight (stack approach):** Use a monotonic decreasing stack. When the current bar is taller than the stack top, we can trap water in the "valley." Pop the top (the valley bottom). Water height = `min(current, new_stack_top) - popped_height`. Width = `current_index - new_stack_top_index - 1`. Accumulate area. (The two-pointer approach is simpler for this problem.)
- **Complexity:** O(n) time, O(n) space (stack). Two-pointer approach: O(n) time, O(1) space.

### 6. Remove K Digits (LeetCode 402)
- **Problem:** Remove k digits from a number to make the result as small as possible.
- **Key insight:** Use a monotonic increasing stack (we want the leftmost digits to be as small as possible). When the current digit is smaller than the stack top, pop the top (remove a digit, decrement k). After processing, if k > 0, remove from the end. Strip leading zeros.
- **Complexity:** O(n) time, O(n) space.

### 7. Maximal Rectangle (LeetCode 85)
- **Problem:** Find the largest rectangle containing only 1s in a binary matrix.
- **Key insight:** Reduce to the histogram problem. For each row, compute the "histogram heights" — how many consecutive 1s are stacked above (including the current row). Then apply the largest rectangle in histogram algorithm to each row's histogram.
- **Complexity:** O(m * n) time, O(n) space.

### 8. Sum of Subarray Minimums (LeetCode 907)
- **Problem:** For every subarray, find its minimum. Return the sum of all these minimums.
- **Key insight:** For each element, determine how many subarrays it is the minimum of. Use a monotonic increasing stack to find the nearest smaller element to the left and right. The element at index i is the minimum for `left_count * right_count` subarrays, where left_count is the distance to the previous smaller element and right_count is the distance to the next smaller-or-equal element.
- **Complexity:** O(n) time, O(n) space.

## Common Mistakes

1. **Confusing increasing vs. decreasing stack.** For next GREATER element, use a decreasing stack (so you pop when you find something greater). For next SMALLER element, use an increasing stack. Think about what triggers the pop.

2. **Storing values vs. indices.** Most problems require indices (to compute distances or to index into result arrays). Store indices on the stack and look up values via the original array.

3. **Forgetting to handle remaining stack elements.** After iterating through all elements, items left in the stack have no next greater/smaller element. Process them explicitly (set result to -1 or handle per problem requirements).

4. **Off-by-one in histogram width calculation.** When computing the width for a popped bar, the width is `i - stack[-1] - 1` (not `i - popped`), because the popped bar's rectangle extends from the previous bar in the stack to the current index, exclusive on both ends. If the stack is empty, the width is `i`.

5. **Strict vs. non-strict comparison.** "Next greater" uses strict `>` for popping. "Greater or equal" uses `>=`. The wrong comparison causes elements to remain on the stack when they should be popped (or vice versa), producing incorrect results. For problems like Sum of Subarray Minimums, using `<=` on one side and `<` on the other avoids double-counting.

6. **Not recognizing the monotonic stack pattern.** Many problems do not mention "next greater element" explicitly. If the problem asks about spans, ranges, or "nearest X in one direction," consider a monotonic stack.

## Key Takeaways

- A monotonic stack maintains sorted order by popping elements that violate the invariant. This "pop on push" mechanism matches each element with its nearest greater or smaller neighbor in O(n) total time.
- The amortized O(n) complexity comes from the fact that each element is pushed and popped at most once — the total number of operations across all iterations is at most 2n.
- Largest Rectangle in Histogram is the canonical hard monotonic stack problem. It combines the "next smaller on both sides" concept with area calculation. Once you understand it, Maximal Rectangle in a matrix is just applying it row by row.
- Always store indices on the stack (not values). You can always look up the value from the index, but you cannot recover the index from the value alone.
- When you see "for each element, find something about its neighbors in one direction," think monotonic stack.
