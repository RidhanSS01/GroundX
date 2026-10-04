# Linked Lists

A linked list is a linear data structure where elements are stored in nodes, and each node points to the next node in the sequence. Unlike arrays, linked list elements are not stored in contiguous memory locations. Each node contains two parts: the data and a reference (pointer) to the next node.

## Types of Linked Lists

### Singly Linked List

Each node has a `data` field and a `next` pointer. The last node's `next` points to `null`. Traversal is only possible in one direction, from head to tail.

### Doubly Linked List

Each node has `data`, `next`, and `prev` pointers. This allows traversal in both directions. The head's `prev` is `null` and the tail's `next` is `null`.

### Circular Linked List

The last node's `next` points back to the first node, forming a circle. Can be singly or doubly linked. Useful for applications like round-robin scheduling.

## Operations and Complexity

### Insertion

- **At the beginning (prepend):** Create a new node, set its next to the current head, update head. Time: O(1).
- **At the end (append):** Traverse to the last node, set its next to the new node. Time: O(n) for singly linked list, O(1) if you maintain a tail pointer.
- **At a specific position:** Traverse to the node before the desired position, adjust pointers. Time: O(n).

### Deletion

- **From the beginning:** Update head to head.next. Time: O(1).
- **From the end:** Traverse to the second-to-last node, set its next to null. Time: O(n).
- **A specific node:** Find the previous node, set its next to skip the target node. Time: O(n).

### Search

Traverse from head, comparing each node's data. Time: O(n). Unlike arrays, there is no random access — you cannot jump to position i directly.

## Linked Lists vs Arrays

| Operation      | Array   | Linked List |
|---------------|---------|-------------|
| Access by index | O(1)  | O(n)        |
| Insert at start | O(n)  | O(1)        |
| Insert at end   | O(1)* | O(n)**      |
| Delete at start | O(n)  | O(1)        |
| Search          | O(n)  | O(n)        |
| Memory          | Contiguous | Non-contiguous |

*Amortized for dynamic arrays. **O(1) with tail pointer.

## Common Interview Problems

- **Reverse a linked list:** Iteratively change each node's next pointer to point to the previous node. Use three pointers: prev, current, next.
- **Detect a cycle:** Use Floyd's cycle detection (tortoise and hare). Two pointers move at different speeds; if they meet, there's a cycle.
- **Find the middle node:** Use two pointers — slow moves one step, fast moves two steps. When fast reaches the end, slow is at the middle.
- **Merge two sorted lists:** Compare heads of both lists, pick the smaller, advance that list's pointer. Repeat until one list is exhausted.

## When to Use Linked Lists

Use linked lists when:
- You need frequent insertions and deletions at the beginning.
- You don't know the size of the data in advance.
- You don't need random access to elements.
- Memory fragmentation is acceptable.

Avoid linked lists when you need fast random access or cache-friendly traversal, as arrays perform better due to spatial locality.
