---
domain: dsa
topic: two-pointers
title: "Two Pointers Technique"
level: intermediate
tags: [two-pointers, sorted-array, converging]
related: [dsa/arrays, dsa/binary-search, dsa/sliding-window]
references:
  - https://en.wikipedia.org/wiki/two_pointers
reviewed: false
last_reviewed: null
---

# Two Pointers Technique

## What It Is
The two pointers technique uses two indices (pointers) that move through a data structure — typically an array or string — to solve problems in linear time that would otherwise require nested loops (O(n^2)). The pointers move toward each other, away from each other, or in the same direction based on the problem structure.

There are three main variants:
1. **Opposite direction**: Pointers start at the two ends and move inward
2. **Same direction (fast-slow)**: Both pointers start at the beginning but move at different speeds
3. **Two sequences**: One pointer per sequence, advancing based on comparisons

The technique works because the movement rules guarantee that each pointer traverses the array at most once, giving O(n) total work.

## How It Works

### Opposite Direction: Two Sum on Sorted Array
Given a sorted array, find two numbers that add up to a target.

```
Array: [1, 3, 5, 7, 9, 11]  Target: 12
left = 0, right = 5

Step 1: arr[0] + arr[5] = 1 + 11 = 12 → Found!
```

If the sum is too large, move right pointer left (decrease the sum). If too small, move left pointer right (increase the sum). This works because the array is sorted — moving left increases the smaller value, moving right decreases the larger value.

```
Array: [1, 3, 5, 7, 9, 11]  Target: 14
left = 0, right = 5

Step 1: 1 + 11 = 12 < 14 → left++
Step 2: 3 + 11 = 14 → Found! (indices 1, 5)
```

### Same Direction (Fast-Slow): Linked List Cycle Detection
Two pointers start at the head. Slow moves one step; fast moves two steps. If a cycle exists, fast will eventually meet slow inside the cycle. If fast reaches null, there is no cycle.

```
List: 1 → 2 → 3 → 4 → 5 → 3 (cycle back to node 3)

Step 1: slow=1, fast=1
Step 2: slow=2, fast=3
Step 3: slow=3, fast=5
Step 4: slow=4, fast=4 → Meet! Cycle detected.
```

Why does this work? Fast gains one node on slow per step. If the cycle has length C, fast catches slow within C steps after slow enters the cycle.

### Same Direction: Remove Duplicates from Sorted Array
Use a slow pointer to track the position of the next unique element, and a fast pointer to scan through the array.

```
Array: [1, 1, 2, 2, 3]
slow = 0, fast = 1

fast=1: arr[1]=1 == arr[0]=1 → skip
fast=2: arr[2]=2 != arr[0]=1 → slow=1, arr[1]=2
fast=3: arr[3]=2 == arr[1]=2 → skip
fast=4: arr[4]=3 != arr[1]=2 → slow=2, arr[2]=3

Result: [1, 2, 3, _, _], length = 3
```

## Time & Space Complexity

| Pattern | Time | Space | Why |
|---------|------|-------|-----|
| Opposite direction (two sum) | O(n) | O(1) | Each pointer moves at most n times total |
| Fast-slow (cycle detection) | O(n) | O(1) | Fast traverses at most 2n nodes |
| Remove duplicates | O(n) | O(1) | Fast scans each element once |
| Three sum | O(n^2) | O(1) | For each element, run two-pointer on remainder |
| Merge two sorted arrays | O(n + m) | O(n + m) | Each pointer advances through its array once |

The key insight: two pointers achieves O(n) because the pointers collectively visit each element a constant number of times. No element is revisited, so the total work is linear.

## When to Use

- **Sorted arrays**: Two Sum, Three Sum, container with most water, trapping rain water. The sorted order lets you reason about which direction to move.
- **In-place array manipulation**: Remove duplicates, remove element, move zeros. The slow pointer marks the write position; the fast pointer scans.
- **Linked list problems**: Cycle detection, finding the middle node, detecting intersection of two lists, removing the nth node from the end.
- **Palindrome checking**: Compare characters from both ends moving inward.
- **Partitioning**: Dutch National Flag (sort colors), separate even/odd, partition around pivot.

**Use hash maps instead when:**
- The array is unsorted and sorting would lose information (e.g., original indices matter for Two Sum)
- You need O(1) lookup rather than O(n) scanning

**Relationship with sliding window:**
The sliding window technique is a special case of same-direction two pointers where the two pointers define the boundaries of a contiguous subarray. See the sliding window document for details.

