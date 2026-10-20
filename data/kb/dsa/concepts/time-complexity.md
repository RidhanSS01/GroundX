---
domain: dsa
topic: time-complexity
title: "Time Complexity"
level: beginner
tags: [big-o, time-complexity, asymptotic, amortized]
related: [dsa/space-complexity, dsa/problem-solving-approach]
references:
  - https://en.wikipedia.org/wiki/time_complexity
reviewed: false
last_reviewed: null
---

# Time Complexity

## What It Is

Time complexity describes how the running time of an algorithm grows as the input size increases. It is expressed using asymptotic notation, which strips away constant factors and lower-order terms to focus on the dominant growth rate. Time complexity answers the question: "If I double the input size, how much longer will this take?"

There are three main notations:
- **Big-O (O):** Upper bound. "This algorithm takes at most O(f(n)) time." The most commonly used in interviews and practice. When someone says "the algorithm is O(n log n)," they mean its running time grows no faster than n log n.
- **Big-Omega (Omega):** Lower bound. "This algorithm takes at least Omega(f(n)) time." Used to describe best-case performance or to prove a problem's inherent difficulty (e.g., comparison-based sorting requires Omega(n log n)).
- **Big-Theta (Theta):** Tight bound. "This algorithm takes exactly Theta(f(n)) time." Means both O(f(n)) and Omega(f(n)) hold. When an algorithm's best and worst cases have the same growth rate, we use Theta.

In practice, interview discussions use Big-O almost exclusively, and they typically refer to worst-case complexity unless stated otherwise.

## How It Works

**Analyzing time complexity step by step:**

The process involves counting the number of "fundamental operations" as a function of input size n, then simplifying using asymptotic rules.

**Rules for simplification:**
1. **Drop constants:** O(3n) = O(n). Constants depend on hardware and language, not the algorithm.
2. **Drop lower-order terms:** O(n^2 + n) = O(n^2). As n grows, the smaller term becomes negligible.
3. **Multiply nested loops:** A loop inside a loop, each running n times, is O(n * n) = O(n^2).
4. **Add sequential blocks:** Two consecutive loops of O(n) each: O(n) + O(n) = O(n).
5. **Logarithmic loops:** A loop where the counter doubles (or halves) each iteration runs O(log n) times.

**Example — analyzing a nested loop:**

```
for i in range(n):        # runs n times
    for j in range(i):    # runs 0, 1, 2, ..., n-1 times
        print(i, j)       # O(1) work
```

Total operations: 0 + 1 + 2 + ... + (n-1) = n(n-1)/2 = O(n^2).

This is a common trap: the inner loop does not always run n times, but the sum still yields O(n^2).

**Example — analyzing recursion:**

```
def fib(n):
    if n <= 1: return n
    return fib(n-1) + fib(n-2)
```

Each call spawns two sub-calls. The recursion tree has depth n, and roughly 2^n nodes. Time: O(2^n). This is why naive Fibonacci is exponential.

## Time & Space Complexity

**Common complexity classes ranked from fastest to slowest:**

| Complexity | Name | Example | 10 | 100 | 1000 | 10^6 |
|------------|------|---------|-----|------|-------|-------|
| O(1) | Constant | Array access | 1 | 1 | 1 | 1 |
| O(log n) | Logarithmic | Binary search | 3 | 7 | 10 | 20 |
| O(n) | Linear | Linear scan | 10 | 100 | 1000 | 10^6 |
| O(n log n) | Linearithmic | Merge sort | 33 | 664 | 9966 | 2*10^7 |
| O(n^2) | Quadratic | Nested loops | 100 | 10^4 | 10^6 | 10^12 |
| O(n^3) | Cubic | Matrix multiply | 1000 | 10^6 | 10^9 | 10^18 |
| O(2^n) | Exponential | Subsets | 1024 | 10^30 | huge | huge |
| O(n!) | Factorial | Permutations | 3.6M | huge | huge | huge |

**Practical guideline for competitive programming / interviews:** Most online judges handle roughly 10^8 simple operations per second. Use this to estimate whether your algorithm will pass:
- n <= 10: O(n!) or O(2^n) is fine
- n <= 20: O(2^n) is fine
- n <= 500: O(n^3) is fine
- n <= 10^4: O(n^2) is fine
- n <= 10^6: O(n log n) is needed
- n <= 10^8: O(n) is needed
- n > 10^8: O(log n) or O(1) is needed

## When to Use

Understanding time complexity is essential for:
- **Choosing between algorithms:** Merge sort O(n log n) vs insertion sort O(n^2). For n=10^6, this is the difference between 2*10^7 and 10^12 operations.
- **Predicting feasibility:** "Can my O(n^2) solution handle n=10^5?" (10^10 operations — too slow.)
- **Optimization decisions:** "Is it worth building a hash map (O(n) space) to avoid O(n^2) lookups?"
- **Interview communication:** Being able to state and justify time complexity is expected for every solution.

## Common Patterns & Problems

### Analyzing Loops

**Single loop:** O(n) if the loop runs n times with O(1) work per iteration.

**Nested loops with independent bounds:**
```
for i in range(n):       # O(n)
    for j in range(m):   # O(m)
```
Total: O(n * m). NOT O(n^2) unless n = m.

**Loop with halving/doubling:**
```
i = n
while i > 0:
    i = i // 2
```
Runs O(log n) times because i halves each iteration. It takes log2(n) halvings to reach 0.

