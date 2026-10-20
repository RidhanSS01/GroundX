---
domain: dsa
topic: strings
title: "Strings"
level: beginner
tags: [string, immutable, kmp, rabin-karp]
related: [dsa/arrays, dsa/hash-maps, dsa/sliding-window]
references:
  - https://en.wikipedia.org/wiki/strings
reviewed: false
last_reviewed: null
---

# Strings

## What It Is

A string is a sequence of characters. In most languages, strings are implemented as arrays of characters, but with important behavioral differences — most notably, **strings are immutable** in Python, Java, JavaScript, and Go. This means every "modification" creates a new string, which has major performance implications.

In C and C++, strings are mutable character arrays (null-terminated in C). Understanding immutability vs mutability is critical because it changes the complexity of seemingly simple operations.

## How It Works

A string like `"hello"` is stored as a contiguous block of characters: `['h', 'e', 'l', 'l', 'o']`. Accessing any character by index is O(1), just like arrays.

**Immutability example (Python):**
```
s = "hello"
s = s + " world"  # This creates a NEW string "hello world"
                    # The original "hello" is garbage collected
```

When you concatenate in a loop — `s += char` repeated n times — each concatenation copies the entire existing string. This makes the total cost O(n^2), not O(n). The fix: collect characters in a list, then join once at the end.

**Encoding matters:** ASCII uses 1 byte per character. UTF-8 uses 1-4 bytes. This means `string[i]` might not be O(1) in languages handling UTF-8 natively, and "string length" can mean different things (bytes vs characters vs grapheme clusters).

## Time & Space Complexity

| Operation | Complexity | Notes |
|---|---|---|
| Access char at index | O(1) | Direct index (ASCII/fixed-width) |
| Search for substring | O(n*m) naive, O(n+m) KMP | n = text length, m = pattern length |
| Concatenation | O(n+m) | Creates new string of combined length |
| Concatenation in loop (n times) | O(n^2) | Each step copies growing string |
| Substring extraction | O(k) | k = substring length (copy in most langs) |
| Comparison | O(min(n,m)) | Character-by-character |
| Reverse | O(n) | Must create new string (immutable langs) |

**Space:** O(n) for a string of length n. Operations on immutable strings often use O(n) additional space.

## When to Use

Strings are not optional — they are a given whenever your data is textual. The real question is which **technique** to use:

- **Use a hash map** when you need frequency counts or anagram detection.
- **Use two pointers** for palindrome checks, partitioning, or comparison.
- **Use sliding window** for substring problems with constraints.
- **Use a trie** when you have many strings sharing prefixes (autocomplete, spell check).
- **Convert to character array** when you need in-place manipulation (in languages where strings are immutable).

## Common Patterns & Problems

### Anagram Detection
Two strings are anagrams if they have the same character frequencies.
- **Key insight:** Sort both strings and compare (O(n log n)), or count character frequencies with a hash map / fixed-size array of 26 (O(n)).
- **Group Anagrams:** Sort each string to get a canonical key, group by that key using a hash map. O(n * k log k) where k is max string length.

### Palindrome Problems
A string reads the same forward and backward.
- **Check palindrome:** Two pointers from both ends moving inward. O(n) time, O(1) space.
- **Longest Palindromic Substring:** Expand around each center (and each pair of adjacent centers). O(n^2) time, O(1) space. Manacher's algorithm does it in O(n) but is rarely expected in interviews.
- **Palindrome Partitioning:** Backtracking to find all ways to partition a string into palindromes.

### Substring Search / Pattern Matching
- **Naive approach:** For each position in text, check if pattern matches. O(n*m).
- **KMP (Knuth-Morris-Pratt):** Precompute a failure function so you never re-examine characters. O(n+m).
- **Rabin-Karp:** Rolling hash to compare pattern hash with window hash. O(n+m) average, O(n*m) worst case.
- **When to know which:** KMP and Rabin-Karp are rarely required to implement from scratch in interviews, but understanding the concepts helps. Rabin-Karp is useful for multiple pattern matching.

### Sliding Window on Strings
- **Longest Substring Without Repeating Characters:** Expand right, track last-seen positions in a hash map. When a repeat is found, move left past the previous occurrence. O(n).
- **Minimum Window Substring:** Find the smallest window in S containing all characters of T. Expand right until valid, shrink left until invalid, track minimum. O(n).
- **Permutation in String:** Fixed-size sliding window with character frequency comparison. O(n).

### String Building
- **Problem:** Construct a result string character by character.
- **Wrong approach:** `result += char` in a loop — O(n^2) in immutable-string languages.
- **Right approach:** Append to a list, then `"".join(list)` — O(n). In Java, use `StringBuilder`.

### String to Integer (atoi)
- Handle whitespace, sign, overflow, and invalid characters. The logic is simple but the edge cases are numerous.
- Key edge case: overflow check before multiplying — compare `result > INT_MAX / 10` before `result = result * 10 + digit`.

### Encoding / Decoding
- **Run-Length Encoding:** `"aaabbc"` becomes `"3a2b1c"`. Straightforward two-pointer scan.
- **String Compression:** Similar to RLE but with specific formatting rules. Watch for the case where compression is longer than the original.
- **Decode String:** `"3[a2[c]]"` becomes `"accaccacc"`. Use a stack to handle nested brackets.

## Common Mistakes

1. **O(n^2) string concatenation** — The most common performance bug. In Python, `s += char` in a loop is O(n^2). Use `"".join()` or `io.StringIO`. In Java, use `StringBuilder` instead of `+` in loops.

2. **Forgetting immutability** — Trying to do `s[0] = 'H'` in Python raises an error. Convert to a list first, modify, then join back.

3. **Not handling empty strings** — Always check for empty input. Many string algorithms fail or return incorrect results on empty strings.

4. **Case sensitivity** — Forgetting to normalize case. `"A"` and `"a"` are different characters. Use `.lower()` or `.upper()` when the problem says "case-insensitive."

5. **Unicode issues** — Assuming all characters are ASCII. In real-world code, characters can be multi-byte. For interview purposes, clarify with the interviewer whether input is ASCII-only.

6. **Off-by-one in substring operations** — `s[i:j]` in Python includes index `i` but excludes `j`. Getting this wrong is easy in sliding window problems.

7. **Not considering special characters and whitespace** — Problems like "Valid Palindrome" explicitly say to ignore non-alphanumeric characters. Forgetting to filter them is a common miss.

## Key Takeaways

- Strings are character arrays with immutability in most languages — always be aware of the O(n^2) concatenation trap.
- Most string interview problems reduce to one of: frequency counting (hash map), two pointers (palindrome), sliding window (substring), or stack (nested structures).
- Clarify the character set early — ASCII (128 chars), extended ASCII (256), or Unicode. This affects space usage for frequency arrays.
- Convert to a character array for in-place manipulation in immutable-string languages.
- String pattern matching (KMP, Rabin-Karp) is good to understand conceptually, but rarely needs to be implemented from scratch in interviews — built-in methods usually suffice.
