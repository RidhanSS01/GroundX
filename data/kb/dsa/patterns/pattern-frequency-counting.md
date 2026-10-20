---
domain: dsa
topic: pattern-frequency-counting
title: "Frequency Counting"
level: intermediate
tags: [frequency, counting, hash-map, anagram]
related: [dsa/hash-maps, dsa/arrays, dsa/strings]
references:
  - https://en.wikipedia.org/wiki/pattern_frequency_counting
reviewed: false
last_reviewed: null
---

# Frequency Counting

## What It Is

Frequency counting is the pattern of using a hash map (dictionary) to track how many times each element appears in a collection. It transforms questions about "how many" or "which elements match" into O(1) lookups after a single pass through the data. This is one of the most fundamental and frequently tested patterns in coding interviews because it turns brute-force O(n^2) comparisons into O(n) solutions.

The core idea: instead of comparing every element against every other element, count everything once, then query the counts.

## How It Works

**Step-by-step mechanics:**

1. Initialize an empty hash map (or array if the key space is bounded, like lowercase letters).
2. Iterate through the input. For each element, increment its count in the map.
3. Query the map to answer the specific question — whether that's finding duplicates, checking anagram validity, or identifying the most frequent element.

**Walk-through example — checking if two strings are anagrams:**

Given `s = "listen"` and `t = "silent"`:

- Build frequency map for `s`: `{l:1, i:1, s:1, t:1, e:1, n:1}`
- For each character in `t`, decrement the count. If any count goes negative or a character is missing, they are not anagrams.
- After processing `t`: all counts are 0. They are anagrams.

An even cleaner approach: build one map from `s` (incrementing), then process `t` (decrementing). If all counts end at zero, the strings are anagrams.

## Time & Space Complexity

| Operation | Time | Space | Why |
|-----------|------|-------|-----|
| Build frequency map | O(n) | O(k) | Single pass; k = number of unique elements |
| Query single element count | O(1) | — | Hash map lookup |
| Find most frequent (naive) | O(n) + O(k) | O(k) | Build map, then scan map |
| Find top-K frequent | O(n) + O(k log k) | O(k) | Build map, sort by frequency |
| Find top-K frequent (optimal) | O(n) | O(n) | Bucket sort by frequency |

**Why O(k) space?** The map stores at most one entry per unique element. For strings of lowercase letters, k is at most 26 — effectively O(1). For arrays of arbitrary integers, k can be up to n.

## When to Use

- **Counting occurrences**: "How many times does X appear?" or "Which element appears most?"
- **Matching / comparing compositions**: Anagrams, permutation checks, "can you construct string A from string B?"
- **Finding duplicates**: "Does any element appear more than once?" (hash set is a special case)
- **Grouping by property**: "Group all anagrams together" — use a canonical form (sorted string) as the map key.
- **Difference / intersection of multisets**: Comparing two frequency maps element by element.

**Use an array instead of a hash map when:** the key space is small and bounded (e.g., 26 letters, 10 digits, ASCII characters). Array access is faster than hash map access by a constant factor.

**Use a hash set instead when:** you only care about presence/absence, not the count.

## Common Patterns & Problems

### 1. Valid Anagram (LeetCode 242)
- **Problem:** Given two strings, determine if one is an anagram of the other.
- **Key insight:** Two strings are anagrams if and only if they have identical character frequency distributions. Use a single frequency array of size 26 — increment for `s`, decrement for `t`, check all zeros.
- **Complexity:** O(n) time, O(1) space (fixed 26-char array).

### 2. Top K Frequent Elements (LeetCode 347)
- **Problem:** Given an array, return the k most frequent elements.
- **Key insight:** Build a frequency map, then use bucket sort where the index is the frequency (max frequency is n). Walk buckets from highest to lowest, collecting elements until you have k.
- **Complexity:** O(n) time, O(n) space. Alternatively O(n log k) with a min-heap of size k.

### 3. Group Anagrams (LeetCode 49)
- **Problem:** Given an array of strings, group anagrams together.
- **Key insight:** Two strings are anagrams if they produce the same sorted string (or the same frequency tuple). Use the canonical form as a hash map key, and the value is a list of original strings.
- **Complexity:** O(n * m log m) time where m is max string length, O(n * m) space. Using frequency tuple as key: O(n * m) time.

### 4. First Unique Character in a String (LeetCode 387)
- **Problem:** Find the first non-repeating character in a string.
- **Key insight:** Build frequency map in first pass, scan string again in second pass to find first character with count 1. Must scan the string (not the map) to preserve order.
- **Complexity:** O(n) time, O(1) space (at most 26 entries).

### 5. Subarray Sum Equals K (LeetCode 560)
- **Problem:** Count the number of contiguous subarrays that sum to k.
- **Key insight:** Use a frequency map of prefix sums. At each index, the number of subarrays ending here with sum k equals the count of prefix sums equal to `current_prefix_sum - k`. This combines frequency counting with the prefix sum pattern.
- **Complexity:** O(n) time, O(n) space.

### 6. Minimum Window Substring (LeetCode 76)
- **Problem:** Find the smallest window in string s that contains all characters of string t.
- **Key insight:** Maintain two frequency maps — one for t (the target) and one for the current window. Use a "formed" counter to track how many unique characters in the window meet the target frequency. Slide the window using two pointers.
- **Complexity:** O(|s| + |t|) time, O(1) space (bounded character set).

### 7. Longest Substring Without Repeating Characters (LeetCode 3)
- **Problem:** Find the length of the longest substring without repeating characters.
- **Key insight:** Use a hash map storing the last index of each character. When a repeat is found, jump the left pointer past the previous occurrence.
- **Complexity:** O(n) time, O(min(n, charset)) space.

## Common Mistakes

1. **Forgetting to handle missing keys.** In many languages, accessing a missing key throws an error or returns undefined. Use `defaultdict(int)` in Python, `getOrDefault` in Java, or check existence first.

2. **Modifying the map while iterating.** If you need to remove entries while scanning, collect keys to remove first, or iterate over a copy.

3. **Using sorting when frequency counting suffices.** Sorting for anagram checks is O(n log n); frequency counting is O(n). Know when the simpler approach is also faster.

4. **Not considering the key space.** If the input is lowercase English letters, use an array of size 26 instead of a hash map. If the input is Unicode, a hash map is necessary.

5. **Confusing "most frequent" with "first occurring."** A frequency map does not preserve insertion order in all languages. If order matters, scan the original input after building the map.

6. **Off-by-one in bucket sort for top-K.** The maximum possible frequency is n (array length), so the bucket array needs size n+1. Index 0 is unused since no element can have frequency 0 if it exists in the map.

7. **Using frequency counting when a set suffices.** If you only need to know whether something exists (not how many times), a set uses less memory and communicates intent more clearly.

## Key Takeaways

- Frequency counting is the go-to technique when you need to compare compositions, find duplicates, or rank elements by occurrence. Build the map in O(n), query in O(1).
- For bounded key spaces (26 letters, 128 ASCII chars), use an array instead of a hash map — it is faster and uses less memory.
- The "build one map, decrement with the other" technique handles anagram and permutation problems cleanly with a single data structure.
- Bucket sort by frequency gives O(n) top-K solutions, beating the O(n log k) heap approach.
- Many sliding window problems combine frequency counting with two pointers — the map tracks the window's character composition as it expands and contracts.
