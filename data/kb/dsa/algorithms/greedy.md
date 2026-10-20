---
domain: dsa
topic: greedy
title: "Greedy Algorithms"
level: intermediate
tags: [greedy, greedy-choice, activity-selection, huffman]
related: [dsa/dynamic-programming-intro, dsa/graph-mst, dsa/graph-shortest-path]
references:
  - https://en.wikipedia.org/wiki/greedy
reviewed: false
last_reviewed: null
---

# Greedy Algorithms

## What It Is
A greedy algorithm builds a solution piece by piece, always choosing the option that looks best at the current moment — the locally optimal choice — without reconsidering previous decisions. The hope (and requirement) is that a sequence of locally optimal choices leads to a globally optimal solution.

For greedy to be correct, the problem must have two properties:
1. **Greedy choice property**: A globally optimal solution can be arrived at by making locally optimal choices. There exists an optimal solution that includes the greedy choice.
2. **Optimal substructure**: After making the greedy choice, the remaining problem is a smaller instance of the same problem, and its optimal solution combined with the greedy choice gives the overall optimum.

The greedy approach is simpler and faster than dynamic programming (usually O(n log n) vs. O(n^2) or worse), but it only works when the greedy choice property holds — and proving that it holds is often the hard part.

## How It Works

### Activity Selection (Interval Scheduling Maximization)
Given n activities with start and end times, select the maximum number of non-overlapping activities.

```
Activities: [(1,4), (3,5), (0,6), (5,7), (3,9), (5,9), (6,10), (8,11), (8,12), (2,14), (12,16)]
Sort by end time: [(1,4), (3,5), (0,6), (5,7), (3,9), (5,9), (6,10), (8,11), (8,12), (2,14), (12,16)]

Step 1: Select (1,4). Last end = 4.
Step 2: (3,5) starts at 3 < 4, skip.
Step 3: (0,6) starts at 0 < 4, skip.
Step 4: (5,7) starts at 5 >= 4, select. Last end = 7.
Step 5: (3,9) starts at 3 < 7, skip.
Step 6: (5,9) starts at 5 < 7, skip.
Step 7: (6,10) starts at 6 < 7, skip.
Step 8: (8,11) starts at 8 >= 7, select. Last end = 11.
Step 9: (8,12) starts at 8 < 11, skip.
Step 10: (2,14) starts at 2 < 11, skip.
Step 11: (12,16) starts at 12 >= 11, select. Last end = 16.

Result: 4 activities selected.
```

**Why greedy works here**: By always picking the activity that ends earliest, we leave as much room as possible for future activities. Any optimal solution that doesn't include the earliest-ending activity can be modified to include it without reducing the count (exchange argument).

### The Exchange Argument
The standard technique for proving greedy correctness:
1. Assume an optimal solution O that doesn't make the greedy choice.
2. Show you can "exchange" the non-greedy choice for the greedy choice without worsening the solution.
3. This means there exists an optimal solution that includes the greedy choice.
4. After making the greedy choice, apply induction on the remaining subproblem.

## Time & Space Complexity

| Problem | Sorting Step | Greedy Step | Total | Space |
|---------|-------------|-------------|-------|-------|
| Activity Selection | O(n log n) | O(n) | O(n log n) | O(1) |
| Interval Scheduling | O(n log n) | O(n) | O(n log n) | O(1) |
| Huffman Coding | N/A | O(n log n) | O(n log n) | O(n) |
| Fractional Knapsack | O(n log n) | O(n) | O(n log n) | O(1) |
| Job Scheduling | O(n log n) | O(n) | O(n log n) | O(n) |
| Minimum Platforms | O(n log n) | O(n) | O(n log n) | O(n) |

Most greedy algorithms are dominated by the sorting step. The greedy selection itself is typically O(n). Some greedy algorithms use priority queues, adding a log factor.

## When to Use