**Loop with multiplicative step:**
```
for i = 1; i < n; i *= 2:
    for j = 0; j < i; j++:
```
Outer loop: O(log n) iterations. Inner loop work: 1 + 2 + 4 + ... + n/2 + n = 2n - 1 = O(n). Total: O(n), NOT O(n log n). The geometric sum is dominated by the last term.

### Analyzing Recursion

**Using the recursion tree method:**
1. Draw the tree of recursive calls.
2. Count the work at each level.
3. Sum across all levels.

**Example — merge sort:**
- Each level divides the array in half: depth = O(log n).
- At each level, the total work across all calls is O(n) (merging).
- Total: O(n) * O(log n) = O(n log n).

**Using the Master Theorem (for T(n) = aT(n/b) + O(n^d)):**
- If d < log_b(a): T(n) = O(n^(log_b(a)))
- If d = log_b(a): T(n) = O(n^d * log n)
- If d > log_b(a): T(n) = O(n^d)

Merge sort: T(n) = 2T(n/2) + O(n). a=2, b=2, d=1. log_2(2) = 1 = d. Case 2: O(n log n).

Binary search: T(n) = T(n/2) + O(1). a=1, b=2, d=0. log_2(1) = 0 = d. Case 2: O(log n).

### Amortized Analysis

Amortized analysis gives the average time per operation over a worst-case sequence of operations. It is NOT average-case analysis (which assumes random input).

**Example — dynamic array (ArrayList / vector):**
- Appending to a dynamic array is usually O(1). But when the array is full, it doubles in size, copying all elements: O(n).
- Over n insertions: most are O(1), but there are O(log n) doubling events. Total copy work: 1 + 2 + 4 + ... + n = O(n).
- Amortized cost per insertion: O(n) / n = O(1).

**Example — stack operations in monotonic stack:**
- Each push is O(1). Each pop is O(1). Each element is pushed once and popped at most once.
- Over n elements: total pushes + pops <= 2n. Amortized O(1) per element.

**When to mention amortized complexity:** When an operation is usually fast but occasionally expensive due to restructuring (hash table resizing, splay tree rotations, union-find with path compression). The amortized cost is O(1) even though the worst single operation is O(n).

### Common Recurrence Relations

| Recurrence | Solution | Example |
|------------|----------|---------|
| T(n) = T(n-1) + O(1) | O(n) | Linear recursion (factorial) |
| T(n) = T(n-1) + O(n) | O(n^2) | Selection sort recursive |
| T(n) = 2T(n/2) + O(n) | O(n log n) | Merge sort |
| T(n) = 2T(n/2) + O(1) | O(n) | Binary tree traversal |
| T(n) = T(n/2) + O(1) | O(log n) | Binary search |
| T(n) = T(n/2) + O(n) | O(n) | Quickselect average |
| T(n) = 2T(n-1) + O(1) | O(2^n) | Naive Fibonacci, towers of Hanoi |

## Common Mistakes

1. **Confusing O(n) with Theta(n).** O(n) means "at most linear." An O(1) algorithm is also O(n). In interviews, when people say O(n), they usually mean Theta(n). But formally, O is just an upper bound.

2. **Ignoring the cost of built-in operations.** Searching a list is O(n), not O(1). Sorting is O(n log n). String concatenation in a loop can be O(n^2) total (each concatenation copies the growing string). Know the cost of language library operations.

3. **Assuming hash map operations are always O(1).** Average case: O(1). Worst case (all keys hash to the same bucket): O(n). For interview purposes, assume O(1) unless asked about worst case. In Java, HashMap worst case is O(log n) per operation due to tree-ification of buckets.

4. **Counting iterations wrong in partial loops.** `for j in range(i)` inside `for i in range(n)` is NOT O(n^2/2) — it IS O(n^2). We drop constant factors. But recognizing the sum 0+1+...+(n-1) = n(n-1)/2 is important for getting the right asymptotic class.

5. **Forgetting log base does not matter.** O(log2 n) = O(log10 n) = O(ln n) because logarithms of different bases differ only by a constant factor. We write O(log n) without specifying the base.

6. **Not recognizing when recursion is exponential.** If a recursive function makes 2 (or more) recursive calls on problems of size n-1 (not n/2), the complexity is exponential, not polynomial. This is the difference between divide-and-conquer (polynomial) and branching recursion (exponential).

7. **Misapplying the Master Theorem.** The Master Theorem applies only to recurrences of the form T(n) = aT(n/b) + f(n). It does not apply to T(n) = T(n-1) + T(n-2) (Fibonacci) or T(n) = 2T(n-1) + O(1) (exponential branching).

## Key Takeaways

- Time complexity measures how running time scales with input size. Big-O gives the upper bound. Drop constants and lower-order terms.
- Know the hierarchy: O(1) < O(log n) < O(n) < O(n log n) < O(n^2) < O(2^n) < O(n!). Most interview solutions should be O(n) or O(n log n) for large inputs.
- Analyze loops by counting iterations and multiplying nested levels. Analyze recursion by drawing the recursion tree or applying the Master Theorem.
- Amortized analysis averages cost over a sequence of operations. It explains why dynamic arrays and monotonic stacks achieve O(1) per operation despite occasional O(n) spikes.
- Always verify your complexity claim against the input constraints. If n = 10^5 and your solution is O(n^2), it will time out. Use the constraint-to-complexity mapping as a sanity check.
