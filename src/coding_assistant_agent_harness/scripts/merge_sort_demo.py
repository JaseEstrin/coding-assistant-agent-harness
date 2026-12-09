"""
Merge Sort Implementation with Temporary Variables

This script demonstrates the merge sort algorithm using temporary variables
to store intermediate values during the merge process.
"""

def merge_sort(arr):
    """
    Sort an array using the merge sort algorithm.
    
    Args:
        arr: List of comparable elements
        
    Returns:
        Sorted list in ascending order
    """
    if len(arr) <= 1:
        return arr
    
    # Divide the array into two halves
    mid = len(arr) // 2
    left_half = arr[:mid]
    right_half = arr[mid:]
    
    # Recursively sort both halves
    left_sorted = merge_sort(left_half)
    right_sorted = merge_sort(right_half)
    
    # Merge the sorted halves using temporary variables
    return merge(left_sorted, right_sorted)

def merge(left, right):
    """
    Merge two sorted arrays using temporary variables.
    
    Args:
        left: First sorted array
        right: Second sorted array
        
    Returns:
        Merged sorted array
    """
    # Create temporary variables for indices
    i = 0  # Index for left array
    j = 0  # Index for right array
    k = 0  # Index for merged array
    
    # Create a temporary array to store the merged result
    temp_result = [0] * (len(left) + len(right))
    
    # Compare elements from both arrays and merge them in sorted order
    while i < len(left) and j < len(right):
        # Temporary variable to store current element from left array
        temp_left_element = left[i]
        
        # Temporary variable to store current element from right array
        temp_right_element = right[j]
        
        # Compare and place the smaller element
        if temp_left_element <= temp_right_element:
            temp_result[k] = temp_left_element
            i += 1
        else:
            temp_result[k] = temp_right_element
            j += 1
        k += 1
    
    # Copy remaining elements from left array (if any)
    while i < len(left):
        # Temporary variable to store remaining element
        temp_remaining = left[i]
        temp_result[k] = temp_remaining
        i += 1
        k += 1
    
    # Copy remaining elements from right array (if any)
    while j < len(right):
        # Temporary variable to store remaining element
        temp_remaining = right[j]
        temp_result[k] = temp_remaining
        j += 1
        k += 1
    
    return temp_result

def demonstrate_merge_sort():
    """Demonstrate the merge sort algorithm with example data."""
    print("Merge Sort Demonstration")
    print("=" * 30)
    
    # Test cases
    test_arrays = [
        [64, 34, 25, 12, 22, 11, 90],
        [5, 2, 4, 6, 1, 3],
        [1],
        [],
        [3, 3, 3, 3],
        [5, 4, 3, 2, 1]
    ]
    
    for i, arr in enumerate(test_arrays, 1):
        print(f"\nTest case {i}:")
        print(f"Original array: {arr}")
        
        # Create a copy to avoid modifying the original
        original_arr = arr.copy()
        sorted_arr = merge_sort(original_arr)
        
        print(f"Sorted array:   {sorted_arr}")

if __name__ == "__main__":
    demonstrate_merge_sort()