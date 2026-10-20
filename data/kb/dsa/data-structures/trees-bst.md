---
domain: dsa
topic: trees-bst
title: "Binary Search Trees (BST)"
level: beginner
tags: [bst, binary-search-tree, inorder, balanced]
related: [dsa/trees-binary, dsa/trees-advanced, dsa/binary-search]
references:
  - https://en.wikipedia.org/wiki/trees_bst
reviewed: false
last_reviewed: null
---

# Binary Search Trees (BST)

## What It Is

A Binary Search Tree is a binary tree with an ordering invariant: for every node, all values in its left subtree are less than the node's value, and all values in its right subtree are greater. This property enables O(log n) search, insert, and delete — on average — by halving the search space at each step, just like binary search on a sorted array.

The BST gives you the best of both worlds: the ordered-data benefits of a sorted array (binary search, in-order iteration) with the structural flexibility of a linked structure (O(log n) insertion and deletion instead of O(n) shifting).

**Important caveat:** These O(log n) guarantees hold only when the tree is balanced. An unbalanced BST (e.g., inserting sorted data) degenerates into a linked list with O(n) operations. Self-balancing trees (AVL, Red-Black) solve this, covered in the advanced trees document.

## How It Works

**BST with values `[4, 2, 6, 1, 3, 5, 7]` inserted in that order:**

```
        4
       / \
      2   6
     / \ / \
    1  3 5  7
```

### Search

To find value 5:
1. Start at root (4). 5 > 4, go right.
2. At node 6. 5 < 6, go left.
3. At node 5. Found.

Each comparison eliminates half the remaining tree (in a balanced BST), giving O(log n).

### Insert

To insert value 4.5:
1. Start at root (4). 4.5 > 4, go right.
2. At node 6. 4.5 < 6, go left.
3. At node 5. 4.5 < 5, go left.
4. Left child of 5 is null. Insert here.

New nodes are always inserted as leaves.

### Delete

Three cases:
1. **Leaf node:** Simply remove it.
2. **One child:** Replace the node with its child.
3. **Two children:** Find the node's **inorder successor** (smallest value in right subtree) or **inorder predecessor** (largest in left subtree). Replace the node's value with the successor's value, then delete the successor (which has at most one child).

**Delete example — removing node 4 (root):**
1. Node 4 has two children. Find inorder successor: smallest in right subtree is 5.
2. Replace 4's value with 5.
3. Delete the original node 5 (which is a leaf or has one child).

### Inorder Traversal Gives Sorted Order

The defining property that makes BSTs powerful: an inorder traversal (Left, Root, Right) visits nodes in ascending order.

For the tree above: `1, 2, 3, 4, 5, 6, 7` — sorted.

This means you can use a BST wherever you need a dynamic sorted collection: get the kth smallest, find range of values, iterate in order.

## Time & Space Complexity

| Operation | Average (balanced) | Worst (skewed) | Why |
|---|---|---|---|
| Search | O(log n) | O(n) | Each step halves the tree (balanced) or takes one step (skewed) |
| Insert | O(log n) | O(n) | Same reasoning as search |
| Delete | O(log n) | O(n) | Find + restructure |
| Find min/max | O(log n) | O(n) | Go all the way left/right |
| Inorder traversal | O(n) | O(n) | Visit every node |
| Find kth element | O(n) or O(log n)* | O(n) | *O(log n) with augmented tree storing subtree sizes |

**Space:** O(n) for the tree. O(h) extra space for recursive operations (h = height). In a balanced tree, h = O(log n). Worst case, h = O(n).

## When to Use

- **You need a dynamic sorted collection** — insert, delete, and search all in O(log n), plus ordered iteration. Arrays give O(n) insert/delete; hash maps give O(1) lookup but no ordering.
- **You need floor/ceiling operations** — find the largest value <= x, or smallest value >= x.
- **You need range queries** — find all values between L and R.
- **You need the kth smallest/largest element dynamically** — with an augmented BST.

**Use a hash map instead when:** you don't need ordering and just want O(1) average lookup.
**Use a sorted array instead when:** data is static (no insertions/deletions) — binary search is simpler and has better cache locality.
**Use a self-balancing BST (AVL, Red-Black) instead when:** you need guaranteed O(log n) — a plain BST can degrade.

In interviews, "BST" usually means the unbalanced version unless stated otherwise. Most languages provide balanced BST implementations: Java's `TreeMap`/`TreeSet`, C++'s `std::set`/`std::map`, Python's `sortedcontainers.SortedList`.

## Common Patterns & Problems

