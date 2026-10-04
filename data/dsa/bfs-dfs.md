# BFS and DFS — Graph Traversal Algorithms

Breadth-First Search (BFS) and Depth-First Search (DFS) are two fundamental algorithms for traversing or searching through graphs and trees. They differ in the order they visit nodes.

## Breadth-First Search (BFS)

BFS explores all neighbors of the current node before moving to the next level. It uses a queue (FIFO) data structure.

### How BFS Works

1. Start at a source node. Mark it as visited and add it to a queue.
2. Dequeue a node from the front of the queue.
3. Visit all unvisited neighbors of this node, mark them as visited, and add them to the queue.
4. Repeat steps 2-3 until the queue is empty.

### BFS Properties

- **Time Complexity:** O(V + E) where V is vertices and E is edges.
- **Space Complexity:** O(V) for the queue and visited set.
- **Guarantees shortest path** in unweighted graphs.
- Visits nodes level by level.

### BFS Use Cases

- Finding the shortest path in an unweighted graph.
- Level-order traversal of a tree.
- Finding all connected components.
- Web crawlers (explore pages at distance 1, then distance 2, etc.).
- Social network features like "people you may know" (friends of friends).

## Depth-First Search (DFS)

DFS explores as far as possible along each branch before backtracking. It uses a stack (LIFO) — either explicitly or via recursion.

### How DFS Works

1. Start at a source node. Mark it as visited.
2. For each unvisited neighbor, recursively apply DFS.
3. When all neighbors are visited, backtrack to the previous node.

### DFS Properties

- **Time Complexity:** O(V + E).
- **Space Complexity:** O(V) for the recursion stack and visited set.
- Does NOT guarantee shortest path.
- Explores deep paths first.

### DFS Variations

- **Pre-order:** Process the node before its children. Used for copying trees or prefix expressions.
- **In-order:** Process left child, then node, then right child. Produces sorted output for BSTs.
- **Post-order:** Process children before the node. Used for deleting trees or postfix expressions.

### DFS Use Cases

- Detecting cycles in a graph.
- Topological sorting (ordering tasks with dependencies).
- Finding strongly connected components.
- Solving mazes and puzzles.
- Path finding when you need any path, not necessarily the shortest.

## BFS vs DFS Comparison

| Property           | BFS              | DFS              |
|-------------------|------------------|------------------|
| Data structure     | Queue            | Stack/Recursion  |
| Order              | Level by level   | Branch by branch  |
| Shortest path      | Yes (unweighted) | No               |
| Memory usage       | Can be high (wide graphs) | Can be high (deep graphs) |
| Complete           | Yes              | Yes (finite)     |
| Best for           | Shortest path    | Exhaustive search |

## Common Interview Problems

- **Number of Islands:** Use BFS or DFS to flood-fill each island. Count how many times you start a new traversal.
- **Clone Graph:** BFS with a hash map from original to cloned node.
- **Course Schedule (Topological Sort):** DFS-based cycle detection and ordering.
- **Word Ladder:** BFS from start word to end word, changing one letter at a time.
- **Binary Tree Level Order Traversal:** BFS, collecting nodes at each level into separate lists.

## Choosing Between BFS and DFS

Use BFS when you need the shortest path or want to explore nodes closest to the source first. Use DFS when you need to explore all possible paths, detect cycles, or when the solution is likely far from the root. For trees, the choice often depends on whether you want level-order (BFS) or depth-order (DFS) traversal.
