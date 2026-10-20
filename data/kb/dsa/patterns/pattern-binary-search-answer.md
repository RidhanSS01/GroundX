---
domain: dsa
topic: pattern-binary-search-answer
title: "Binary Search on the Answer"
level: intermediate
tags: [binary-search, search-space, monotonic, answer-search]
related: [dsa/binary-search, dsa/sorting-comparison]
references:
  - https://en.wikipedia.org/wiki/pattern_binary_search_answer
reviewed: false
last_reviewed: null
---

# Binary Search on the Answer

## What It Is

Binary search on the answer (also called "binary search on the result" or "parametric search") is a technique where instead of searching for an element in a sorted array, you binary search over the range of possible answer values. For each candidate answer, you check whether it is feasible using a helper function. This divides the answer space in half each iteration, converging on the optimal answer in O(log(range)) iterations.

The key insight: many optimization problems have a monotonic feasibility property. If an answer of X is feasible, then all answers >= X (or <= X) are also feasible (or infeasible). This monotonicity is what makes binary search applicable — you are searching for the boundary between feasible and infeasible in the answer space.

## How It Works

**Walk-through — Koko Eating Bananas (LeetCode 875):**

Koko has piles of bananas `[3, 6, 7, 11]` and `h = 8` hours. Find the minimum eating speed (bananas/hour) so she finishes all piles in time.

1. **Identify the answer range:** Minimum speed = 1, maximum speed = max(piles) = 11.
2. **Binary search on speed:**
   - `lo = 1, hi = 11, mid = 6`
   - Can Koko finish at speed 6? Hours needed: ceil(3/6) + ceil(6/6) + ceil(7/6) + ceil(11/6) = 1 + 1 + 2 + 2 = 6 <= 8. Yes, feasible. Try slower: `hi = 6`.
   - `lo = 1, hi = 6, mid = 3`
   - Speed 3: ceil(3/3) + ceil(6/3) + ceil(7/3) + ceil(11/3) = 1 + 2 + 3 + 4 = 10 > 8. Not feasible. Try faster: `lo = 4`.
   - `lo = 4, hi = 6, mid = 5`
   - Speed 5: ceil(3/5) + ceil(6/5) + ceil(7/5) + ceil(11/5) = 1 + 2 + 2 + 3 = 8 <= 8. Feasible. `hi = 5`.
   - `lo = 4, hi = 5, mid = 4`
   - Speed 4: ceil(3/4) + ceil(6/4) + ceil(7/4) + ceil(11/4) = 1 + 2 + 2 + 3 = 8 <= 8. Feasible. `hi = 4`.
   - `lo = 4, hi = 4`. Converged. Answer = 4.

**The pattern:**
1. Define the range of possible answers: `[lo, hi]`.
2. Define a feasibility function `canAchieve(mid)` that returns true/false.
3. Binary search: if feasible, try to improve (move toward the optimum). If not feasible, move toward feasibility.
4. When the loop ends, `lo` (or `hi`, depending on implementation) is the answer.

## Time & Space Complexity

| Component | Complexity | Why |
|-----------|-----------|-----|
| Binary search iterations | O(log(hi - lo)) | Halves the range each time |
| Feasibility check | O(n) typically | Scan the input to verify |
| Total | O(n * log(range)) | Feasibility check at each iteration |
| Space | O(1) typically | No extra data structures needed |

**Example calculations:**
- Koko Eating Bananas: O(n * log(max_pile)). For n = 10^4, max_pile = 10^9: about 10^4 * 30 = 3 * 10^5 operations.
- Capacity to Ship: O(n * log(sum - max)). Similar magnitude.
- Split Array Largest Sum: O(n * log(sum)). Same pattern.

The beauty of this technique is that `log(range)` is at most 30-40 iterations even for enormous ranges (up to 10^9 or 10^18), so the total complexity is dominated by the feasibility check.

## When to Use

**Recognition signals — the problem asks you to:**
- **Minimize the maximum:** "What is the smallest possible maximum value?"
- **Maximize the minimum:** "What is the largest possible minimum value?"
- **Find the minimum/maximum value that satisfies a constraint.**
- **The answer is a number in a bounded range, and checking feasibility is cheaper than directly computing the optimum.**

**The feasibility must be monotonic:** There exists a threshold where all values on one side are feasible and all values on the other side are not. Without this monotonicity, binary search cannot converge correctly.

**Use binary search on the answer instead of:**
- Brute force trying every possible answer (O(range * n) vs O(n * log(range)))
- Dynamic programming, when the DP formulation is complex but the feasibility check is simple

**Do NOT use when:**
- The feasibility function is not monotonic (e.g., feasibility oscillates between true and false)
- The answer space is not orderable or bounded
- A direct O(n) or O(n log n) algorithm exists (binary search on the answer is not always the fastest; it is often the most intuitive)

## Common Patterns & Problems

### 1. Koko Eating Bananas (LeetCode 875)
- **Problem:** Koko eats bananas at speed k (per hour). Each hour she picks one pile and eats k bananas from it. Find minimum k to finish all piles within h hours.
- **Key insight:** Binary search on speed k from 1 to max(piles). Feasibility: for speed k, total hours = sum of ceil(pile/k) for all piles. Feasible if total <= h.
- **Complexity:** O(n * log(max(piles))) time, O(1) space.

