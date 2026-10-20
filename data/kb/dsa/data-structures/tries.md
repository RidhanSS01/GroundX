---
domain: dsa
topic: tries
title: "Tries (Prefix Trees)"
level: beginner
tags: [trie, prefix-tree, autocomplete]
related: [dsa/strings, dsa/hash-maps, dsa/trees-binary]
references:
  - https://en.wikipedia.org/wiki/tries
reviewed: false
last_reviewed: null
---

# Tries (Prefix Trees)

## What It Is

A trie (pronounced "try," from re**trie**val) is a tree-like data structure designed for efficient storage and retrieval of strings. Each node represents a single character, and paths from root to nodes represent prefixes. A special marker indicates which nodes represent the end of a complete word.

Unlike a hash map that stores entire strings as keys, a trie exploits shared prefixes. The words "cat," "car," and "card" share the prefix "ca" — in a trie, this prefix is stored only once, with branches diverging at the point of difference.

Tries are the natural choice when your problem involves prefixes: autocomplete, spell checking, IP routing, and dictionary-based word problems.

## How It Works

**Inserting "cat," "car," and "card" into a trie:**

```
         root
          |
          c
          |
          a
         / \
        t   r (end: "car")
  (end: "cat")  |
                d (end: "card")
```

Each node contains:
- A map of children (character -> child node). This can be an array of size 26 (for lowercase English letters) or a hash map (for arbitrary characters).
- A boolean `is_end` flag indicating whether this node marks the end of a word.

### Insert a word

Walk down the trie character by character. If the child for the current character doesn't exist, create it. After processing all characters, mark the last node as `is_end = True`.

**Insert "can" into the trie above:**
1. 'c' exists at root's children. Follow it.
2. 'a' exists at c's children. Follow it.
3. 'n' does not exist at a's children. Create it.
4. Mark 'n' node as `is_end = True`.

**Time:** O(m) where m is the word length.

### Search for a word

Walk down the trie character by character. If any character's child doesn't exist, the word is not in the trie. If you reach the end of the word, check `is_end` — it might be only a prefix, not a complete word.

**Search "car":** c -> a -> r, `is_end` is True. Found.
**Search "ca":** c -> a, `is_end` is False. Not a complete word (but it is a valid prefix).

**Time:** O(m) where m is the word length.

### Prefix Search (startsWith)

Same as word search, but you don't check `is_end`. If you can walk the entire prefix without hitting a missing child, the prefix exists.

**Time:** O(m) where m is the prefix length.

### Delete a word

Walk down to the end of the word and unmark `is_end`. If the node has no children and is no longer an end of any word, it can be removed. Clean up empty branches bottom-up.

**Time:** O(m).

## Time & Space Complexity

| Operation | Time | Why |
|---|---|---|
| Insert | O(m) | m = word length, one node per character |
| Search | O(m) | Walk down m levels |
| Prefix search | O(m) | Walk down m levels |
| Delete | O(m) | Walk down + potential cleanup |
| Find all words with prefix | O(m + k) | m to reach prefix node, k = total characters in matching words |
| Autocomplete (top suggestions) | O(m + k) | Plus sorting/ranking logic |

**Space:** O(N * L * C) in the worst case, where N is the number of words, L is the average word length, and C is the character set size (26 for lowercase English, up to 128 for ASCII). With shared prefixes, actual space is often much less.

**Space comparison with hash set:**
- A hash set of N strings takes O(N * L) space for the strings themselves, plus hash table overhead.
- A trie saves space when strings share many prefixes (e.g., dictionary words). It uses more space when strings are diverse (no shared prefixes) because each character is a separate node with a children map.

## When to Use

- **Prefix-based queries** — "Find all words starting with 'pre'" is O(prefix_length + output_size) in a trie, but requires scanning every string in a hash map.
- **Autocomplete / typeahead** — As the user types each character, traverse deeper into the trie to narrow suggestions. Each keystroke is O(1) additional work.
- **Spell checking** — Check if a word exists (search), suggest corrections (edit distance on trie), and find completions.
- **Word games / Boggle** — Simultaneously search for multiple words while traversing a grid. The trie lets you prune branches early: if no word starts with the current prefix, stop exploring.
- **IP routing (longest prefix match)** — Routers use tries (specifically, Patricia tries / radix trees) to find the most specific matching route.
- **Counting distinct prefixes** — The number of nodes in a trie equals the number of distinct prefixes across all inserted words.

