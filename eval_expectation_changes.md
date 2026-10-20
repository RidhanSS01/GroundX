# Eval Expectation Changes — Phase 6A.1

Changes from 6A's final eval_queries.yaml to design-intent expectations.

## Restored original pre-6A expectations (11 queries)

6A changed these from `anchor` → `full_search` because they stopped hitting anchors after
the anchor collection grew from 198→270 points. Restoring the original expectation to
honestly measure the regression.

| Query | 6A value | Restored | Reason |
|---|---|---|---|
| Explain how breadth-first search traverses a graph | full_search | anchor | Original pre-6A expectation. Written anchor exists for this question. |
| How does a priority queue maintain its ordering? | full_search | anchor | Original pre-6A expectation. Written anchor exists. |
| What makes merge sort a stable sorting algorithm? | full_search | anchor | Original pre-6A expectation. Written anchor exists. |
| How does a trie help with autocomplete features? | full_search | anchor | Original pre-6A expectation. Written anchor exists. |
| Explain the concept of memoization in dynamic programming | full_search | anchor | Original pre-6A expectation. Written anchor exists. |
| How does Kruskal's algorithm find a minimum spanning tree? | full_search | anchor | Original pre-6A expectation. Written anchor exists. |
| How do you implement backtracking to generate permutations? | full_search | anchor | Original pre-6A expectation. Written anchor exists. |
| What is the knapsack problem in dynamic programming? | full_search | anchor | Original pre-6A expectation. Written anchor exists. |
| How does counting sort achieve linear time complexity? | full_search | anchor | Original pre-6A expectation. Written anchor exists. |
| What is the greedy choice property? | full_search | anchor | Original pre-6A expectation. Written anchor exists. |
| How do you use XOR for finding a single unique number? | full_search | anchor | Original pre-6A expectation. Written anchor exists. |

## New 6A queries: changed from 6A's value to design intent (10 queries)

| Query | 6A value | Design intent | Reason |
|---|---|---|---|
| How does a B-tree index work in databases? | anchor | full_search | Contains ambiguous terms "b-tree" and "index" — current code skips Layers 1/2 when query has ambiguous term and no domain filter. |
| How does MVCC work in PostgreSQL? | full_search | anchor | Close anchor match ("How does MVCC work in databases?"). No ambiguous terms. |
| What database metrics should I monitor in production? | full_search | anchor | Close anchor match ("What database metrics should you monitor?"). No ambiguous terms. |
| What is the cache-aside pattern and when should I use it? | full_search | anchor | Close anchor match ("What is cache-aside (lazy loading) pattern?"). No ambiguous terms. |
| How does HTTP caching work with Cache-Control headers? | full_search | anchor | Close anchor match ("How does HTTP caching work?"). No ambiguous terms. |
| How does Redis persistence work — RDB vs AOF? | full_search | anchor | Close anchor match ("What is Redis persistence and which mode should I use?"). No ambiguous terms. |
| What is a message queue and why would I use one? | anchor | full_search | Contains ambiguous term "queue" — skipped at Layers 1/2 without domain filter. |
| What is event sourcing and CQRS? | full_search | anchor | Close anchor matches ("What is event sourcing?" and "What is CQRS?"). No ambiguous terms. |
| What is a dead-letter queue and when do you use one? | anchor | full_search | Contains ambiguous term "queue" — skipped at Layers 1/2 without domain filter. |
| What is the saga pattern for distributed transactions? | full_search | anchor | Close anchor match ("What is the saga pattern?"). No ambiguous terms. |

## New 6A queries: kept as-is (50 queries)

All other new queries were already set correctly per design intent. Key categories:
- Queries matching anchors with no ambiguous terms → `anchor` (kept)
- Queries matching the CAP theorem intent → `intent` (kept)
- Queries with ambiguous terms ("replication", "partition", "hash", "lru", "lock", "heap", "b-tree", "index", "queue") → `full_search` (kept)
- Cross-domain, vague, and novel queries → `full_search` (kept)

## Section 4 — Compound term expectations (3 queries)

After adding compound_terms to domains.yaml, these queries are no longer ambiguous
because their multi-word compound term overrides the base ambiguous term.

| Query | Previous | New | Reason |
|---|---|---|---|
| How does a B-tree index work in databases? | full_search | anchor | "b-tree index" is a compound term (databases) — neither "b-tree" nor "index" alone triggers ambiguity |
| What is a message queue and why would I use one? | full_search | anchor | "message queue" is a compound term (messaging) — "queue" alone no longer triggers ambiguity |
| What is a dead-letter queue and when do you use one? | full_search | anchor | "dead-letter queue" is a compound term (messaging) — "queue" alone no longer triggers ambiguity |

## Known design flaws exposed by these expectations

1. **Blanket ambiguous-term bypass is too broad**: "Define a hash map" (original DSA intent, topic=hash-maps) will fail because "hash" is an ambiguous term. The intent should fire because "hash map" is an unambiguous compound term in the DSA domain. Fixed in Section 4.
2. **"priority queue" triggers "queue" ambiguity**: "How does a priority queue maintain its ordering?" will fail because "queue" substring-matches in "priority queue". "Priority queue" is unambiguous (always DSA). Fixed in Section 4.
3. **Some original anchor queries may have regressed**: The 11 restored queries had their anchors before 6A (198 points). With 270 points, cosine similarity landscape changed and some may now fall below the 0.92 threshold. This is an honest regression to track.