### 2. Capacity To Ship Packages (LeetCode 1011)
- **Problem:** Ship packages on a conveyor belt with daily weight capacity. Find minimum capacity to ship all packages within D days.
- **Key insight:** Binary search on capacity from max(weights) to sum(weights). Feasibility: greedily fill each day. When adding a package exceeds capacity, start a new day. Feasible if days used <= D. The lower bound is max(weights) because each package must fit in one day.
- **Complexity:** O(n * log(sum(weights))) time, O(1) space.

### 3. Split Array Largest Sum (LeetCode 410)
- **Problem:** Split an array into m subarrays to minimize the largest subarray sum.
- **Key insight:** Binary search on the largest sum value from max(nums) to sum(nums). Feasibility: greedily form subarrays. When adding an element exceeds the candidate sum, start a new subarray. Feasible if subarrays used <= m. This is identical in structure to the ship packages problem.
- **Complexity:** O(n * log(sum(nums))) time, O(1) space.

### 4. Magnetic Force Between Two Balls (LeetCode 1552)
- **Problem:** Place m balls on positions to maximize the minimum distance between any two balls.
- **Key insight:** Binary search on the minimum distance from 1 to (max_pos - min_pos) / (m - 1). Feasibility: sort positions, greedily place balls. Place the first ball at positions[0]. For each subsequent ball, place it at the first position that is at least `distance` from the last placed ball. Feasible if you can place all m balls.
- **Complexity:** O(n log n + n * log(range)) time, O(1) space.

### 5. Aggressive Cows / Minimum Distance Between Stalls
- **Problem:** Place C cows in N stalls to maximize the minimum distance between any two cows.
- **Key insight:** Same structure as Magnetic Force. Binary search on the minimum distance. Feasibility: greedy placement after sorting stall positions.
- **Complexity:** O(n log n + n * log(range)) time, O(1) space.

### 6. Find the Smallest Divisor Given a Threshold (LeetCode 1283)
- **Problem:** Find the smallest divisor such that the sum of ceil(nums[i] / divisor) is <= threshold.
- **Key insight:** Binary search on divisor from 1 to max(nums). Feasibility: compute the sum of ceiling divisions. This is structurally identical to Koko Eating Bananas (divisor = eating speed, threshold = hours).
- **Complexity:** O(n * log(max(nums))) time, O(1) space.

### 7. Minimum Number of Days to Make m Bouquets (LeetCode 1482)
- **Problem:** Given bloom days for flowers, find the minimum number of days to make m bouquets of k adjacent flowers.
- **Key insight:** Binary search on days from min(bloomDay) to max(bloomDay). Feasibility: on a given day, count consecutive bloomed flowers and form bouquets greedily. Feasible if bouquets >= m.
- **Complexity:** O(n * log(max(bloomDay))) time, O(1) space.

### 8. Nth Magical Number (LeetCode 878)
- **Problem:** Find the nth smallest number divisible by a or b.
- **Key insight:** Binary search on the answer. How many magical numbers are <= x? By inclusion-exclusion: `x/a + x/b - x/lcm(a,b)`. Binary search for the smallest x where this count >= n.
- **Complexity:** O(log(n * min(a,b))) time, O(1) space.

## Common Mistakes

1. **Wrong bounds for lo and hi.** The lower bound should be the smallest possible answer, and the upper bound should be the largest possible answer. For "minimum capacity," lo = max(single element), not 0. For "minimum speed," lo = 1, not 0 (division by zero).

2. **Off-by-one errors in the binary search loop.** Use `while lo < hi` with `hi = mid` (not `mid - 1`) for "find minimum feasible" patterns. Or use `while lo <= hi` with `hi = mid - 1`. Be consistent with one template. The standard template for "find leftmost feasible":
   ```
   while lo < hi:
       mid = lo + (hi - lo) // 2
       if feasible(mid):
           hi = mid
       else:
           lo = mid + 1
   return lo
   ```

3. **Feasibility function is not monotonic.** If feasibility does not follow a clean true/false boundary, binary search gives wrong answers. Always verify: "if X works, do all values beyond X also work (or not work)?"

4. **Integer overflow in mid calculation.** Use `mid = lo + (hi - lo) / 2` instead of `mid = (lo + hi) / 2` to avoid overflow when lo + hi exceeds integer range.

5. **Confusing minimize vs. maximize.** For "minimize the maximum," when feasible, move left (hi = mid). For "maximize the minimum," when feasible, move right (lo = mid + 1, answer = mid). The direction of "improvement" depends on what you are optimizing.

6. **Greedy feasibility check errors.** The feasibility function is often a greedy scan. Make sure the greedy logic is correct — a wrong greedy will produce correct-looking binary search behavior but wrong final answers.

7. **Floating-point binary search issues.** When the answer is a real number (not integer), use a fixed number of iterations (e.g., 100) or an epsilon check: `while hi - lo > 1e-9`. Integer binary search is simpler and should be preferred when the answer is discrete.

## Key Takeaways

- Binary search on the answer converts optimization problems into decision problems. Instead of asking "what is the optimal X?", ask "is X feasible?" and binary search for the boundary.
- The technique requires monotonic feasibility: there must be a clean boundary in the answer space between feasible and infeasible values.
- The total complexity is O(n * log(range)), where the feasibility check is typically O(n) and the binary search contributes O(log(range)) iterations. Even for ranges up to 10^18, that is only about 60 iterations.
- "Minimize the maximum" and "maximize the minimum" are the strongest signals for this pattern. When you see these phrases, binary search on the answer should be your first thought.
- The template is simple once you internalize it: define bounds, write a feasibility checker, apply standard binary search. The hard part is recognizing that the problem fits this pattern and correctly implementing the feasibility function.
