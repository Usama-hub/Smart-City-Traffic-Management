"""Manually implemented singly linked list that stores vehicle records.

The list keeps both a head pointer and a tail pointer so that inserting at
the end is O(1). Duplicate vehicle IDs are rejected.

Complexities:
    insert  : O(N) because the duplicate ID check searches the list
              (appending itself is O(1) thanks to the tail pointer)
    search  : O(N)
    delete  : O(N)
"""


class VehicleNode:
    """One node of the singly linked list."""

    def __init__(self, vehicle):
        self.vehicle = vehicle
        self.next = None


class VehicleList:
    """Singly linked list of vehicle records."""

    def __init__(self):
        self.head = None
        self.tail = None
        self._size = 0

    def insert(self, vehicle):
        """Append a vehicle at the tail. Returns False for a duplicate vehicle ID."""
        if self.search(vehicle.id) is not None:
            return False
        node = VehicleNode(vehicle)
        if self.tail is None:
            # Empty list: the new node is both head and tail.
            self.head = node
            self.tail = node
        else:
            self.tail.next = node
            self.tail = node
        self._size += 1
        return True

    def search(self, vehicle_id):
        """Return the vehicle record with this ID, or None (O(N))."""
        node = self.head
        while node is not None:
            if node.vehicle.id == vehicle_id:
                return node.vehicle
            node = node.next
        return None

    def delete(self, vehicle_id):
        """Remove the vehicle with this ID. Returns True if it was found."""
        prev = None
        node = self.head
        while node is not None:
            if node.vehicle.id == vehicle_id:
                if prev is None:
                    self.head = node.next
                else:
                    prev.next = node.next
                if node is self.tail:
                    self.tail = prev
                node.next = None
                self._size -= 1
                return True
            prev = node
            node = node.next
        return False

    def display(self):
        """Return one readable line per vehicle, from head to tail."""
        lines = []
        node = self.head
        while node is not None:
            v = node.vehicle
            lines.append(f"{v.id} | {v.vtype} | {v.origin} -> {v.destination} | {v.state}")
            node = node.next
        return lines

    def to_list(self):
        """Return the vehicle records as a normal Python list (for loops in the simulation)."""
        items = []
        node = self.head
        while node is not None:
            items.append(node.vehicle)
            node = node.next
        return items

    def is_empty(self):
        return self._size == 0

    def size(self):
        return self._size

    def clear(self):
        self.head = None
        self.tail = None
        self._size = 0
