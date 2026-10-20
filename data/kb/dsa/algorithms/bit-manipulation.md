---
domain: dsa
topic: bit-manipulation
title: "Bit Manipulation"
level: intermediate
tags: [bitwise, xor, bit-mask, two-complement]
related: [dsa/arrays, dsa/hash-maps]
references:
  - https://en.wikipedia.org/wiki/bit_manipulation
reviewed: false
last_reviewed: null
---

# Bit Manipulation

## What It Is
Bit manipulation operates directly on the binary representation of integers using bitwise operators. Instead of treating numbers as decimal values, you work with their individual bits — the 0s and 1s that computers natively use. This allows certain operations to be done in O(1) time with no extra space, and enables compact state representation for dynamic programming (bitmask DP).

The core bitwise operators are AND, OR, XOR, NOT, and shift (left/right). Combined with a handful of bit tricks, they solve a specific class of problems extremely efficiently.

## How It Works

### Binary Representation
Every integer is stored as a sequence of bits. For a 32-bit integer:
```
Decimal 13 = Binary 00000000 00000000 00000000 00001101
              Bit positions:    ...  3  2  1  0
              Values:           ...  1  1  0  1
              = 8 + 4 + 0 + 1 = 13
```

Negative numbers use two's complement: flip all bits and add 1.
```
-13 in 32-bit: 11111111 11111111 11111111 11110011
```

### Bitwise Operators

**AND (`&`)**: Both bits must be 1.
```
  1101  (13)
& 1010  (10)
------
  1000  (8)
```
Use: Clear specific bits, check if a bit is set.

**OR (`|`)**: At least one bit must be 1.
```
  1101  (13)
| 1010  (10)
------
  1111  (15)
```
Use: Set specific bits.

**XOR (`^`)**: Bits must differ.
```
  1101  (13)
^ 1010  (10)
------
  0111  (7)
```
Use: Toggle bits, find unique elements (XOR cancels duplicates: a ^ a = 0).

**NOT (`~`)**: Flip all bits.
```
~1101 = ...11110010 (in 32-bit: ~13 = -14)
```
In two's complement: `~n = -(n+1)`.

**Left Shift (`<<`)**: Shift bits left, filling with 0s. Equivalent to multiplication by 2.
```
1101 << 2 = 110100  (13 << 2 = 52 = 13 * 4)
```

**Right Shift (`>>`)**: Shift bits right. Arithmetic shift preserves sign bit; logical shift fills with 0s.
```
1101 >> 1 = 0110  (13 >> 1 = 6 = 13 // 2)
```

### Essential Bit Tricks

| Operation | Code | Explanation |
|-----------|------|-------------|
| Check if bit i is set | `(n >> i) & 1` | Shift bit i to position 0, mask with 1 |
| Set bit i | `n | (1 << i)` | Create mask with only bit i, OR it in |
| Clear bit i | `n & ~(1 << i)` | Create mask with all bits except i, AND it |
| Toggle bit i | `n ^ (1 << i)` | XOR with mask flips bit i |
| Check if n is odd | `n & 1` | Last bit is 1 for odd numbers |
| Check if power of 2 | `n > 0 and (n & (n-1)) == 0` | Powers of 2 have exactly one set bit |
| Get lowest set bit | `n & (-n)` | Two's complement trick isolates the lowest 1 |
| Clear lowest set bit | `n & (n-1)` | Removes the rightmost 1 bit |
| Count set bits | Brian Kernighan's: `while n: n &= n-1; count++` | Each iteration removes one set bit |
| Get all 1s mask of length k | `(1 << k) - 1` | e.g., k=4: 10000 - 1 = 01111 |

### Walkthrough: Check Power of 2
```
n = 8:  binary = 1000
n - 1 = 7: binary = 0111
n & (n-1) = 1000 & 0111 = 0000 → power of 2

n = 6:  binary = 0110
n - 1 = 5: binary = 0101
n & (n-1) = 0110 & 0101 = 0100 → not zero → not power of 2
```

