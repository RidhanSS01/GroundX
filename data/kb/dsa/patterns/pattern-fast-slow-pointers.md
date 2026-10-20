---
domain: dsa
topic: pattern-fast-slow-pointers
title: "Fast and Slow Pointers (Floyd's Tortoise and Hare)"
level: intermediate
tags: [fast-slow, cycle-detection, floyd, tortoise-hare]
related: [dsa/linked-lists, dsa/two-pointers]
references:
  - https://en.wikipedia.org/wiki/pattern_fast_slow_pointers
reviewed: false
last_reviewed: null
---

# Fast and Slow Pointers (Floyd's Tortoise and Hare)

## What It Is

The fast and slow pointer technique uses two pointers that traverse a sequence at different speeds. The slow pointer moves one step at a time; the fast pointer moves two steps at a time. This asymmetry in speed creates a mathematical relationship that can detect cycles, find midpoints, and identify structural properties of linked lists and sequences — all in O(1) extra space.

The technique is sometimes called Floyd's cycle detection algorithm (when used for cycle detection) or the tortoise and hare algorithm. It is the foundation for solving an entire family of linked list problems without extra memory.

## How It Works

**Cycle detection — the core mechanism:**

Imagine two runners on a circular track. The fast runner (2 steps/turn) will eventually "lap" the slow runner (1 step/turn). This is because with each turn, the gap between them changes by exactly 1 step. If the track has a cycle, they must meet.

Walk-through with a linked list: `1 -> 2 -> 3 -> 4 -> 5 -> 3` (node 5 points back to node 3):

| Step | Slow | Fast |
|------|------|------|
| 0 | 1 | 1 |
| 1 | 2 | 3 |
| 2 | 3 | 5 |
| 3 | 4 | 3 |
| 4 | 5 | 5 |

They meet at node 5. A cycle exists.

