---
domain: dsa
topic: pattern-merge-intervals
title: "Merge Intervals"
level: intermediate
tags: [merge-intervals, overlapping, sorting]
related: [dsa/sorting-comparison, dsa/arrays]
references:
  - https://en.wikipedia.org/wiki/pattern_merge_intervals
reviewed: false
last_reviewed: null
---

# Merge Intervals

## What It Is

The merge intervals pattern deals with problems involving ranges or intervals — pairs of (start, end) values that represent spans of time, space, or any ordered dimension. The core technique is sorting intervals by their start point, then processing them sequentially to merge overlapping ones, insert new ones, or compute intersections.

This pattern appears constantly in scheduling problems, calendar applications, and any scenario where you need to reason about overlapping ranges. It transforms messy, unordered interval data into clean, non-overlapping segments.

## How It Works

**Merging overlapping intervals — step-by-step:**

Given intervals: `[[1,3], [2,6], [8,10], [15,18]]`

1. **Sort by start time:** Already sorted in this example.
2. **Initialize result with the first interval:** `result = [[1,3]]`
3. **Process `[2,6]`:** Does it overlap with the last result interval `[1,3]`? Yes, because `2 <= 3` (new start <= last end). Merge: update last interval's end to `max(3, 6) = 6`. Result: `[[1,6]]`
4. **Process `[8,10]`:** Does `8 <= 6`? No. No overlap. Add as new interval. Result: `[[1,6], [8,10]]`
5. **Process `[15,18]`:** Does `15 <= 10`? No. Add as new interval. Result: `[[1,6], [8,10], [15,18]]`

**The overlap condition:** Two intervals `[a,b]` and `[c,d]` overlap if and only if `a <= d` and `c <= b`. After sorting by start, this simplifies to checking if the new interval's start is less than or equal to the previous interval's end.

## Time & Space Complexity

| Operation | Time | Space | Why |
|-----------|------|-------|-----|
| Merge overlapping intervals | O(n log n) | O(n) | Sorting dominates; result array for output |
| Insert interval (sorted input) | O(n) | O(n) | Single pass + output array |
| Interval intersection | O(n + m) | O(n + m) | Two-pointer merge on sorted lists |
| Meeting rooms (can attend all?) | O(n log n) | O(1) | Sort + single pass check |
| Meeting rooms II (min rooms) | O(n log n) | O(n) | Sort events + sweep or heap |

**Why O(n log n)?** Sorting is the bottleneck. The merge step itself is O(n) since each interval is processed exactly once. If the intervals are already sorted, the merge is O(n).

## When to Use

- **Overlapping ranges:** "Merge all overlapping intervals into non-overlapping ones."
- **Scheduling conflicts:** "Can a person attend all meetings?" or "What is the minimum number of rooms needed?"
- **Range coverage:** "What total length is covered by these intervals?" or "What gaps exist?"
- **Inserting into sorted intervals:** "Insert a new interval and merge if necessary."
- **Free time / busy time:** "Given everyone's schedules, find common free time."

**Use interval trees instead when:** you need to efficiently query "which intervals contain point X" or "which intervals overlap with interval Y" for dynamic data with insertions and deletions. Interval trees give O(log n + k) query time.

**Use sweep line instead when:** you need to track the number of overlapping intervals at each point, or the problem is better modeled as events (start/end) happening on a timeline.

## Common Patterns & Problems

### 1. Merge Intervals (LeetCode 56)
- **Problem:** Given a collection of intervals, merge all overlapping intervals.
- **Key insight:** Sort by start. Iterate through intervals: if current overlaps with the last in result (current.start <= last.end), merge by updating last.end = max(last.end, current.end). Otherwise, add as new interval.
- **Complexity:** O(n log n) time, O(n) space.

### 2. Insert Interval (LeetCode 57)
- **Problem:** Given sorted non-overlapping intervals, insert a new interval and merge if necessary.
- **Key insight:** Three phases — (1) add all intervals that end before the new one starts, (2) merge all overlapping intervals with the new one, (3) add all intervals that start after the new one ends. No sorting needed since input is already sorted.
- **Complexity:** O(n) time, O(n) space.

### 3. Meeting Rooms (LeetCode 252)
- **Problem:** Given meeting time intervals, determine if a person can attend all meetings (no overlaps).
- **Key insight:** Sort by start time. If any interval's start is less than the previous interval's end, there is a conflict.
- **Complexity:** O(n log n) time, O(1) space.

