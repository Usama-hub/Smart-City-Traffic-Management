"""Manually implemented linked stack that keeps recent traffic events.

The newest event is always on top of the stack. The stack has a maximum
size so that event history memory stays bounded during long simulations
(oldest events are dropped when the limit is reached).

Complexities:
    push  : O(1)
    pop   : O(1)
    peek  : O(1)
"""


class StackNode:
    """One linked node of the stack."""

    def __init__(self, value):
        self.value = value
        self.next = None


class EventStack:
    """Linked LIFO stack with an optional maximum size."""

    def __init__(self, max_size=300):
        self.top = None
        self._size = 0
        self.max_size = max_size

    def push(self, value):
        """Push a value on top of the stack (O(1)); trims the oldest entries if full."""
        node = StackNode(value)
        node.next = self.top
        self.top = node
        self._size += 1
        if self.max_size is not None and self._size > self.max_size:
            self._drop_oldest()

    def pop(self):
        """Remove and return the top value; None if the stack is empty."""
        if self.top is None:
            return None
        node = self.top
        self.top = node.next
        node.next = None
        self._size -= 1
        return node.value

    def peek(self):
        """Return the top value without removing it."""
        if self.top is None:
            return None
        return self.top.value

    def is_empty(self):
        return self._size == 0

    def size(self):
        return self._size

    def clear(self):
        self.top = None
        self._size = 0

    def recent(self, count):
        """Return up to `count` newest values (newest first) without changing the stack."""
        result = []
        node = self.top
        while node is not None and len(result) < count:
            result.append(node.value)
            node = node.next
        return result

    def _drop_oldest(self):
        """Remove the bottom node (the oldest event) to keep memory bounded."""
        node = self.top
        for _ in range(self._size - 2):
            node = node.next
        node.next = None
        self._size -= 1
