def merge_sort(arr):
    """
    Sorts an array using the merge sort algorithm with temporary variables.
    
    Args:
        arr: List of comparable elements
        
    Returns:
        A new sorted list
    """
    # Base case: arrays with 0 or 1 element are already sorted
    if len(arr) <= 1:
        return arr
    
    # Split the array into two halves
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
    Merges two sorted arrays into one sorted array using temporary variables.
    
    Args:
        left: First sorted list
        right: Second sorted list
        
    Returns:
        A merged sorted list
    """
    # Temporary variables for indices and result
    i = 0  # Index for left array
    j = 0  # Index for right array
    k = 0  # Index for result array
    
    # Create a temporary result array with the combined size
    result = [0] * (len(left) + len(right))
    
    # Compare elements from both arrays and merge them in sorted order
    while i < len(left) and j < len(right):
        # Temporary variable to store comparison result
        temp_left = left[i]
        temp_right = right[j]
        
        if temp_left <= temp_right:
            result[k] = temp_left
            i += 1
        else:
            result[k] = temp_right
            j += 1
        k += 1
    
    # Copy remaining elements from left array (if any)
    while i < len(left):
        # Temporary variable to store remaining element
        temp_element = left[i]
        result[k] = temp_element
        i += 1
        k += 1
    
    # Copy remaining elements from right array (if any)
    while j < len(right):
        # Temporary variable to store remaining element
        temp_element = right[j]
        result[k] = temp_element
        j += 1
        k += 1
    
    return result


# Example usage
if __name__ == "__main__":
    # Test with an unsorted array
    test_array = [64, 34, 25, 12, 22, 11, 90]
    print("Original array:", test_array)
    
    sorted_array = merge_sort(test_array)
    print("Sorted array:", sorted_array)
    
    # Test with edge cases
    print("Empty array:", merge_sort([]))
    print("Single element:", merge_sort([42]))
    print("Already sorted:", merge_sort([1, 2, 3, 4, 5]))
    print("Reverse sorted:", merge_sort([5, 4, 3, 2, 1]))