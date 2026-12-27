"""Vehicle records and vehicle type specifications.

Vehicle types: Car, Motorcycle, Bus, Truck, Ambulance, Fire Brigade, Rescue Vehicle.

Priority ranks used for emergency preemption requests:
    1 = Ambulance, 2 = Fire Brigade, 3 = Rescue Vehicle, 4 = Ordinary vehicles
"""

EMERGENCY_TYPES = ("Ambulance", "Fire Brigade", "Rescue Vehicle")
ORDINARY_TYPES = ("Car", "Motorcycle", "Bus", "Truck")
SPAWN_WEIGHTS = (50, 25, 10, 15)   # relative spawn chance for ordinary types

# speed: animation speed in map pixels per simulation second
# length / width: size of the drawn shape in pixels
VEHICLE_SPECS = {
    "Car":           {"prefix": "C",    "speed": 50.0, "length": 14, "width": 8,  "rank": 4, "color": (96, 165, 250)},
    "Motorcycle":    {"prefix": "M",    "speed": 58.0, "length": 10, "width": 6,  "rank": 4, "color": (244, 114, 182)},
    "Bus":           {"prefix": "B",    "speed": 42.0, "length": 24, "width": 9,  "rank": 4, "color": (250, 204, 21)},
    "Truck":         {"prefix": "T",    "speed": 40.0, "length": 22, "width": 9,  "rank": 4, "color": (167, 139, 250)},
    "Ambulance":     {"prefix": "AMB",  "speed": 78.0, "length": 18, "width": 9,  "rank": 1, "color": (248, 250, 252)},
    "Fire Brigade":  {"prefix": "FIRE", "speed": 68.0, "length": 22, "width": 10, "rank": 2, "color": (239, 68, 68)},
    "Rescue Vehicle": {"prefix": "RES", "speed": 74.0, "length": 18, "width": 9,  "rank": 3, "color": (251, 146, 60)},
}


class Vehicle:
    """A vehicle moving along a route of connected roads."""

    def __init__(self, vehicle_id, vtype, origin, destination, path, roads):
        spec = VEHICLE_SPECS[vtype]
        self.id = vehicle_id
        self.vtype = vtype
        self.is_emergency = vtype in EMERGENCY_TYPES
        self.priority_rank = spec["rank"]
        self.speed = spec["speed"]
        self.length = spec["length"]
        self.width = spec["width"]
        self.color = spec["color"]

        self.origin = origin
        self.destination = destination
        self.path = path            # node IDs: [origin, ..., destination]
        self.roads = roads          # Road objects between consecutive path nodes

        self.road_index = 0         # index of the road the vehicle is currently on
        self.progress = 0.0         # pixels travelled from the start of the current road

        self.state = "Moving"       # Moving / Waiting / Stranded / Arrived
        self.in_queue = False       # ordinary vehicle waiting inside a signal queue
        self.queue_dir = None
        self.released = False       # has been released to cross the current stop line
        self.wait_time = 0.0        # total seconds spent waiting

        self.emergency_requested_for = None   # intersection ID with a priority request
        self.eta_seconds = None               # live remaining travel time (emergency only)
        self.start_time = 0.0                 # simulation time when created

    def current_road(self):
        if 0 <= self.road_index < len(self.roads):
            return self.roads[self.road_index]
        return None

    def current_road_id(self):
        road = self.current_road()
        return road.road_id if road is not None else None

    def next_node(self):
        if 0 <= self.road_index + 1 < len(self.path):
            return self.path[self.road_index + 1]
        return None
