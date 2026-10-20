---
domain: dsa
topic: trees-binary
title: "Binary Trees"
level: beginner
tags: [binary-tree, traversal, inorder, preorder, postorder]
related: [dsa/trees-bst, dsa/trees-advanced, dsa/recursion-backtracking]
references:
  - https://en.wikipedia.org/wiki/trees_binary
reviewed: false
last_reviewed: null
---

# Binary Trees

## What It Is

A binary tree is a hierarchical data structure where each node has at most two children, called the left child and right child. The topmost node is the root. Nodes with no children are called leaves.

Binary trees are the foundation for many advanced structures — BSTs, heaps, segment trees, expression trees, and more. Understanding binary tree traversals and recursive thinking is essential for interviews.

**Key terminology:**
- **Root:** The topmost node (no parent).
- **Leaf:** A node with no children.
- **Depth of a node:** Number of edges from root to that node. Root has depth 0.
- **Height of a node:** Number of edges on the longest path from that node to a leaf. Leaves have height 0.
- **Height of the tree:** Height of the root.
- **Complete binary tree:** Every level is fully filled except possibly the last, which is filled from left to right.
- **Full binary tree:** Every node has either 0 or 2 children.
- **Perfect binary tree:** All internal nodes have 2 children and all leaves are at the same level. Has exactly 2^(h+1) - 1 nodes.
- **Balanced binary tree:** The height difference between left and right subtrees of every node is at most 1.

## How It Works

A binary tree with values `[1, 2, 3, 4, 5]`:

```
        1          <- root (depth 0, height 2)
       / \
      2   3        <- depth 1
     / \
    4   5          <- leaves (depth 2, height 0)
```

### Traversals

There are four standard ways to visit every node. The first three are depth-first (use a stack / recursion), the fourth is breadth-first (uses a queue).

**Inorder (Left, Root, Right):**
Visit left subtree, then root, then right subtree.
For the tree above: `4, 2, 5, 1, 3`
Key property: Inorder traversal of a BST produces sorted output.

**Preorder (Root, Left, Right):**
Visit root first, then left subtree, then right subtree.
For the tree above: `1, 2, 4, 5, 3`
Use case: Serializing a tree (the root comes first, so you can reconstruct the structure).

**Postorder (Left, Right, Root):**
Visit left subtree, right subtree, then root.
For the tree above: `4, 5, 2, 3, 1`
Use case: Deleting a tree (delete children before parent), evaluating expression trees.

**Level-order (BFS):**
Visit nodes level by level, left to right.
For the tree above: `1, 2, 3, 4, 5`
Uses a queue. Enqueue root, then repeatedly dequeue a node, process it, and enqueue its children.

### Recursive structure

Almost every binary tree algorithm exploits this pattern:

```
def solve(node):
    if node is None:
        return base_case
    left_result = solve(node.left)
    right_result = solve(node.right)
    return combine(left_result, right_result, node.val)
```

This "solve left, solve right, combine" pattern is the backbone of tree problem-solving.

## Time & Space Complexity

| Operation | Complexity | Why |
|---|---|---|
| Traversal (any order) | O(n) time | Visit every node once |
| Search (general binary tree) | O(n) | Must potentially visit every node |
| Insert | O(n) | Must find correct position (no ordering guarantee) |
| Height calculation | O(n) | Must visit every node |
| Level-order traversal | O(n) time, O(w) space | w = max width of tree |
| DFS traversal (recursive) | O(n) time, O(h) space | h = height (call stack depth) |

**Space for traversals:**
- Recursive DFS: O(h) call stack, where h is height. Best case O(log n) for balanced, worst case O(n) for skewed.
- Iterative DFS with explicit stack: Same O(h).
- BFS (level-order): O(w) where w is the maximum width. For a complete tree, the last level has n/2 nodes, so O(n).

## When to Use

Binary trees appear constantly in interviews. You rarely "choose" to use a binary tree — the problem gives you one. The real decision is which technique to apply:

- **Use DFS (recursion)** when: the problem involves paths from root to leaf, subtree properties, or tree structure questions.
- **Use BFS** when: the problem involves level-by-level processing, finding the shortest path in a tree, or right/left side views.
- **Use iterative traversal** when: you need to control traversal precisely (e.g., Morris traversal for O(1) space, or when recursion depth might overflow).

