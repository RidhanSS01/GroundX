# Sorting Algorithms

Sorting is the process of arranging elements in a specific order, typically ascending or descending. Sorting is fundamental in computer science because many algorithms require sorted data as input, and sorted data enables efficient searching.

## Comparison-Based Sorting

### Bubble Sort

Repeatedly steps through the list, compares adjacent elements, and swaps them if they are in the wrong order. The pass through the list is repeated until the list is sorted.

- **Time:** O(n²) average and worst case, O(n) best case (already sorted).
- **Space:** O(1).
- **Stable:** Yes.
- **Use case:** Educational purposes, tiny datasets.

### Selection Sort

Finds the minimum element from the unsorted portion and moves it to the beginning. Repeats for each position.

- **Time:** O(n²) in all cases.
- **Space:** O(1).
- **Stable:** No (can be made stable).
- **Use case:** When memory writes are expensive (makes at most n swaps).

### Insertion Sort

Builds the sorted array one item at a time by inserting each new element into its correct position among the already-sorted elements.

- **Time:** O(n²) average and worst, O(n) best case.
- **Space:** O(1).
- **Stable:** Yes.
- **Use case:** Small datasets, nearly sorted arrays, online sorting (data arrives one element at a time).

### Merge Sort

Divides the array into two halves, recursively sorts each half, then merges the two sorted halves.

- **Time:** O(n log n) in all cases.
- **Space:** O(n) for the merge step.
- **Stable:** Yes.
- **Use case:** When stability is required, linked lists (merge is O(1) space for linked lists), external sorting for large files.

### Quick Sort

Picks a pivot element, partitions the array so that elements less than the pivot come before it and elements greater come after, then recursively sorts the partitions.

- **Time:** O(n log n) average, O(n²) worst case (bad pivot choice).
- **Space:** O(log n) for recursion stack.
- **Stable:** No.
- **Use case:** General-purpose sorting, most standard library implementations use a variant of quicksort.

### Heap Sort

Builds a max-heap from the array, then repeatedly extracts the maximum element and places it at the end.

- **Time:** O(n log n) in all cases.
- **Space:** O(1).
- **Stable:** No.
- **Use case:** When O(n log n) worst-case is needed with O(1) space.

## Non-Comparison-Based Sorting

These algorithms break the O(n log n) lower bound by not comparing elements directly.

### Counting Sort

Counts occurrences of each value and uses arithmetic to determine positions.

- **Time:** O(n + k) where k is the range of values.
- **Space:** O(k).
- **Stable:** Yes.
- **Use case:** Small range of integer values.

### Radix Sort

Sorts numbers digit by digit, from least significant to most significant, using a stable sort (like counting sort) at each digit.

- **Time:** O(d * (n + k)) where d is number of digits, k is the base.
- **Space:** O(n + k).
- **Stable:** Yes.
- **Use case:** Large datasets of integers or fixed-length strings.

## Sorting Algorithm Comparison

| Algorithm      | Best     | Average    | Worst      | Space  | Stable |
|---------------|----------|-----------|------------|--------|--------|
| Bubble Sort    | O(n)     | O(n²)    | O(n²)     | O(1)   | Yes    |
| Selection Sort | O(n²)   | O(n²)    | O(n²)     | O(1)   | No     |
| Insertion Sort | O(n)     | O(n²)    | O(n²)     | O(1)   | Yes    |
| Merge Sort     | O(n log n)| O(n log n)| O(n log n)| O(n)   | Yes    |
| Quick Sort     | O(n log n)| O(n log n)| O(n²)    | O(log n)| No    |
| Heap Sort      | O(n log n)| O(n log n)| O(n log n)| O(1)   | No     |
| Counting Sort  | O(n+k)   | O(n+k)   | O(n+k)    | O(k)   | Yes    |
| Radix Sort     | O(dn)    | O(dn)    | O(dn)     | O(n+k) | Yes    |

## Choosing a Sorting Algorithm

- **Small arrays (n < 50):** Insertion sort — low overhead, fast for small n.
- **General purpose:** Quicksort (with median-of-three pivot) or Timsort (hybrid used by Python and Java).
- **Stability required:** Merge sort or Timsort.
- **Memory constrained:** Heap sort (in-place, O(1) extra space).
- **Integer data with small range:** Counting sort or radix sort.
- **Nearly sorted data:** Insertion sort or Timsort — both run in O(n) for nearly sorted input.

Most modern language standard libraries use hybrid algorithms: Python uses Timsort (merge sort + insertion sort), C++ uses Introsort (quicksort + heap sort + insertion sort), and Java uses dual-pivot quicksort for primitives and Timsort for objects.