**Greedy works for:**
- Interval scheduling (maximize non-overlapping activities)
- Interval partitioning (minimum rooms/resources needed)
- Fractional knapsack (items can be split)
- Huffman coding (optimal prefix codes)
- Minimum spanning trees (Kruskal's, Prim's)
- Shortest paths in non-negative weighted graphs (Dijkstra's)
- Task scheduling with deadlines to minimize lateness

**Greedy DOES NOT work for:**
- 0/1 Knapsack — cannot split items; must use DP. Counterexample: items (weight=10, value=60), (weight=20, value=100), (weight=30, value=120), capacity=50. Greedy by value/weight picks items 1+2 (value=160), but optimal is items 2+3 (value=220).
- Coin change with arbitrary denominations — greedy picks the largest coin first, but coins [1, 3, 4] with target 6: greedy gives 4+1+1=3 coins, optimal is 3+3=2 coins.
- Longest increasing subsequence — local choices don't guarantee global optimality.
- General graph shortest paths with negative weights — Dijkstra's greedy approach fails.

**Quick test**: Can you construct a counterexample where the greedy choice leads to a suboptimal result? If yes, use DP. If you can't find one, greedy might work — but prove it with the exchange argument.

## Common Patterns & Problems

### Pattern 1: Interval Scheduling
**Maximum non-overlapping intervals**: Sort by end time, greedily select earliest-ending non-conflicting interval. O(n log n).

**Minimum number of meeting rooms**: Sort events by time. Use a min-heap of end times. For each meeting, if its start >= heap top, reuse that room (pop and push new end). Otherwise, allocate a new room (push). The heap size at the end is the answer. O(n log n).

**Merge Overlapping Intervals**: Sort by start time. If the current interval overlaps with the previous, merge them (extend end time). Otherwise, start a new group. O(n log n). Not strictly optimization-greedy, but uses the greedy pattern of processing in sorted order.

**Non-overlapping Intervals (minimum removals)**: Sort by end time. Count non-overlapping intervals (same as activity selection). Answer = n - count. O(n log n).

### Pattern 2: Huffman Coding
Build an optimal prefix-free binary code for characters based on their frequencies. Characters with higher frequencies get shorter codes.

Algorithm:
1. Create a min-heap of all characters with their frequencies.
2. While the heap has more than one node: extract two minimum-frequency nodes, create a new internal node with frequency = sum, insert it back.
3. The resulting tree defines the codes: left = 0, right = 1.

**Why greedy works**: Combining the two least frequent characters first minimizes the total weighted path length. The exchange argument shows that if an optimal tree had a different structure, we could swap nodes to match the greedy tree without increasing cost.

O(n log n) time, O(n) space.

### Pattern 3: Fractional Knapsack
Items can be split. Sort by value-to-weight ratio (value/weight) in decreasing order. Greedily take as much as possible of each item.

```
Items: [(weight=10, value=60), (weight=20, value=100), (weight=30, value=120)]
Ratios: [6.0, 5.0, 4.0]
Capacity: 50

Take all of item 1 (10 units, value 60), remaining capacity 40.
Take all of item 2 (20 units, value 100), remaining capacity 20.
Take 20/30 of item 3 (20 units, value 80).
Total: 240.
```

O(n log n). This does NOT work for 0/1 knapsack.

### Pattern 4: Task Scheduling
**Minimize maximum lateness**: Given tasks with processing times and deadlines, schedule to minimize the maximum lateness. Sort by deadline (earliest deadline first). Process tasks in that order.
- Key insight: Swapping two tasks where the later-deadline task comes first always reduces or maintains maximum lateness (exchange argument).
- O(n log n)

**Job sequencing with deadlines and profits**: Each job has a deadline and profit. Maximize profit by scheduling at most one job per time slot. Sort by profit (descending). For each job, assign it to the latest available slot before its deadline.
- O(n^2) naive, O(n log n) with union-find for slot assignment.

### Pattern 5: Greedy on Sorted/Ordered Data
**Assign Cookies**: Sort children's greed factors and cookie sizes. Give each child the smallest cookie that satisfies them. Two pointers, O(n log n).

**Boats to Save People**: Sort weights. Pair the lightest and heaviest person if they fit; otherwise, the heaviest goes alone. Two pointers from both ends. O(n log n).

**Gas Station (Circular Route)**: Track cumulative fuel surplus. The starting station is where the cumulative surplus is at its minimum. If total fuel >= total cost, a solution exists. O(n).

### Pattern 6: Jump Game Variants
**Jump Game I**: Can you reach the last index? Track the farthest reachable index. If current index exceeds farthest, return false. O(n).

**Jump Game II**: Minimum jumps to reach the end. Use BFS-like levels: track the farthest reach from the current "level" of jumps. O(n).

## Common Mistakes

1. **Assuming greedy works without proof**: The most dangerous mistake. Many problems look greedy but aren't. Always try to find a counterexample or prove correctness via exchange argument.

2. **Wrong sorting criterion**: In interval problems, sorting by start time vs. end time vs. duration leads to completely different results. Activity selection requires sorting by end time, not start time or duration.

3. **Confusing fractional and 0/1 knapsack**: Greedy by value/weight ratio works only when items can be split. With indivisible items, it can fail catastrophically.

4. **Greedy for coin change with non-standard denominations**: US coins (1, 5, 10, 25) happen to work with greedy, but arbitrary denominations do not. This is a common source of wrong solutions.

5. **Not handling ties properly**: When two choices are equally good by the greedy criterion, the tie-breaking rule can matter. In interval scheduling, ties in end time are harmless, but in other problems, incorrect tie-breaking can break correctness.

6. **Applying greedy to problems requiring future information**: Greedy commits to decisions without looking ahead. If the optimal choice at step i depends on what happens at step i+5, greedy cannot see it. That is the domain of DP.

## Key Takeaways

- Greedy algorithms make the locally optimal choice at each step. They are simpler and faster than DP but only correct when the greedy choice property holds.
- **Interval scheduling** (sort by end time, pick earliest-ending) is the canonical greedy problem. Understand it thoroughly — many problems reduce to interval scheduling variants.
- **Proving correctness** via the exchange argument is essential. If you can't prove it, be suspicious.
- Greedy typically runs in O(n log n) dominated by sorting, vs. O(n^2) or O(n*W) for DP alternatives.
- When greedy fails, DP is usually the answer. The quickest way to disprove greedy is to find a small counterexample where the greedy choice leads to a suboptimal solution.