Why this works: A power of 2 has exactly one set bit. Subtracting 1 flips that bit and all lower bits. AND-ing with the original clears that single bit, giving zero.

## Time & Space Complexity

| Operation | Time | Space |
|-----------|------|-------|
| Any single bitwise operation | O(1) | O(1) |
| Count set bits (Brian Kernighan) | O(k) where k = number of set bits | O(1) |
| Count set bits (lookup table) | O(1) | O(256) or O(65536) |
| Bitmask DP | O(2^n * n) typical | O(2^n) |
| Generate all subsets of bitmask | O(2^k) for k set bits | O(1) |

Bitwise operations are the fastest operations a CPU can perform — they execute in a single clock cycle with no memory access.

## When to Use

- **Checking properties of numbers**: Odd/even, power of 2, sign.
- **Finding unique elements**: When all but one element appear in pairs, XOR finds the unique one.
- **Compact set representation**: A bitmask of n bits represents a subset of n elements. Set membership, union, intersection, and difference become single bitwise operations.
- **State compression in DP**: When the state involves which items from a small set (n <= 20) have been selected, use a bitmask to represent the state.
- **Low-level optimizations**: Replacing multiplication/division by powers of 2 with shifts, avoiding branches.

**Bit manipulation is NOT the right tool when:**
- The problem operates on floating-point numbers
- The set size exceeds ~20 for bitmask DP (2^20 = 1M states is near the limit)
- A simpler approach exists — don't over-engineer with bit tricks

## Common Patterns & Problems

### Pattern 1: Single Number (XOR)
**Single Number I**: Every element appears twice except one. Find it. XOR all elements — pairs cancel to 0, leaving the unique element.
```
[4, 1, 2, 1, 2] → 4 ^ 1 ^ 2 ^ 1 ^ 2 = 4 ^ 0 ^ 0 = 4
```
- Complexity: O(n) time, O(1) space. No sorting, no hash map needed.

**Single Number II**: Every element appears three times except one. For each bit position, count the total number of set bits across all elements. If the count is not divisible by 3, the unique number has that bit set. Implement with two state variables tracking counts modulo 3.
- Complexity: O(n) time, O(1) space.

**Single Number III**: Two elements appear once, rest appear twice. XOR all → gives x ^ y. Find any set bit in x ^ y (use `n & (-n)` for the lowest). Partition elements by that bit position. XOR within each partition gives x and y separately.
- Complexity: O(n) time, O(1) space.

### Pattern 2: Counting Bits
**Number of 1 Bits (Hamming Weight)**: Use Brian Kernighan's algorithm: `n &= n - 1` removes the lowest set bit. Count iterations.
```python
count = 0
while n:
    n &= n - 1
    count += 1
```
- Complexity: O(k) where k = number of set bits.

**Counting Bits for 0 to n**: `dp[i] = dp[i >> 1] + (i & 1)`. The number of set bits in i equals the number in i//2 plus whether the last bit is set.
- Complexity: O(n) time.

**Hamming Distance**: Count differing bits between two numbers = count set bits in `x ^ y`.

### Pattern 3: Power of Two and Related
- **Power of 2**: `n > 0 and (n & (n-1)) == 0`
- **Power of 4**: Power of 2 AND set bit is at an even position: `n > 0 and (n & (n-1)) == 0 and (n & 0xAAAAAAAA) == 0`
- **Reverse Bits**: Swap adjacent bits, then pairs, then nibbles, then bytes, then halves — divide and conquer in O(1) with constant-time operations.

### Pattern 4: Subsets via Bitmask
Enumerate all subsets of a set of n elements using integers from 0 to 2^n - 1. Each bit represents whether an element is included.
```
Set: [a, b, c]
Bitmask 101 = 5 → subset {a, c}
Bitmask 011 = 3 → subset {b, c}
```

Enumerate all subsets of a given bitmask (only elements already in the mask):
```python
sub = mask
while sub:
    process(sub)
    sub = (sub - 1) & mask
```
This runs in O(2^k) time where k is the number of set bits in mask.

### Pattern 5: Bitmask DP
When the state of a DP involves choosing from a small set of items (n <= 20), represent the set of chosen items as a bitmask.