### BST Validation
Determine if a binary tree is a valid BST.
- **Wrong approach:** Checking only `left.val < root.val < right.val` at each node. This misses cases where a deeply nested left node violates an ancestor's constraint.
- **Correct approach:** Pass a valid range `(min, max)` down the recursion. Each node must satisfy `min < node.val < max`. Initially `(-inf, +inf)`. Left child gets `(min, node.val)`, right child gets `(node.val, max)`.
- **Alternative:** Inorder traversal should produce strictly increasing values. Track the previous value and verify each is larger.
- **Complexity:** O(n) time, O(h) space.

### Kth Smallest Element
Find the kth smallest element in a BST.
- **Approach:** Inorder traversal, counting nodes. Stop at the kth node. O(n) worst case.
- **Optimized:** Augment each node with its subtree size. If left subtree has k-1 nodes, root is the answer. If left has >= k nodes, recurse left. Otherwise, recurse right with adjusted k. O(h) per query.
- **Follow-up:** If the tree is modified frequently, the augmented approach amortizes better than repeated traversals.

### Lowest Common Ancestor in BST
Find the LCA of two nodes p and q.
- **Key insight:** In a BST, if both p and q are less than root, LCA is in the left subtree. If both are greater, LCA is in the right subtree. If they split (one on each side), root is the LCA.
- **Complexity:** O(h) time, O(1) space (iterative).
- This is simpler than the general binary tree LCA because the BST property guides the search.

### Convert Sorted Array to BST
Build a height-balanced BST from a sorted array.
- **Approach:** The middle element becomes the root. Recurse on left half for left subtree, right half for right subtree.
- **Complexity:** O(n) time, O(log n) space (recursion stack).
- This is also how you balance an unbalanced BST: do inorder traversal to get sorted array, then rebuild.

### BST Iterator
Implement an iterator that returns elements in ascending order, supporting `next()` and `hasNext()`.
- **Approach:** Use a stack. Push all left children of root. On `next()`, pop the top, push all left children of the popped node's right child.
- **Complexity:** O(1) amortized per `next()` call, O(h) space for the stack.
- This is effectively a controlled inorder traversal.

### Recover BST (Two Swapped Nodes)
Two nodes in a BST were swapped by mistake. Find and fix them.
- **Approach:** Inorder traversal. In a valid BST, inorder is strictly increasing. The swapped nodes cause one or two "inversions" (places where the current value is less than the previous). Track the first and last violation points.
- **Complexity:** O(n) time, O(1) space with Morris traversal (O(h) with recursion).

### Delete Node in BST
Given a root and a key, delete the node with that key and return the modified root.
- Handle three cases: leaf, one child, two children (replace with inorder successor or predecessor).
- **Complexity:** O(h) time.
- **Key detail:** When the root itself is deleted, you must return the new root.

### Trim BST
Remove all nodes outside the range `[low, high]`.
- **Approach:** If root.val < low, the entire left subtree is also out of range — return the trimmed right subtree. If root.val > high, return the trimmed left subtree. Otherwise, trim both subtrees.
- **Complexity:** O(n) time.

## Common Mistakes

1. **Validating BST incorrectly** — Checking only immediate children against parent is wrong. You must enforce the constraint from all ancestors. Use the `(min, max)` range approach.

2. **Forgetting the skewed tree case** — Inserting elements in sorted order (1, 2, 3, 4, 5) creates a right-skewed tree with height n. All operations become O(n). If this matters, use a self-balancing BST.

3. **Confusion about duplicate values** — Standard BSTs assume unique values. If duplicates are allowed, you must decide: left subtree has values <= root, or strictly <. Clarify with the interviewer.

4. **Delete with two children — choosing successor vs predecessor** — Both work. The inorder successor (leftmost node in right subtree) is more common. Make sure to properly handle the successor's right child when removing the successor.

5. **Returning wrong root after modification** — Delete and trim operations may change the root of the tree. Always return the new root from recursive calls and update parent pointers accordingly.

6. **Not leveraging the BST property** — If you're doing O(n) work on a BST where O(log n) is possible, you're not using the ordering. Search, LCA, floor, ceiling — all should be O(h), not O(n).

## Key Takeaways

- The BST property (left < root < right for all nodes) enables O(log n) search, insert, and delete — but only when balanced.
- Inorder traversal of a BST produces sorted output — this property is the basis for validation, kth element, and iterator problems.
- BST validation requires enforcing constraints from all ancestors, not just the immediate parent. Use a `(min, max)` range.
- For guaranteed O(log n), use self-balancing BSTs (AVL, Red-Black). Plain BSTs can degrade to O(n).
- Most BST interview problems test whether you can exploit the ordering property to do better than O(n).