**Use a hash set/map instead when:**
- You only need exact match lookups (no prefix queries).
- The string set is small, and O(n) scan is acceptable.
- Strings share very few prefixes, making trie space overhead wasteful.

## Common Patterns & Problems

### Implement Trie (LeetCode 208)
Implement `insert(word)`, `search(word)`, and `startsWith(prefix)`.
- The foundational trie problem. Implement with a TrieNode class containing a children dictionary and an `is_end` boolean.
- **Complexity:** O(m) per operation.

### Word Search II (LeetCode 212)
Given a 2D board of characters and a list of words, find all words that can be formed by adjacent characters.
- **Key insight:** Build a trie from the word list, then DFS on the board using the trie to guide the search. Without a trie, you'd run a separate DFS for each word — O(words * board_size). With a trie, a single DFS finds all words simultaneously.
- **Optimization:** Remove words from the trie after finding them to avoid redundant searches. Prune trie branches with no remaining words.
- **Complexity:** O(board_size * 4^L) in worst case, where L is max word length. Practically much faster due to trie pruning.

### Design Add and Search Words Data Structure (LeetCode 211)
Support `addWord(word)` and `search(word)` where search can contain `.` wildcards matching any character.
- Insert normally. For search with `.`, at the wildcard character, recursively try all children.
- **Complexity:** O(m) insert. Search is O(m) without wildcards, O(26^m) worst case with all wildcards (unlikely in practice).

### Longest Common Prefix
Find the longest common prefix among an array of strings.
- **Trie approach:** Insert all strings. Walk down the trie as long as each node has exactly one child and is not an end-of-word. The path traversed is the LCP.
- **Simpler approach:** Compare character-by-character across all strings (no trie needed). O(S) where S is the sum of all string lengths.
- Trie is overkill for this specific problem but demonstrates the concept.

### Map Sum Pairs
Implement a structure with `insert(key, val)` and `sum(prefix)` returning the sum of all values whose keys start with the given prefix.
- Use a trie where each node stores the sum of values of all words passing through it. On insert, update sums along the path. On sum query, return the value at the prefix node.
- **Complexity:** O(m) for both operations.

### Palindrome Pairs
Given a list of unique words, find all pairs that concatenate to form a palindrome.
- Build a trie of reversed words. For each word, search the trie to find potential complements. Handle cases where one word is a prefix of the reversed other.
- **Complexity:** O(n * k^2) where k is max word length.

### Replace Words
Given a dictionary of roots and a sentence, replace each word in the sentence with its shortest root.
- Build a trie from the dictionary. For each word in the sentence, walk the trie. If you hit an `is_end` node before finishing the word, replace with the root.
- **Complexity:** O(d + s) where d is total dictionary characters and s is total sentence characters.

## Common Mistakes

1. **Using a hash map when a trie is needed (and vice versa)** — If the problem involves prefixes, wildcards, or autocomplete, a trie is likely the right tool. If it's just exact lookups, a hash map is simpler and faster.

2. **Forgetting the `is_end` flag** — Without it, you can't distinguish between a complete word and a prefix. "car" would falsely match if only "card" was inserted.

3. **Not pruning in Word Search II** — Without removing found words from the trie, you do redundant work. Without pruning empty branches, the trie doesn't shrink, losing the performance benefit.

4. **Using an array of size 26 when the character set is larger** — If strings can contain uppercase, digits, or Unicode, a fixed-size array of 26 won't work. Use a hash map for children in those cases.

5. **Memory overhead** — Each trie node may have 26 pointers (array implementation) even if most are null. For sparse tries, a hash map per node is more memory-efficient. For dense tries (most children populated), the array is faster.

6. **Not considering the trie for seemingly non-trie problems** — XOR problems (maximum XOR of two numbers) use a bitwise trie. Each number is inserted as a 32-bit path. Finding the maximum XOR becomes a greedy traversal choosing the opposite bit at each level.

## Key Takeaways

- Tries are the optimal structure for prefix-based operations — autocomplete, prefix matching, and word search all benefit from O(m) lookups that hash maps cannot match for prefix queries.
- The core implementation is simple: a TrieNode with a children map and an `is_end` flag. Insert and search are each about 10 lines of code.
- In interview contexts, tries most commonly appear in Word Search II (DFS + trie), autocomplete design, and wildcard search.
- Tries trade space for time — they can use significantly more memory than hash sets, especially with sparse character usage. But when strings share prefixes, they can actually use less.
- The bitwise trie (for integers) is a powerful variant for XOR problems, treating each integer as a sequence of bits.
