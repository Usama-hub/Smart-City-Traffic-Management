"""Manually implemented binary min-heap used as a priority queue.

The smallest priority is always at index 0 (the root of the heap).
Each heap entry is stored as (priority, insertion_order, item) so that
items with equal priority are served in FIFO order and never compared
with each other.

Complexities:
    push  : O(log N)
    pop   : O(log N)
    peek  : O(1)
    is_empty : O(1)
"""


class MinHeap:
    """Binary min-heap priority queue."""

    def __init__(self):
        self.heap = []
        self._counter = 0

    def is_empty(self):
        return len(self.heap) == 0

    def size(self):
        return len(self.heap)

    def clear(self):
        self.heap = []

    def push(self, item, priority):
        """Insert an item with the given priority (O(log N))."""
        entry = (priority, self._counter, item)
        self._counter += 1
        self.heap.append(entry)
        self._sift_up(len(self.heap) - 1)

    def peek(self):
        """Return the item with the smallest priority (O(1))."""
        if not self.heap:
            raise IndexError("peek from empty priority queue")
        return self.heap[0][2]

    def peek_priority(self):
        """Return the smallest priority without removing it."""
        if not self.heap:
            raise IndexError("peek from empty priority queue")
        return self.heap[0][0]

    def pop(self):
        """Remove and return the item with the smallest priority (O(log N))."""
        return self.pop_with_priority()[0]

    def pop_with_priority(self):
        """Remove and return (item, priority) of the smallest entry (O(log N))."""
        if not self.heap:
            raise IndexError("pop from empty priority queue")
        top = self.heap[0]
        last = self.heap.pop()
        if self.heap:
            self.heap[0] = last
            self._sift_down(0)
        return top[2], top[0]

    def _comes_before(self, i, j):
        """True when heap entry i must be served before entry j."""
        a = self.heap[i]
        b = self.heap[j]
        if a[0] != b[0]:
            return a[0] < b[0]
        return a[1] < b[1]

    def _sift_up(self, index):
        while index > 0:
            parent = (index - 1) // 2
            if self._comes_before(index, parent):
                self.heap[index], self.heap[parent] = self.heap[parent], self.heap[index]
                index = parent
            else:
                break

    def _sift_down(self, index):
        n = len(self.heap)
        while True:
            left = 2 * index + 1
            right = left + 1
            smallest = index
            if left < n and self._comes_before(left, smallest):
                smallest = left
            if right < n and self._comes_before(right, smallest):
                smallest = right
            if smallest == index:
                break
            self.heap[index], self.heap[smallest] = self.heap[smallest], self.heap[index]
            index = smallest