**Traveling Salesman Problem (TSP)**:
```
State: dp[mask][i] = minimum cost to visit all cities in mask, ending at city i
Recurrence: dp[mask][i] = min(dp[mask ^ (1 << i)][j] + cost[j][i])
  for all j in mask where j != i
Base: dp[1 << start][start] = 0
Answer: min(dp[(1 << n) - 1][i] + cost[i][start]) for all i
```
- Complexity: O(2^n * n^2) time, O(2^n * n) space. Feasible for n <= 20.

**Minimum cost to assign n workers to n jobs**:
```
State: dp[mask] = minimum cost to assign jobs in mask to the first popcount(mask) workers
Recurrence: dp[mask] = min(dp[mask ^ (1 << j)] + cost[worker][j]) for each set bit j in mask
  where worker = popcount(mask) - 1
```

**Can I Partition into K equal subsets?**:
```
State: dp[mask] = whether the subset of elements represented by mask can be partitioned
  (track the residual sum modulo target)
```

### Pattern 6: XOR Properties
- `a ^ 0 = a` (identity)
- `a ^ a = 0` (self-inverse)
- XOR is commutative and associative
- `a ^ b ^ b = a` (cancellation — useful for "undo")

**XOR of range [0, n]**: The XOR of 0 to n follows a cycle of length 4:
```
n % 4 == 0: n
n % 4 == 1: 1
n % 4 == 2: n + 1
n % 4 == 3: 0
```
This allows computing XOR of any range [a, b] in O(1): `xor(0, b) ^ xor(0, a-1)`.

**Missing Number**: Array contains n-1 numbers from 0 to n. XOR all elements with 0 to n → pairs cancel, leaving the missing number. O(n) time, O(1) space.

## Common Mistakes

1. **Operator precedence**: In most languages, bitwise operators have lower precedence than comparison operators. `x & 1 == 0` is parsed as `x & (1 == 0)` = `x & 0` = 0. Use parentheses: `(x & 1) == 0`.

2. **Signed vs. unsigned right shift**: In Java/C++, `>>` is arithmetic (preserves sign bit), `>>>` (Java) is logical (fills with 0). Shifting negative numbers with `>>` keeps them negative. Python integers have arbitrary precision, so right shift always preserves sign.

3. **Overflow with left shift**: `1 << 31` in 32-bit signed integers gives the minimum negative value (INT_MIN), not a large positive. In languages with fixed-width integers, use `1L << 31` for long.

4. **Bitmask DP with n > 20**: 2^20 = ~1 million states, which is manageable. 2^25 = ~33 million — likely too slow and memory-heavy. Don't try bitmask DP when n exceeds ~20.

5. **Forgetting n > 0 check for power of 2**: `0 & (0-1) = 0 & (-1) = 0`, so without the `n > 0` check, 0 is incorrectly identified as a power of 2.

6. **XOR doesn't work with more than pairs**: XOR cancels identical pairs. If elements appear 3 times, XOR doesn't directly solve it — you need a different counting technique.

7. **Bit indexing errors**: Bit 0 is the least significant bit (rightmost). `1 << 0 = 1`, `1 << 1 = 2`, `1 << 2 = 4`. Confusing bit positions leads to off-by-one errors in bitmask operations.

## Key Takeaways

- The core bit tricks — check/set/clear/toggle a bit, check power of 2, count bits, isolate lowest bit — are building blocks. Memorize them.
- **XOR** is the most useful bitwise operator for algorithm problems. Its self-cancellation property (`a ^ a = 0`) solves "find the unique element" problems in O(1) space.
- **Bitmask DP** compresses subset states into integers, enabling DP over subsets in O(2^n * n) time. It's the go-to technique for small-set optimization problems (n <= 20) like TSP, assignment, and partitioning.
- `n & (n-1)` clears the lowest set bit — this one trick solves power-of-2 checks and efficient bit counting.
- Bit manipulation produces elegant, efficient solutions but can be hard to read. Always comment your bit operations in real code.
