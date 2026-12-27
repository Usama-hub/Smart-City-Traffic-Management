"""Weighted city road network stored as adjacency lists.

Each vertex is a city location ID. Each edge is a Road object that stores
distance, travel time, traffic density and status (Open / Closed).

The same Road object is stored in the adjacency list of both endpoints, so
closing or reopening a road immediately changes the graph for Dijkstra.

Space complexity: O(V + E) - one list per vertex plus two entries per road.
"""

# Congestion thresholds (configurable demonstration values).
LOW_DENSITY = 0.40
HIGH_DENSITY = 0.75

# Every 1.0 of density adds 150% to the free-flow travel time estimate.
CONGESTION_TIME_FACTOR = 1.5

# Base city speed used to convert distance (km) into free-flow time (min).
DEFAULT_BASE_SPEED_KMH = 30.0

# Road-work / condition factors cycled by the "UPDATE TRAVEL TIME" control.
TIME_FACTORS = [1.0, 1.25, 1.5, 1.75, 2.0, 0.75]


class Road:
    """An undirected road between two city locations."""

    def __init__(self, road_id, name, u, v, distance_km, capacity,
                 length_px=0.0, base_speed_kmh=DEFAULT_BASE_SPEED_KMH):
        if distance_km <= 0:
            raise ValueError(f"Road {road_id}: distance must be positive")
        if capacity <= 0:
            raise ValueError(f"Road {road_id}: capacity must be positive")
        self.road_id = road_id
        self.name = name
        self.u = u
        self.v = v
        self.distance_km = float(distance_km)
        self.capacity = int(capacity)
        self.length_px = float(length_px) if length_px else float(distance_km) * 100.0
        self.base_speed_kmh = float(base_speed_kmh)

        # Static / operator-controlled state.
        self.status = "Open"          # "Open" or "Closed"
        self.background_load = 0      # extra background vehicles added by UPDATE DENSITY
        self.time_factor = 1.0        # road-work factor changed by UPDATE TRAVEL TIME

        # Live simulation state (recomputed by the simulation every step).
        self.vehicles_on = 0

    def other(self, node_id):
        """Return the opposite endpoint of this road."""
        if node_id == self.u:
            return self.v
        if node_id == self.v:
            return self.u
        raise ValueError(f"Road {self.road_id} does not touch location {node_id}")

    def is_open(self):
        return self.status == "Open"

    def base_time_min(self):
        """Free-flow travel time in minutes (distance / base speed)."""
        return (self.distance_km / self.base_speed_kmh) * 60.0

    def density(self):
        """Traffic density = vehicles on the road / road capacity."""
        return (self.vehicles_on + self.background_load) / float(self.capacity)

    def estimated_time_min(self):
        """Estimated travel time in minutes. Never negative; rises with density."""
        return self.base_time_min() * self.time_factor * (1.0 + CONGESTION_TIME_FACTOR * self.density())

    def congestion_level(self):
        """Return 'Low', 'Medium', 'High' or 'Closed'."""
        if self.status == "Closed":
            return "Closed"
        d = self.density()
        if d < LOW_DENSITY:
            return "Low"
        if d < HIGH_DENSITY:
            return "Medium"
        return "High"

    def reset_conditions(self):
        """Restore operator-controlled road conditions to defaults."""
        self.background_load = 0
        self.time_factor = 1.0


class Graph:
    """Weighted undirected graph stored as an adjacency list."""

    def __init__(self):
        self.adj = {}      # node_id -> list of Road objects touching that node
        self.roads = {}    # road_id -> Road object (fast lookup)

    def add_node(self, node_id):
        """Add a location. Returns False if it already exists."""
        if node_id in self.adj:
            return False
        self.adj[node_id] = []
        return True

    def has_node(self, node_id):
        return node_id in self.adj

    def add_road(self, road):
        """Insert a road into both endpoint adjacency lists."""
        if road.road_id in self.roads:
            raise ValueError(f"Duplicate road ID: {road.road_id}")
        if road.u not in self.adj or road.v not in self.adj:
            raise ValueError(f"Road {road.road_id}: both endpoints must exist in the graph")
        if road.u == road.v:
            raise ValueError(f"Road {road.road_id}: a road cannot connect a location to itself")
        self.roads[road.road_id] = road
        self.adj[road.u].append(road)
        self.adj[road.v].append(road)

    def get_road(self, road_id):
        return self.roads.get(road_id)

    def all_roads(self):
        return list(self.roads.values())

    def all_nodes(self):
        return list(self.adj.keys())

    def node_count(self):
        return len(self.adj)

    def road_count(self):
        return len(self.roads)

    def neighbors(self, node_id, only_open=False):
        """Return [(neighbor_node, road), ...] for a node."""
        result = []
        for road in self.adj.get(node_id, []):
            if only_open and road.status != "Open":
                continue
            result.append((road.other(node_id), road))
        return result

    def close_road(self, road_id):
        """Mark a road as Closed. Returns False for unknown or already closed roads."""
        road = self.roads.get(road_id)
        if road is None or road.status == "Closed":
            return False
        road.status = "Closed"
        return True

    def reopen_road(self, road_id):
        """Mark a road as Open. Returns False for unknown or already open roads."""
        road = self.roads.get(road_id)
        if road is None or road.status == "Open":
            return False
        road.status = "Open"
        return True