### 4. Meeting Rooms II (LeetCode 253)
- **Problem:** Find the minimum number of conference rooms required to hold all meetings.
- **Key insight:** Use the sweep line / event-based approach. Create events for each start (+1) and end (-1). Sort events by time (break ties by processing ends before starts). Sweep through events, tracking the running count. The maximum count is the answer. Alternative: sort by start, use a min-heap of end times. For each meeting, if the earliest ending room is free (heap top <= current start), reuse it (pop and push new end). Otherwise, allocate a new room (push new end). Heap size is the answer.
- **Complexity:** O(n log n) time, O(n) space.

### 5. Non-overlapping Intervals (LeetCode 435)
- **Problem:** Find the minimum number of intervals to remove to make the rest non-overlapping.
- **Key insight:** This is equivalent to finding the maximum number of non-overlapping intervals (activity selection problem). Sort by end time. Greedily pick the interval that ends earliest and does not overlap with the last picked. The answer is `n - max_non_overlapping`.
- **Complexity:** O(n log n) time, O(1) space.

### 6. Interval List Intersections (LeetCode 986)
- **Problem:** Given two sorted lists of non-overlapping intervals, find their intersection.
- **Key insight:** Use two pointers, one for each list. At each step, compute the overlap: `start = max(a.start, b.start)`, `end = min(a.end, b.end)`. If `start <= end`, add `[start, end]` to the result. Advance the pointer for the interval with the smaller end.
- **Complexity:** O(n + m) time, O(n + m) space for output.

### 7. Employee Free Time (LeetCode 759)
- **Problem:** Given multiple employees' busy schedules (sorted intervals per employee), find all common free time intervals.
- **Key insight:** Merge all intervals across all employees into a single sorted list, then merge overlapping intervals. The gaps between merged intervals are the free times. Alternatively, use a min-heap to process intervals in order from all employees simultaneously.
- **Complexity:** O(n log n) time where n is total number of intervals.

### 8. My Calendar (LeetCode 729, 731, 732)
- **Problem:** Implement a calendar that books events and detects double/triple bookings.
- **Key insight:** For single bookings: maintain a sorted list of intervals, check for overlap before inserting. For counting bookings at each point: use a sweep line (sorted map of events). The `729` variant uses simple overlap checking, `731` tracks double bookings, `732` uses a TreeMap-based sweep line.
- **Complexity:** O(n) per booking for naive, O(log n) with balanced BST / TreeMap.

## Common Mistakes

1. **Forgetting to sort.** The merge algorithm requires sorted input. If the input is unsorted, the algorithm produces incorrect results silently — no crash, just wrong answers.

2. **Sorting by end time when you should sort by start time (or vice versa).** Merge intervals uses start-time sort. Activity selection (maximum non-overlapping) uses end-time sort. Using the wrong sort order leads to suboptimal or incorrect results.

3. **Not handling the "contained" case.** Interval `[1, 10]` fully contains `[2, 5]`. The merge logic must use `max(last.end, current.end)`, not just `current.end`. Without `max`, the merged interval would shrink from `[1,10]` to `[1,5]`.

4. **Off-by-one with boundary equality.** Are `[1,3]` and `[3,5]` overlapping? It depends on the problem. Some problems treat shared endpoints as overlapping (closed intervals), others do not (open endpoints or "end" meaning the moment the meeting finishes). Read the problem statement carefully.

5. **Mutating input during processing.** When merging, either build a new result list or be very careful about in-place modification. Modifying the input array while iterating can introduce subtle bugs.

6. **Using merge when sweep line is more appropriate.** Merge intervals tells you the final merged set. If you need to know "how many intervals overlap at each point" (like Meeting Rooms II), a sweep line or event-based approach is more natural.

## Key Takeaways

- Sort by start time, then process sequentially — this is the foundation of nearly all interval problems. The O(n log n) sort dominates the overall complexity.
- The overlap condition after sorting simplifies to `current.start <= last.end`. The merge operation is `last.end = max(last.end, current.end)`.
- Meeting Rooms II and similar "how many overlap at once" problems are best solved with the sweep line technique: create start/end events, sort them, and sweep.
- Activity selection (maximum non-overlapping intervals) requires sorting by end time and greedy selection — the interval that finishes earliest leaves the most room for others.
- Many real-world problems (scheduling, resource allocation, timeline analysis) reduce to interval operations. Recognize the interval structure in the problem, and the solution pattern follows.
