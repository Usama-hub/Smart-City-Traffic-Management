"""Manually implemented FIFO queue using linked nodes.

A Queue keeps two pointers:
    front -> node to be removed next (oldest)
    rear  -> node added most recently (newest)

Complexities:
    enqueue   : O(1)
    dequeue   : O(1)
    is_empty  : O(1)
    size      : O(1)
"""


class QueueNode:
    """One linked node of the queue."""

    def __init__(self, value):
        self.value = value
        self.next = None


class Queue:
    """Linked FIFO queue. dequeue() returns None when the queue is empty."""

    def __init__(self):
        self.front = None
        self.rear = None
        self._size = 0

    def enqueue(self, value):
        """Add a value at the rear of the queue (O(1))."""
        node = QueueNode(value)
        if self.rear is None:
            # Queue was empty: the new node is both front and rear.
            self.front = node
            self.rear = node
        else:
            self.rear.next = node
            self.rear = node
        self._size += 1

    def dequeue(self):
        """Remove and return the front value (O(1)); None if the queue is empty."""
        if self.front is None:
            return None
        node = self.front
        self.front = node.next
        if self.front is None:
            # Last node removed: reset the rear pointer too.
            self.rear = None
        node.next = None
        self._size -= 1
        return node.value

    def peek(self):
        """Return the front value without removing it."""
        if self.front is None:
            return None
        return self.front.value

    def is_empty(self):
        return self._size == 0

    def size(self):
        return self._size

    def to_list(self):
        """Return all values from front to rear (for display / testing)."""
        items = []
        node = self.front
        while node is not None:
            items.append(node.value)
            node = node.next
        return items
