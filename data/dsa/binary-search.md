# Binary Search

Binary search is a search algorithm that finds the position of a target value within a sorted array. It works by repeatedly dividing the search interval in half. If the target value is less than the middle element, the search continues in the lower half. If the target value is greater than the middle element, the search continues in the upper half. This process repeats until the target is found or the interval is empty.

## How Binary Search Works

1. Start with the full sorted array. Set two pointers: `low` at the beginning and `high` at the end.
2. Calculate the middle index: `mid = (low + high) // 2`.
3. Compare the middle element with the target:
   - If `arr[mid] == target`, return `mid`.
   - If `arr[mid] < target`, set `low = mid + 1` (search the right half).
   - If `arr[mid] > target`, set `high = mid - 1` (search the left half).
4. Repeat until `low > high`, which means the target is not in the array.

## Example

Given the sorted array `[2, 5, 8, 12, 16, 23, 38, 56, 72, 91]` and target `23`:

- Step 1: low=0, high=9, mid=4, arr[4]=16. 16 < 23, so low=5.
- Step 2: low=5, high=9, mid=7, arr[7]=56. 56 > 23, so high=6.
- Step 3: low=5, high=6, mid=5, arr[5]=23. Found! Return 5.

## Time and Space Complexity

- **Time Complexity:** O(log n) — each comparison eliminates half of the remaining elements.
- **Space Complexity:** O(1) for iterative, O(log n) for recursive (due to call stack).

## Comparison with Linear Search

Linear search scans every element one by one, taking O(n) time. Binary search is far more efficient but requires the array to be sorted. For an array of 1 million elements, linear search may need up to 1,000,000 comparisons, while binary search needs at most 20.

## Common Variations

- **Lower Bound:** Find the first position where `arr[i] >= target`.
- **Upper Bound:** Find the first position where `arr[i] > target`.
- **Search in Rotated Sorted Array:** A modified binary search that handles arrays that have been rotated (e.g., `[4,5,6,7,0,1,2]`).
- **Binary Search on Answer:** Used in optimization problems where you binary search on the answer space rather than an array (e.g., finding the minimum capacity to ship packages within D days).

## When to Use Binary Search

Use binary search when:
- The data is sorted (or can be sorted).
- You need O(log n) search time.
- The problem has a monotonic property: if condition is true for value x, it's true for all values greater than x (or less than x).

Binary search is one of the most fundamental algorithms in computer science and appears frequently in coding interviews. It forms the basis for more advanced techniques like binary search trees and divide-and-conquer algorithms.