**Finding the cycle start (Floyd's phase 2):**

After the two pointers meet inside the cycle, reset one pointer to the head. Now move both pointers one step at a time. The node where they meet again is the start of the cycle.

Why this works: Let the distance from head to cycle start be `a`, and the distance from cycle start to the meeting point be `b`, and the remaining cycle length be `c` (so cycle length = b + c). When they first meet: slow traveled `a + b` steps, fast traveled `2(a + b)` steps. The fast pointer also traveled some full cycles: `a + b + n(b + c) = 2(a + b)`. Simplifying: `a = n(b + c) - b = (n-1)(b+c) + c`. This means if you walk `a` steps from the meeting point, you land on the cycle start — which is the same distance as walking from the head.

**Finding the middle of a linked list:**

When the fast pointer reaches the end, the slow pointer is at the middle. For even-length lists, this gives you the second of the two middle nodes (or the first, depending on the exact loop condition).

## Time & Space Complexity

| Operation | Time | Space | Why |
|-----------|------|-------|-----|
| Cycle detection | O(n) | O(1) | Fast pointer traverses at most 2n nodes |
| Find cycle start | O(n) | O(1) | Phase 2 travels at most n nodes |
| Find middle of list | O(n) | O(1) | Fast pointer reaches end in n/2 steps |
| Happy number check | O(log n) | O(1) | Sequence has bounded cycle length |

**Why O(n) for cycle detection?** If there is no cycle, the fast pointer reaches the end in n/2 steps. If there is a cycle, once the slow pointer enters the cycle, the fast pointer catches up at a rate of 1 node per step, so they meet within one full cycle length — which is at most n.

## When to Use

- **Cycle detection in linked lists:** "Does this linked list have a cycle?" — the definitive O(1)-space solution.
- **Finding the start of a cycle:** "Where does the cycle begin?" — Floyd's full algorithm.
- **Finding the middle node:** "Return the middle of a linked list." — fast/slow is cleaner and faster than counting length then traversing again.
- **Detecting cycles in sequences defined by a function:** "Given f(x), does the sequence x, f(x), f(f(x)), ... eventually cycle?" — this works on any iterable sequence, not just linked lists.
- **Palindrome linked list check:** Find middle with fast/slow, reverse second half, compare.

**Use a hash set instead when:** you need to detect a cycle AND you have extra space available AND you want simpler code. A hash set approach stores visited nodes and checks for revisits — O(n) space but trivially simple.

**Use fast/slow instead of hash set when:** O(1) space is required, or when the "sequence" is implicit (like the happy number problem where there is no actual linked list to store nodes from).

## Common Patterns & Problems

### 1. Linked List Cycle Detection (LeetCode 141)
- **Problem:** Determine if a linked list has a cycle.
- **Key insight:** Move slow pointer by 1, fast pointer by 2. If they meet, there is a cycle. If fast reaches null, there is no cycle.
- **Complexity:** O(n) time, O(1) space.

### 2. Linked List Cycle II — Find Cycle Start (LeetCode 142)
- **Problem:** Return the node where the cycle begins, or null if no cycle.
- **Key insight:** After detecting the cycle (phase 1), reset one pointer to head and advance both by 1. They meet at the cycle start (phase 2). This is Floyd's complete algorithm.
- **Complexity:** O(n) time, O(1) space.

### 3. Middle of the Linked List (LeetCode 876)
- **Problem:** Return the middle node of a linked list. For even-length lists, return the second middle.
- **Key insight:** When fast reaches the end (null or last node), slow is at the middle. Loop condition: `while fast and fast.next`.
- **Complexity:** O(n) time, O(1) space.

### 4. Happy Number (LeetCode 202)
- **Problem:** A number is happy if repeatedly replacing it with the sum of squares of its digits eventually reaches 1. Determine if a number is happy.
- **Key insight:** The sequence of digit-square-sums either reaches 1 or enters a cycle. Use fast/slow on the implicit sequence: slow = one application of the function, fast = two applications. If they meet at 1, it is happy. If they meet elsewhere, it is not.
- **Complexity:** O(log n) time, O(1) space.

### 5. Find the Duplicate Number (LeetCode 287)
- **Problem:** Given an array of n+1 integers where each integer is in [1, n], find the duplicate (one number appears at least twice).
- **Key insight:** Treat the array as a linked list where `nums[i]` is the "next" pointer from node i. A duplicate value means two nodes point to the same next node — creating a cycle. The duplicate number is the start of the cycle. Apply Floyd's algorithm.
- **Complexity:** O(n) time, O(1) space. This is remarkable because binary search on this problem is O(n log n) and sorting is O(n log n) with O(1) space.

### 6. Palindrome Linked List (LeetCode 234)
- **Problem:** Check if a singly linked list is a palindrome.
- **Key insight:** Use fast/slow to find the middle. Reverse the second half in-place. Compare the first half with the reversed second half. Optionally restore the list.
- **Complexity:** O(n) time, O(1) space.

### 7. Linked List Intersection (LeetCode 160)
- **Problem:** Find the node where two singly linked lists intersect.
- **Key insight:** While not strictly fast/slow, this uses a two-pointer technique: pointer A traverses list A then list B, pointer B traverses list B then list A. They meet at the intersection node (or both reach null if no intersection). The total distance each travels is the same: `lenA + lenB`.
- **Complexity:** O(n + m) time, O(1) space.

### 8. Reorder List (LeetCode 143)
- **Problem:** Reorder a linked list from `L0 -> L1 -> ... -> Ln` to `L0 -> Ln -> L1 -> Ln-1 -> ...`.
- **Key insight:** Three steps — (1) find middle with fast/slow, (2) reverse second half, (3) merge the two halves by interleaving. A classic combination of linked list techniques.
- **Complexity:** O(n) time, O(1) space.

## Common Mistakes

1. **Null pointer exceptions with the fast pointer.** Always check both `fast` and `fast.next` before advancing: `while fast is not None and fast.next is not None`. Checking only `fast` causes a crash on `fast.next.next` for odd-length lists.

2. **Wrong middle for even-length lists.** Depending on your loop condition, you get either the first or second middle node. `while fast and fast.next` gives the second middle (node 3 in [1,2,3,4]). `while fast.next and fast.next.next` gives the first middle (node 2 in [1,2,3,4]). Know which one your problem needs.

3. **Forgetting phase 2 of Floyd's algorithm.** Detecting a cycle (phase 1) does not tell you where the cycle starts. You need to reset one pointer to the head and walk both at speed 1.

4. **Applying fast/slow to doubly linked lists for cycle detection.** It works, but a doubly linked list cycle is typically detected by other means. Fast/slow is most valuable for singly linked lists where you cannot traverse backward.

5. **Not recognizing the implicit linked list in array problems.** LeetCode 287 (find duplicate) is disguised as an array problem but is actually a cycle detection problem. The mapping from index to value creates a functional graph.

6. **Modifying the list without restoring it.** Problems like palindrome check require reversing half the list. If the problem or interviewer expects the list to remain intact, you must reverse it back after checking.

## Key Takeaways

- Fast/slow pointers detect cycles in O(n) time and O(1) space — no hash set needed. The speed difference guarantees they meet within the cycle.
- Floyd's full algorithm (two phases) finds both the existence and the exact start of a cycle. Phase 2 uses the mathematical relationship between distances to pinpoint the cycle entry.
- The "find the middle" technique is a building block for many linked list problems: palindrome check, merge sort on lists, and list reordering.
- The pattern extends beyond actual linked lists to any sequence defined by repeated function application — the key insight is that indices or function outputs can form an implicit graph.
- When you see a linked list problem requiring O(1) space, fast/slow pointers should be your first thought.