## Common Patterns & Problems

### Pattern 1: Two Sum Variants
**Two Sum II (sorted array)**: Opposite-direction pointers. O(n).
**Three Sum**: Fix one element, two-pointer on the rest. O(n^2). Skip duplicates by checking `nums[i] == nums[i-1]`.
**Three Sum Closest**: Same as Three Sum but track the closest sum to target. O(n^2).
**Four Sum**: Fix two elements, two-pointer on the rest. O(n^3). Can also use hash map for O(n^2).

### Pattern 2: Container With Most Water
Given heights at positions, find two lines forming a container that holds the most water. Start with widest container (left=0, right=n-1). Move the pointer with the shorter height inward — keeping the shorter line can only reduce or maintain the area, never increase it.
- Key insight: Width decreases as pointers move in, so we need taller lines to compensate.
- Complexity: O(n)

### Pattern 3: Trapping Rain Water
Calculate how much water is trapped between bars. Use two pointers with `left_max` and `right_max` tracking the maximum height seen from each side. Water at position i is `min(left_max, right_max) - height[i]`. Move the pointer on the side with the smaller max.
- Key insight: Water trapped at any position depends on the minimum of the two maximum heights.
- Complexity: O(n) time, O(1) space

### Pattern 4: Linked List Middle and Nth from End
**Find middle**: Slow moves 1, fast moves 2. When fast reaches the end, slow is at the middle.
**Nth from end**: Start fast n steps ahead of slow. Move both at the same speed. When fast reaches the end, slow is at the nth node from the end.
**Detect cycle start**: After fast and slow meet, reset one to head. Move both at speed 1. They meet at the cycle start. This works due to the mathematical relationship between the distances traveled.

### Pattern 5: Merge Operations
**Merge sorted arrays**: One pointer per array, always advance the pointer with the smaller current element. O(n + m).
**Intersection of sorted arrays**: Advance the pointer with the smaller value; if equal, record and advance both. O(n + m).
**Is Subsequence**: One pointer on the subsequence, one on the main string. Advance the main pointer always; advance the subsequence pointer only on a match. O(n).

### Pattern 6: Palindrome Checking
**Valid Palindrome**: Left and right pointers moving inward, skip non-alphanumeric characters. O(n).
**Palindrome Linked List**: Find the middle (fast-slow), reverse the second half, compare with the first half. O(n) time, O(1) space.

### Pattern 7: Sort Colors (Dutch National Flag)
Three-way partition using three pointers: `lo`, `mid`, `hi`. Elements before lo are 0s, between lo and mid are 1s, after hi are 2s. Process elements at mid: swap with lo for 0, leave for 1, swap with hi for 2.
- Complexity: O(n) time, O(1) space

## Common Mistakes

1. **Using two pointers on unsorted arrays for sum problems**: Opposite-direction two pointers for sum problems requires a sorted array. On unsorted arrays, use a hash map.

2. **Not handling duplicates in Three Sum**: Failing to skip duplicate values leads to duplicate triplets in the result. After finding a valid triplet, advance both pointers past all duplicate values.

3. **Infinite loop in fast-slow pointer**: If you forget to check `fast.next` before accessing `fast.next.next`, you get a null pointer exception. Always check: `while fast and fast.next`.

4. **Off-by-one in nth from end**: If you want to remove the nth node from the end, you need a pointer at the (n+1)th node from the end to adjust the `next` pointer. Use a dummy head node to handle the edge case of removing the first node.

5. **Moving the wrong pointer**: In container/water problems, always move the pointer with the smaller height. Moving the larger one can never increase the area, so you'd miss the optimal answer.

6. **Confusing same-direction with sliding window**: Same-direction two pointers and sliding window overlap, but sliding window specifically maintains a window with a constraint. Not all same-direction problems are windows (e.g., remove duplicates isn't a window problem).

## Key Takeaways

- Two pointers reduces O(n^2) brute force to O(n) by exploiting structure (sorted order, direction of improvement, or speed differential).
- **Opposite direction** works on sorted data for sum/comparison problems. **Same direction** works for in-place modifications and linked list traversal.
- The fast-slow pointer technique is the standard approach for cycle detection, finding midpoints, and linked list structural problems.
- Three Sum is the canonical "sort + two pointers" interview problem — understand it deeply, as Four Sum and many variants build on it.
- When in doubt about whether to use two pointers or a hash map, ask: "Is the array sorted or can I sort it without losing needed information?" If yes, two pointers. If no, hash map.