## Common Patterns & Problems

### Height and Depth
- **Maximum Depth:** `return max(depth(left), depth(right)) + 1`. Base case: null node returns 0. O(n).
- **Minimum Depth:** Shortest path from root to a leaf. Careful: a node with one child is not a leaf — don't count it. BFS can find this efficiently by stopping at the first leaf.
- **Balanced Binary Tree:** A tree is balanced if for every node, `abs(height(left) - height(right)) <= 1`. Compute heights bottom-up to avoid redundant computation. O(n).

### Path Problems
- **Root-to-Leaf Path Sum:** Does any root-to-leaf path sum to a target? Subtract node value from target at each step. If leaf has value == remaining target, return true. O(n).
- **All Root-to-Leaf Paths:** Maintain a current path list. Add current node. If leaf, record path. Backtrack (remove current node) after recursive calls. O(n).
- **Maximum Path Sum (any path):** A path can start and end at any node. At each node, compute: max path through left + node, max path through right + node, or just the node. Update global max when combining left + node + right. O(n).
- **Diameter of Binary Tree:** Longest path between any two nodes (may not pass through root). At each node, compute left height + right height. Track maximum. O(n).

### Structural Problems
- **Same Tree:** Two trees are identical if their roots are equal and left/right subtrees are identical. O(n).
- **Symmetric Tree:** A tree is symmetric if the left subtree is a mirror of the right subtree. Compare left.left with right.right and left.right with right.left. O(n).
- **Invert Binary Tree:** Swap left and right children at every node. Recursive: invert left, invert right, swap. O(n).
- **Subtree of Another Tree:** For each node in the main tree, check if the subtree rooted there matches the given tree. O(n * m) naive, O(n + m) with serialization + string matching.

### Construction Problems
- **Build tree from Inorder + Preorder:** Preorder's first element is root. Find it in inorder to determine left/right subtree boundaries. Recurse. O(n) with hash map for index lookup.
- **Build tree from Inorder + Postorder:** Same idea, but root is last element of postorder. Build right subtree before left.
- **Serialize / Deserialize:** Convert tree to a string (preorder with null markers) and reconstruct. BFS serialization is also common.

### Lowest Common Ancestor (LCA)
- **In a general binary tree:** If both p and q are found in the left subtree, LCA is in the left. If both in the right, LCA is in the right. If one is in each, current node is the LCA. O(n).
- **In a BST:** If both values < root, go left. If both > root, go right. Otherwise, root is the LCA. O(h).

### Views
- **Right Side View:** BFS, take the last node of each level. Or DFS visiting right before left, taking the first node at each new depth.
- **Left Side View:** Mirror of right side view.
- **Top View / Bottom View:** Use horizontal distance from root. BFS with horizontal distance tracking.

## Common Mistakes

1. **Forgetting the base case** — Every recursive function must handle `node is None`. This is the most common source of null pointer exceptions in tree code.

2. **Confusing height vs depth** — Depth increases downward from root. Height increases upward from leaves. A tree with one node has height 0 (or 1, depending on convention — clarify with interviewer).

3. **Not considering skewed trees** — A tree can degenerate into a linked list (all left children or all right children). Height becomes O(n), and recursion can cause stack overflow. Consider iterative solutions for production code.

4. **Wrong base case for leaf operations** — A leaf is a node with no children. A node with one child is NOT a leaf. In minimum depth problems, returning 0 for a null child of a one-child node gives wrong results.

5. **Modifying global state incorrectly in recursion** — Using a global variable for max path sum is fine, but if you use a mutable list for path tracking, remember to backtrack (remove the last element) after recursive calls.

6. **Traversal order confusion** — Inorder is Left-Root-Right, Preorder is Root-Left-Right, Postorder is Left-Right-Root. A mnemonic: the name tells you where the Root goes (in the middle, before, or after).

## Key Takeaways

- Binary tree problems are almost always solved with recursion following the "solve left, solve right, combine" pattern.
- Know all four traversals cold: inorder, preorder, postorder, and level-order. Each has specific use cases.
- The most common interview patterns are: height/depth calculations, path sum problems, structural comparison (same/symmetric/invert), and LCA.
- Recursive solutions use O(h) space on the call stack — in the worst case (skewed tree), this is O(n).
- For level-specific problems (right side view, zigzag, level averages), use BFS with explicit level tracking.
