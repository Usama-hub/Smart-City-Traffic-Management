"""Dijkstra's shortest path algorithm using the custom binary min-heap.

Two routing modes are supported:
    "distance" -> minimise total road distance (km)
    "time"     -> minimise total estimated travel time (minutes), which
                  includes live congestion and road-work factors.

Closed roads are never used. Target complexity: O((V + E) log V).
"""

import math

from priority_queue import MinHeap

DISTANCE_MODE = "distance"
TIME_MODE = "time"
VALID_MODES = (DISTANCE_MODE, TIME_MODE)


class RouteResult:
    """Result of a route calculation."""

    def __init__(self, found, message="", start=None, end=None, mode=DISTANCE_MODE):
        self.found = found
        self.message = message
        self.start = start
        self.end = end
        self.mode = mode
        self.path = []               # node IDs from start to end
        self.roads = []              # Road objects in travel order
        self.total_distance_km = 0.0
        self.total_time_min = 0.0

    def path_text(self, names=None):
        """Readable route text such as 'L3 -> L1 -> L4' (or full names)."""
        if names is None:
            return " -> ".join(self.path)
        return " -> ".join(names.get(node, node) for node in self.path)


def _road_weight(road, mode):
    if mode == DISTANCE_MODE:
        return road.distance_km
    weight = road.estimated_time_min()
    return weight if weight > 0 else 0.0


def dijkstra(graph, start, end, mode=DISTANCE_MODE, names=None):
    """Find the shortest/fastest route from start to end.

    Returns a RouteResult. Invalid input (unknown location, same start and
    destination, disconnected network) is reported through result.found and
    result.message instead of crashing.
    """
    if mode not in VALID_MODES:
        raise ValueError(f"Unknown routing mode: {mode}")
    label = names if names is not None else {}

    def name_of(node):
        return label.get(node, node)

    if start not in graph.adj:
        return RouteResult(False, f"Invalid starting location: {name_of(start)}", start, end, mode)
    if end not in graph.adj:
        return RouteResult(False, f"Invalid destination: {name_of(end)}", start, end, mode)
    if start == end:
        return RouteResult(False, "Start and destination are the same location.", start, end, mode)

    distance = {start: 0.0}
    parent_node = {}
    parent_road = {}
    visited = set()

    heap = MinHeap()
    heap.push(start, 0.0)

    while not heap.is_empty():
        node = heap.pop()
        if node in visited:
            continue          # stale heap entry (a shorter distance was found later)
        visited.add(node)
        if node == end:
            break
        base = distance[node]
        for other, road in graph.neighbors(node, only_open=True):
            if road.status != "Open":
                continue
            new_dist = base + _road_weight(road, mode)
            if new_dist < distance.get(other, math.inf):
                distance[other] = new_dist
                parent_node[other] = node
                parent_road[other] = road
                heap.push(other, new_dist)

    if end not in distance:
        return RouteResult(
            False,
            f"No available route from {name_of(start)} to {name_of(end)} (closed roads or disconnected locations).",
            start, end, mode,
        )

    # Walk back through parent pointers to rebuild the path.
    path = [end]
    roads = []
    node = end
    while node != start:
        roads.append(parent_road[node])
        node = parent_node[node]
        path.append(node)
    path.reverse()
    roads.reverse()

    result = RouteResult(True, "Route found.", start, end, mode)
    result.path = path
    result.roads = roads
    result.total_distance_km = sum(road.distance_km for road in roads)
    result.total_time_min = sum(road.estimated_time_min() for road in roads)
    return result
