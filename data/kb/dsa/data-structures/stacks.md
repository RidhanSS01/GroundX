---
domain: dsa
topic: stacks
title: "Stacks"
level: beginner
tags: [stack, lifo, call-stack]
related: [dsa/arrays, dsa/linked-lists, dsa/queues]
references:
  - https://en.wikipedia.org/wiki/stacks
reviewed: false
last_reviewed: null
---

# Stacks

## What It Is

A stack is a linear data structure that follows the **Last-In, First-Out (LIFO)** principle. The last element added is the first one removed — like a stack of plates. You can only add (push) and remove (pop) from the top.

Stacks are everywhere: function call stacks manage recursion, undo/redo systems use them, compilers use them for expression parsing, and browsers use them for back-button history.

## How It Works

A stack supports three core operations:

- **push(x):** Add element x to the top.
- **pop():** Remove and return the top element.
- **peek() / top():** Return the top element without removing it.

**Example walkthrough:**

```
push(1): [1]          <- top is 1
push(2): [1, 2]       <- top is 2
push(3): [1, 2, 3]    <- top is 3
pop():   [1, 2]       <- returns 3, top is now 2
peek():  [1, 2]       <- returns 2, stack unchanged
pop():   [1]          <- returns 2, top is now 1
```

**Implementation options:**

1. **Array-based:** Use a dynamic array. Push appends to end, pop removes from end. Both O(1). This is the standard approach — Python's `list`, Java's `ArrayDeque`.
2. **Linked list-based:** Push and pop at the head. Both O(1). No resizing needed, but more memory overhead per element due to node pointers.

In practice, array-based stacks are preferred because of better cache locality.

## Time & Space Complexity

| Operation | Complexity | Why |
|---|---|---|
| Push | O(1) | Append to end of array or insert at head of linked list |
| Pop | O(1) | Remove from end of array or head of linked list |
| Peek/Top | O(1) | Read last element of array or head of linked list |
| Search | O(n) | Must pop elements (or break abstraction and iterate) |
| Size | O(1) | Maintained as a counter |

**Space:** O(n) for n elements.

## When to Use

- **Matching pairs** — parentheses, brackets, tags. Push opening symbols, pop when closing symbol matches.
- **Processing in reverse order** — stacks naturally reverse sequences. Useful for reversing strings, reversing linked lists iteratively, or processing elements in reverse.
- **Tracking state that can be "undone"** — each push records state, each pop reverts to the previous state. Undo/redo, backtracking, DFS.
- **Expression evaluation** — converting infix to postfix, evaluating postfix expressions.
- **Monotonic relationships** — finding next greater/smaller elements, calculating areas/volumes with constraints.

**Use a queue instead when:** you need FIFO ordering (BFS, task scheduling).
**Use a deque instead when:** you need access to both ends.

## Common Patterns & Problems

### Valid Parentheses
Given a string of `(){}[]`, determine if it's valid (every open bracket has a matching close bracket in the correct order).
- **Approach:** Push opening brackets. On closing bracket, check if top matches. If stack is empty at end and no mismatches, it's valid.
- **Complexity:** O(n) time, O(n) space.
- **Variations:** Minimum additions to make valid, longest valid parentheses (uses stack with indices).

### Monotonic Stack
A stack that maintains elements in sorted (increasing or decreasing) order. This is the most powerful stack pattern for interviews.

**Next Greater Element:** For each element, find the first element to its right that is greater.
- Traverse right to left. While stack is non-empty and top <= current, pop. The answer for current is the stack's top (or -1 if empty). Push current.
- O(n) time — each element is pushed and popped at most once.

**Next Smaller Element:** Same idea but maintain a decreasing stack (pop while top >= current).

**Applications of monotonic stack:**
- **Daily Temperatures:** For each day, how many days until a warmer temperature? Next greater element pattern.
- **Stock Span:** How many consecutive days before today had a price <= today's price? Monotonic decreasing stack with indices.
- **Largest Rectangle in Histogram:** For each bar, find how far it extends left and right. Use a stack to find the next and previous smaller elements. O(n).
- **Trapping Rain Water:** Can be solved with a monotonic stack by tracking bars and computing trapped water when a taller bar is found.

### Expression Evaluation
- **Infix to Postfix (Shunting Yard):** Use a stack for operators. Pop operators with higher or equal precedence before pushing current operator. O(n).
- **Evaluate Postfix:** Push operands. On operator, pop two operands, apply operator, push result. O(n).
- **Basic Calculator:** Handle `+`, `-`, `(`, `)`. Use a stack to save the running result and sign before entering parentheses.

### Min Stack
Design a stack that supports `push`, `pop`, `top`, and `getMin` all in O(1).
- **Approach:** Maintain a second stack (or encode in the same stack) that tracks the current minimum. On push, push to min stack if new element <= current min. On pop, pop from min stack if popped element equals current min.
- **Complexity:** O(1) for all operations. O(n) extra space.

### Stack-based DFS and Backtracking
The function call stack naturally handles DFS recursion. For iterative DFS, use an explicit stack.
- **Iterative DFS on a graph:** Push start node. While stack not empty, pop node, process it, push unvisited neighbors.
- **Iterative tree traversals:** Inorder, preorder, and postorder can all be done iteratively with a stack. Preorder is simplest (push right child first, then left). Inorder requires tracking "go left until null, then process and go right."

### Decode String
Given `"3[a2[c]]"`, return `"accaccacc"`.
- Use a stack to store the current string and repeat count before entering a bracket. On `]`, pop the count and previous string, repeat the current string count times, append to previous string.
- O(n * max_expansion) time.

## Common Mistakes

1. **Popping from an empty stack** — Always check `if stack` (or `!stack.isEmpty()`) before calling `pop()` or `peek()`. This is the most common stack bug.

2. **Wrong monotonic stack direction** — Confusing when to use an increasing vs decreasing stack. Think about what you're looking for: next greater uses a decreasing stack (from top to bottom), next smaller uses an increasing stack.

3. **Forgetting to process remaining stack elements** — After traversing the array, elements left in the stack often represent items with no next greater/smaller element. Set their answer to -1 or a default.

4. **Using a stack when a simpler counter suffices** — For problems like "valid parentheses with only one type of bracket," you don't need a stack — a counter works. Stacks are needed when you must match *which* bracket opened.

5. **Index vs value confusion in monotonic stack** — Often you need to push indices (not values) to compute distances or spans. Confusing the two leads to wrong answers.

## Key Takeaways

- Stacks enforce LIFO order — push and pop are both O(1). Use them when the most recent item is the most relevant.
- The monotonic stack pattern is critical for interviews: it solves next greater/smaller element problems in O(n) by ensuring each element is pushed and popped at most once.
- Valid parentheses, expression evaluation, and decode string are classic stack problems — recognize the pattern of "save context, process nested structure, restore context."
- An explicit stack can replace recursion, converting recursive DFS or backtracking into iterative solutions with controlled stack depth.
- Always guard against empty stack operations and be clear about whether you're storing indices or values.
