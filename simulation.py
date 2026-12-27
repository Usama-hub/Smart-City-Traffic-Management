"""Simulation engine for the Smart City Traffic Management system.

The Simulation class owns all live state:
    * graph of roads (with live congestion / closures)
    * signal-controlled intersections and their approach queues
    * linked list of active vehicle records
    * stack of recent traffic events
    * route planner result and live emergency vehicles

Movement model (simple and deterministic):
    * Vehicles travel along the centre line of their current road at a
      constant type-specific speed (pixels per simulation second).
    * Ordinary vehicles drive in the right-hand lane; emergency vehicles use
      the central emergency corridor of the road so they are never blocked by
      ordinary queues (they still obey the traffic light).
    * Safe spacing: vehicles in the same lane stream never get closer than
      (length_ahead + length_self) / 2 + MIN_GAP.
    * At a red/yellow signal vehicles stop at the stop line, join the FIFO
      queue of their approach direction and are released on green at a
      configurable service rate (RELEASE_INTERVAL seconds per vehicle).
    * Emergency vehicles request priority when they approach a signal. The
      controller clears conflicting traffic with yellow + all-red before
      giving green to the emergency approach.
"""

import math
import random

import map_data
from graph import LOW_DENSITY, TIME_FACTORS
from linked_list import VehicleList
from routing import dijkstra, DISTANCE_MODE, TIME_MODE
from stack_ds import EventStack
from traffic_signals import Intersection, approach_direction, axis_of, GREEN
from vehicles import Vehicle, VEHICLE_SPECS, ORDINARY_TYPES, SPAWN_WEIGHTS, EMERGENCY_TYPES

# --- Fixed simulation parameters (configurable demonstration values) ---
SIM_DT = 0.05                      # fixed simulation time step (seconds)
LANE_OFFSET = 6.0                  # lane centre offset from road centre line (pixels)
STOP_LINE_DIST = 26.0              # stop line distance before the intersection centre
MIN_GAP = 6.0                      # minimum bumper-to-bumper gap (pixels)
RELEASE_INTERVAL = 0.50            # seconds between released vehicles per approach
EMERGENCY_DETECT_DISTANCE = 280.0  # emergency requests priority within this distance of stop line
SPAWN_INTERVAL = 0.50              # base seconds between random ordinary vehicle spawns
MAX_ACTIVE_VEHICLES = 48           # cap keeps the linked list and memory bounded
INITIAL_FLEET = 12                 # ordinary vehicles present at reset
RANDOM_SEED = 42
EVENT_HISTORY_LIMIT = 300          # event stack capacity
ALERT_DURATION = 5.0               # seconds an on-screen alert stays visible

READY = "READY"
RUNNING = "RUNNING"
PAUSED = "PAUSED"
SPEEDS = (1, 2, 5)


def format_clock(seconds):
    """Format seconds as m:ss (or --:-- when the value is unknown)."""
    if seconds is None or seconds < 0 or math.isinf(seconds):
        return "--:--"
    total = int(seconds)
    return f"{total // 60}:{total % 60:02d}"


def next_time_factor(current):
    """Return the next road-work time factor in the configurable cycle."""
    if current in TIME_FACTORS:
        index = TIME_FACTORS.index(current)
        return TIME_FACTORS[(index + 1) % len(TIME_FACTORS)]
    return TIME_FACTORS[0]


class Simulation:
    """Complete traffic simulation state and rules."""

    def __init__(self, seed=RANDOM_SEED, initial_fleet=INITIAL_FLEET, auto_spawn=True):
        self.seed = seed
        self.initial_fleet = initial_fleet
        self.auto_spawn = auto_spawn
        self.reset()

    # ------------------------------------------------------------------
    # Setup / lifecycle
    # ------------------------------------------------------------------
    def reset(self):
        """Restore the initial simulation state (time 0, all roads open, initial fleet)."""
        self.locations = map_data.build_locations()
        self.names = {nid: loc.name for nid, loc in self.locations.items()}
        self.graph = map_data.build_graph()
        self.intersections = {}
        for nid in map_data.SIGNAL_IDS:
            loc = self.locations[nid]
            self.intersections[nid] = Intersection(nid, loc.name, loc.x, loc.y, log=self._log)

        self.vehicles = VehicleList()
        self.events = EventStack(EVENT_HISTORY_LIMIT)
        self.rng = random.Random(self.seed)

        self.sim_time = 0.0
        self.state = READY
        self.speed = 1
        self._accumulator = 0.0
        self.spawn_timer = 0.6

        self._id_counters = {spec["prefix"]: 0 for spec in VEHICLE_SPECS.values()}
        self.arrived_count = 0
        self.arrived_wait_total = 0.0

        self.selected_road_id = self.graph.all_roads()[0].road_id
        self.planned = None
        self.planned_start = None
        self.planned_end = None
        self.planned_mode = DISTANCE_MODE

        self.alert_kind = "info"
        self.alert_text = ""
        self.alert_timer = 0.0

        self._log("info", "Simulation reset to initial state")
        for _ in range(self.initial_fleet):
            for _attempt in range(20):
                if self._spawn_ordinary() is not None:
                    break
        self._update_road_counts()

    def start(self):
        """Start the simulation from READY."""
        if self.state == READY:
            self.state = RUNNING
            self._accumulator = 0.0
            return True
        return False

    def pause(self):
        """Pause simulation time and vehicle movement."""
        if self.state == RUNNING:
            self.state = PAUSED
            return True
        return False

    def resume(self):
        """Resume from PAUSED."""
        if self.state == PAUSED:
            self.state = RUNNING
            return True
        return False

    def set_speed(self, speed):
        """Set simulation speed (1, 2 or 5). Returns False for invalid values."""
        if speed in SPEEDS:
            self.speed = speed
            return True
        return False

    # ------------------------------------------------------------------
    # Main loop (non-blocking, fixed simulation step)
    # ------------------------------------------------------------------
    def update(self, real_dt):
        """Advance the simulation using real elapsed time and the speed multiplier."""
        if self.state != RUNNING:
            return
        real_dt = max(0.0, min(real_dt, 0.1))
        self._accumulator += real_dt * self.speed
        steps = 0
        while self._accumulator >= SIM_DT and steps < 40:
            self.step(SIM_DT)
            self._accumulator -= SIM_DT
            steps += 1
        if steps >= 40:
            self._accumulator = 0.0

    def step(self, dt):
        """One fixed simulation step."""
        self.sim_time += dt
        if self.alert_timer > 0.0:
            self.alert_timer = max(0.0, self.alert_timer - dt)

        self._update_spawning(dt)
        self._update_emergency_requests()

        # Signals first (they read queue lengths), then release queued vehicles,
        # then move every vehicle using the updated lights.
        for inter in self.intersections.values():
            inter.signal.update(dt, inter.counts())
        for inter in self.intersections.values():
            inter.release_ready(dt, RELEASE_INTERVAL)

        self._move_all_vehicles(dt)
        self._update_road_counts()
        self._update_etas()

    # ------------------------------------------------------------------
    # Logging and alerts
    # ------------------------------------------------------------------
    def _log(self, kind, text):
        self.events.push({"time": self.sim_time, "kind": kind, "text": text})

    def _set_alert(self, kind, text):
        self.alert_kind = kind
        self.alert_text = text
        self.alert_timer = ALERT_DURATION

    def _name(self, node_id):
        return self.names.get(node_id, str(node_id))

    def _xy(self, node_id):
        loc = self.locations[node_id]
        return (loc.x, loc.y)

    # ------------------------------------------------------------------
    # Spawning ordinary traffic
    # ------------------------------------------------------------------
    def _update_spawning(self, dt):
        self.spawn_timer -= dt
        if self.spawn_timer > 0.0:
            return
        self.spawn_timer = SPAWN_INTERVAL + self.rng.random() * 0.4
        if not self.auto_spawn:
            return
        if self.vehicles.size() >= MAX_ACTIVE_VEHICLES:
            return
        self._spawn_ordinary()

    def _spawn_ordinary(self):
        """Create one random ordinary vehicle. Returns the vehicle or None."""
        if self.vehicles.size() >= MAX_ACTIVE_VEHICLES:
            return None
        nodes = list(self.locations.keys())
        origin = self.rng.choice(nodes)
        destination = self.rng.choice(nodes)
        tries = 0
        while destination == origin and tries < 10:
            destination = self.rng.choice(nodes)
            tries += 1
        if destination == origin:
            return None
        result = dijkstra(self.graph, origin, destination, TIME_MODE, self.names)
        if not result.found:
            return None
        vtype = self.rng.choices(ORDINARY_TYPES, weights=SPAWN_WEIGHTS, k=1)[0]
        vehicle = self._create_vehicle(vtype, origin, destination, result)
        if self._spawn_blocked(vehicle):
            return None
        if not self.vehicles.insert(vehicle):
            return None
        return vehicle

    def _spawn_blocked(self, vehicle):
        """True when another vehicle is still occupying the start of the first road."""
        road = vehicle.current_road()
        end_node = vehicle.next_node()
        gap = (vehicle.length + 24) / 2.0 + MIN_GAP
        for other in self.vehicles.to_list():
            if other.is_emergency != vehicle.is_emergency:
                continue
            if other.current_road() is road and other.next_node() == end_node:
                if other.progress < gap:
                    return True
        return False

    def _create_vehicle(self, vtype, origin, destination, route_result):
        spec = VEHICLE_SPECS[vtype]
        self._id_counters[spec["prefix"]] += 1
        vehicle_id = f"{spec['prefix']}-{self._id_counters[spec['prefix']]}"
        vehicle = Vehicle(vehicle_id, vtype, origin, destination,
                          list(route_result.path), list(route_result.roads))
        vehicle.start_time = self.sim_time
        return vehicle

    def add_vehicle(self, vtype, origin, destination, mode=TIME_MODE):
        """Scripted helper: add a vehicle on the best current route. Returns it or None."""
        if vtype not in VEHICLE_SPECS:
            return None
        try:
            result = dijkstra(self.graph, origin, destination, mode, self.names)
        except ValueError:
            return None
        if not result.found:
            return None
        vehicle = self._create_vehicle(vtype, origin, destination, result)
        if not self.vehicles.insert(vehicle):
            return None
        return vehicle

    # ------------------------------------------------------------------
    # Emergency vehicles
    # ------------------------------------------------------------------
    def dispatch_emergency(self, vtype, start, end):
        """Dispatch an emergency vehicle on the fastest available route.

        Returns {"ok": bool, "message": str, "vehicle": Vehicle or None, "eta": seconds or None}.
        """
        if vtype not in EMERGENCY_TYPES:
            return {"ok": False, "message": f"Invalid emergency vehicle type: {vtype}", "vehicle": None, "eta": None}
        if start not in self.locations:
            return {"ok": False, "message": f"Invalid starting location: {start}", "vehicle": None, "eta": None}
        if end not in self.locations:
            return {"ok": False, "message": f"Invalid destination: {end}", "vehicle": None, "eta": None}
        if start == end:
            return {"ok": False, "message": "Start and destination are the same location.", "vehicle": None, "eta": None}

        result = dijkstra(self.graph, start, end, TIME_MODE, self.names)
        if not result.found:
            self._set_alert("warning", f"WARNING: {result.message}")
            self._log("alert", f"Dispatch failed: {result.message}")
            return {"ok": False, "message": result.message, "vehicle": None, "eta": None}

        vehicle = self._create_vehicle(vtype, start, end, result)
        if not self.vehicles.insert(vehicle):
            return {"ok": False, "message": f"Duplicate vehicle ID: {vehicle.id}", "vehicle": None, "eta": None}
        vehicle.eta_seconds = self._compute_eta(vehicle)

        route_text = " -> ".join(self._name(node) for node in result.path)
        message = (f"{vtype} {vehicle.id} dispatched: {self._name(start)} -> {self._name(end)} "
                   f"via {route_text}. Distance {result.total_distance_km:.1f} km, "
                   f"route estimate {result.total_time_min:.1f} min, live ETA {format_clock(vehicle.eta_seconds)}.")
        self._log("emergency", message)
        self._set_alert("info", f"{vtype} {vehicle.id} dispatched to {self._name(end)} (ETA {format_clock(vehicle.eta_seconds)})")
        return {"ok": True, "message": message, "vehicle": vehicle, "eta": vehicle.eta_seconds}

    def active_emergencies(self):
        """Return a list of dicts describing every active emergency vehicle."""
        result = []
        for vehicle in self.vehicles.to_list():
            if not vehicle.is_emergency:
                continue
            road = vehicle.current_road()
            request_name = None
            if vehicle.emergency_requested_for is not None:
                inter = self.intersections.get(vehicle.emergency_requested_for)
                if inter is not None and inter.signal.has_request(vehicle.id):
                    request_name = inter.name
            result.append({
                "vehicle": vehicle,
                "id": vehicle.id,
                "type": vehicle.vtype,
                "origin": self._name(vehicle.origin),
                "destination": self._name(vehicle.destination),
                "eta": vehicle.eta_seconds,
                "state": vehicle.state,
                "road": road.name if road is not None else "-",
                "roads_left": len(vehicle.roads) - vehicle.road_index,
                "distance_km": sum(r.distance_km for r in vehicle.roads[vehicle.road_index:]),
                "est_min": sum(r.estimated_time_min() for r in vehicle.roads[vehicle.road_index:]),
                "priority_at": request_name,
            })
        return result

    def _compute_eta(self, vehicle):
        """Live ETA from the actual remaining pixel distance and vehicle speed."""
        if vehicle.state in ("Stranded", "Arrived"):
            return None
        road = vehicle.current_road()
        if road is None or vehicle.speed <= 0:
            return None
        remaining = max(0.0, road.length_px - vehicle.progress)
        for next_road in vehicle.roads[vehicle.road_index + 1:]:
            remaining += next_road.length_px
        return remaining / vehicle.speed

    def _update_etas(self):
        for vehicle in self.vehicles.to_list():
            if vehicle.is_emergency:
                vehicle.eta_seconds = self._compute_eta(vehicle)

    def _update_emergency_requests(self):
        """Detect emergency vehicles approaching signals and request priority."""
        for vehicle in self.vehicles.to_list():
            if not vehicle.is_emergency or vehicle.state in ("Arrived", "Stranded"):
                continue
            road = vehicle.current_road()
            end_node = vehicle.next_node()
            inter = self.intersections.get(end_node)
            if road is None or inter is None:
                continue
            stop_pos = road.length_px - STOP_LINE_DIST
            distance = stop_pos - vehicle.progress
            if distance > EMERGENCY_DETECT_DISTANCE or distance < -STOP_LINE_DIST:
                continue
            if vehicle.emergency_requested_for == inter.id:
                continue
            start_node = vehicle.path[vehicle.road_index]
            direction = approach_direction((inter.x, inter.y), self._xy(start_node))
            axis = axis_of(direction)
            if inter.signal.request_priority(vehicle.id, axis, vehicle.priority_rank):
                vehicle.emergency_requested_for = inter.id
                self._log("emergency", f"{vehicle.vtype} {vehicle.id} approaching {inter.name} from {direction} "
                                       f"- requested emergency priority ({axis} axis)")

    def _abort_emergency_request(self, vehicle):
        """Cancel a pending/active priority request of a vehicle (e.g. it became stranded)."""
        if vehicle.emergency_requested_for is None:
            return
        inter = self.intersections.get(vehicle.emergency_requested_for)
        if inter is not None:
            inter.signal.cancel_priority(vehicle.id)
        vehicle.emergency_requested_for = None

    # ------------------------------------------------------------------
    # Vehicle movement
    # ------------------------------------------------------------------
    def _move_all_vehicles(self, dt):
        active = [v for v in self.vehicles.to_list() if v.state not in ("Arrived", "Stranded")]
        # Front-most vehicles (largest progress) are processed first so that
        # followers see the already updated position of the vehicle ahead.
        active.sort(key=lambda v: (-v.progress, v.id))

        streams = {}
        for vehicle in active:
            road = vehicle.current_road()
            if road is None:
                continue
            key = (road.road_id, vehicle.next_node(), vehicle.is_emergency)
            streams.setdefault(key, []).append(vehicle)

        for group in streams.values():
            ahead = None
            for vehicle in group:
                self._move_vehicle(vehicle, dt, ahead)
                ahead = vehicle

    def _move_vehicle(self, vehicle, dt, ahead):
        road = vehicle.current_road()
        if road is None:
            return
        end_node = vehicle.next_node()
        inter = self.intersections.get(end_node)
        stop_pos = road.length_px - STOP_LINE_DIST

        # 1) Default limit: the end of the road (the next node).
        limit = road.length_px

        # 2) Safe spacing behind the vehicle ahead in the same lane stream.
        ahead_in_stream = (ahead is not None and ahead.current_road() is road
                           and ahead.next_node() == end_node and ahead.progress > vehicle.progress)
        if ahead_in_stream:
            gap = (ahead.length + vehicle.length) / 2.0 + MIN_GAP
            limit = min(limit, ahead.progress - gap)

        # 3) Signal stop line. The check includes vehicles standing exactly on
        #    the stop line (<=) so a queued vehicle cannot creep past a red light.
        constrained = False
        direction = None
        if inter is not None and vehicle.progress <= stop_pos + 1e-9:
            start_node = vehicle.path[vehicle.road_index]
            direction = approach_direction((inter.x, inter.y), self._xy(start_node))
            light = inter.signal.light_for_dir(direction)
            if vehicle.is_emergency:
                allowed = (light == GREEN)
            elif vehicle.in_queue:
                allowed = False            # waits for the service-rate release
            elif vehicle.released:
                allowed = True             # already released: clear the intersection
            else:
                allowed = (light == GREEN)
            if not allowed:
                constrained = True
                limit = min(limit, stop_pos)

        if limit < vehicle.progress:
            limit = vehicle.progress

        step = vehicle.speed * dt
        desired = vehicle.progress + step
        new_progress = min(desired, limit)
        moved = new_progress - vehicle.progress
        vehicle.progress = new_progress
        blocked = moved < step - 1e-6

        # 4) Ordinary vehicles blocked at a red/yellow signal join the FIFO queue.
        if constrained and not vehicle.is_emergency and not vehicle.in_queue and not vehicle.released and blocked:
            ahead_clear_of_queue = (not ahead_in_stream or ahead.in_queue or ahead.released
                                    or ahead.progress >= stop_pos or ahead.state == "Stranded")
            if ahead_clear_of_queue:
                inter.enqueue(vehicle, direction)

        if blocked:
            vehicle.state = "Waiting"
            vehicle.wait_time += dt
        else:
            vehicle.state = "Moving"

        # 5) Reached the end of the road -> next node.
        if vehicle.progress >= road.length_px - 1e-9:
            self._pass_node(vehicle, road)

    def _pass_node(self, vehicle, road):
        """Handle a vehicle that has reached the end node of its current road."""
        node_id = vehicle.path[vehicle.road_index + 1]
        inter = self.intersections.get(node_id)
        if inter is not None:
            # Emergency priority ends as soon as the vehicle has crossed the intersection.
            inter.signal.cancel_priority(vehicle.id)
            if vehicle.emergency_requested_for == node_id:
                vehicle.emergency_requested_for = None

        is_destination = (node_id == vehicle.destination and vehicle.road_index == len(vehicle.roads) - 1)
        if is_destination:
            self._on_vehicle_arrived(vehicle)
            return

        if vehicle.road_index + 1 < len(vehicle.roads):
            carry = vehicle.progress - road.length_px
            vehicle.road_index += 1
            vehicle.progress = max(0.0, carry)
            vehicle.released = False
            vehicle.in_queue = False
            vehicle.queue_dir = None
        else:
            # No further road on the route: the vehicle has no route to its
            # destination and parks at this node until a road is reopened.
            vehicle.progress = road.length_px
            vehicle.state = "Stranded"

    def _on_vehicle_arrived(self, vehicle):
        vehicle.state = "Arrived"
        vehicle.progress = vehicle.current_road().length_px if vehicle.current_road() else vehicle.progress
        self.vehicles.delete(vehicle.id)
        self.arrived_count += 1
        self.arrived_wait_total += vehicle.wait_time
        destination_name = self._name(vehicle.destination)
        if vehicle.is_emergency:
            journey = self.sim_time - vehicle.start_time
            self._log("emergency", f"{vehicle.vtype} {vehicle.id} ARRIVED at {destination_name} (journey time {format_clock(journey)})")
            self._set_alert("info", f"{vehicle.vtype} {vehicle.id} arrived at {destination_name}")
        else:
            self._log("arrival", f"{vehicle.vtype} {vehicle.id} reached {destination_name}")

    # ------------------------------------------------------------------
    # Congestion / live road state
    # ------------------------------------------------------------------
    def _update_road_counts(self):
        roads = self.graph.all_roads()
        for road in roads:
            road.vehicles_on = 0
        for vehicle in self.vehicles.to_list():
            road = vehicle.current_road()
            if road is not None:
                road.vehicles_on += 1

    def most_congested(self, count=3):
        """Open roads ordered by density (highest first)."""
        roads = [r for r in self.graph.all_roads() if r.status == "Open"]
        roads.sort(key=lambda r: (-r.density(), r.road_id))
        return roads[:count]

    # ------------------------------------------------------------------
    # Route planner
    # ------------------------------------------------------------------
    def plan_route(self, start, end, mode=DISTANCE_MODE):
        """Calculate and remember a route for display/highlighting."""
        result = dijkstra(self.graph, start, end, mode, self.names)
        self.planned = result
        self.planned_start = start
        self.planned_end = end
        self.planned_mode = mode
        return result

    def _refresh_planned(self):
        if self.planned_start is not None and self.planned_end is not None:
            self.planned = dijkstra(self.graph, self.planned_start, self.planned_end,
                                    self.planned_mode, self.names)

    # ------------------------------------------------------------------
    # Road management
    # ------------------------------------------------------------------
    def select_road(self, road_id):
        if self.graph.get_road(road_id) is None:
            return False
        self.selected_road_id = road_id
        return True

    def select_next_road(self):
        roads = self.graph.all_roads()
        ids = [r.road_id for r in roads]
        if self.selected_road_id in ids:
            index = (ids.index(self.selected_road_id) + 1) % len(ids)
        else:
            index = 0
        self.selected_road_id = ids[index]
        return self.selected_road_id

    def close_road(self, road_id):
        """Close a road, reroute affected vehicles and record the event."""
        road = self.graph.get_road(road_id)
        if road is None or road.status == "Closed":
            return False
        self.graph.close_road(road_id)

        rerouted = 0
        stranded = 0
        for vehicle in list(self.vehicles.to_list()):
            if vehicle.state in ("Arrived", "Stranded"):
                continue
            on_closed_road = vehicle.current_road() is road
            remaining_roads = vehicle.roads[vehicle.road_index + 1:]
            if not on_closed_road and road not in remaining_roads:
                continue           # neither on the closed road nor planning to use it
            if self._reroute_from_next_node(vehicle):
                rerouted += 1
                if vehicle.is_emergency:
                    self._update_etas()
                    self._log("reroute", f"Emergency {vehicle.vtype} {vehicle.id} rerouted after {road.road_id} closed "
                                         f"- new live ETA {format_clock(vehicle.eta_seconds)}")
            else:
                stranded += 1
                if vehicle.is_emergency:
                    self._abort_emergency_request(vehicle)
                    node_name = self._name(vehicle.next_node())
                    self._log("alert", f"WARNING: no route available for {vehicle.vtype} {vehicle.id} after "
                                       f"{road.road_id} closed - it will stop at {node_name}")

        self._refresh_planned()
        message = f"Road {road.road_id} ({road.name}) CLOSED"
        if rerouted:
            message += f" - {rerouted} vehicle route(s) recalculated"
        if stranded:
            message += f" - WARNING: {stranded} vehicle(s) have no alternative route"
        self._log("road_close", message)
        self._set_alert("warning" if stranded else "info", message)
        return True

    def reopen_road(self, road_id):
        """Reopen a road, retry stranded vehicles and record the event."""
        road = self.graph.get_road(road_id)
        if road is None or road.status == "Open":
            return False
        self.graph.reopen_road(road_id)
        resumed = self._retry_stranded()
        self._refresh_planned()
        message = f"Road {road.road_id} ({road.name}) REOPENED"
        if resumed:
            message += f" - {resumed} stranded vehicle(s) resumed"
        self._log("road_open", message)
        self._set_alert("info", message)
        return True

    def update_density(self, road_id):
        """Add +2 background vehicles (wraps at capacity) to change road density."""
        road = self.graph.get_road(road_id)
        if road is None:
            return False
        road.background_load += 2
        if road.background_load > road.capacity:
            road.background_load = 0
        self._refresh_planned()
        self._log("road", f"{road.road_id} background load set to {road.background_load} vehicles "
                          f"(density {road.density():.2f}, {road.congestion_level()})")
        return True

    def update_travel_time(self, road_id):
        """Cycle the road-work time factor (affects estimated travel time)."""
        road = self.graph.get_road(road_id)
        if road is None:
            return False
        road.time_factor = next_time_factor(road.time_factor)
        self._refresh_planned()
        self._log("road", f"{road.road_id} travel-time factor set to x{road.time_factor:.2f} "
                          f"(estimated {road.estimated_time_min():.1f} min)")
        return True

    def reset_road(self, road_id):
        """Reset operator-controlled conditions (background load and time factor)."""
        road = self.graph.get_road(road_id)
        if road is None:
            return False
        road.reset_conditions()
        self._refresh_planned()
        self._log("road", f"{road.road_id} road conditions reset (load 0, time factor x1.00)")
        return True

    def _reroute_from_next_node(self, vehicle):
        """Recalculate the remaining route from the end node of the current road.

        The vehicle keeps moving on its current road (even if that road was the
        one that just closed - a documented rule: vehicles already on a road
        finish that road; no new vehicle may enter a closed road).
        Returns True if a new route was found, False if the vehicle is stranded.
        """
        road = vehicle.current_road()
        if road is None:
            return False
        u = vehicle.path[vehicle.road_index]
        v = vehicle.path[vehicle.road_index + 1]

        if v == vehicle.destination:
            vehicle.path = [u, v]
            vehicle.roads = [road]
            vehicle.road_index = 0
            return True

        result = dijkstra(self.graph, v, vehicle.destination, TIME_MODE, self.names)
        if result.found:
            vehicle.path = [u, v] + result.path[1:]
            vehicle.roads = [road] + result.roads
            vehicle.road_index = 0
            return True

        # No alternative route: finish the current road, then park at v.
        vehicle.path = [u, v]
        vehicle.roads = [road]
        vehicle.road_index = 0
        return False

    def _retry_stranded(self):
        """Try to give parked (stranded) vehicles a new route. Returns how many resumed."""
        resumed = 0
        for vehicle in list(self.vehicles.to_list()):
            if vehicle.state != "Stranded":
                continue
            node = vehicle.path[-1]
            if node == vehicle.destination:
                continue
            result = dijkstra(self.graph, node, vehicle.destination, TIME_MODE, self.names)
            if not result.found:
                continue
            vehicle.path = list(result.path)
            vehicle.roads = list(result.roads)
            vehicle.road_index = 0
            vehicle.progress = 0.0
            vehicle.state = "Moving"
            vehicle.released = False
            vehicle.in_queue = False
            vehicle.queue_dir = None
            if vehicle.is_emergency:
                vehicle.emergency_requested_for = None
                vehicle.eta_seconds = self._compute_eta(vehicle)
            resumed += 1
        return resumed

    # ------------------------------------------------------------------
    # Live statistics for the dashboard
    # ------------------------------------------------------------------
    def stats(self):
        active = self.vehicles.to_list()
        total = len(active)
        moving = sum(1 for v in active if v.state == "Moving")
        waiting = total - moving
        emergencies = [v for v in active if v.is_emergency]
        roads = self.graph.all_roads()
        open_roads = [r for r in roads if r.status == "Open"]
        congested = sum(1 for r in open_roads if r.density() >= LOW_DENSITY)
        congested_high = sum(1 for r in open_roads if r.density() >= 0.75)
        closed = sum(1 for r in roads if r.status == "Closed")

        wait_total = self.arrived_wait_total + sum(v.wait_time for v in active)
        vehicle_count = self.arrived_count + total
        avg_wait = wait_total / vehicle_count if vehicle_count else 0.0

        etas = [v.eta_seconds for v in emergencies if v.eta_seconds is not None]
        emergency_eta = min(etas) if etas else None

        return {
            "total": total,
            "moving": moving,
            "waiting": waiting,
            "emergencies": len(emergencies),
            "congested": congested,
            "congested_high": congested_high,
            "closed": closed,
            "sim_time": self.sim_time,
            "avg_wait": avg_wait,
            "emergency_eta": emergency_eta,
            "arrived": self.arrived_count,
        }

    # ------------------------------------------------------------------
    # Geometry helpers used by the UI
    # ------------------------------------------------------------------
    def vehicle_position(self, vehicle):
        """Return (x, y, direction_x, direction_y) of a vehicle on the map."""
        road = vehicle.current_road()
        if road is None:
            return None
        a = self.locations[vehicle.path[vehicle.road_index]]
        b = self.locations[vehicle.path[vehicle.road_index + 1]]
        dx = b.x - a.x
        dy = b.y - a.y
        length = road.length_px if road.length_px > 0 else math.hypot(dx, dy)
        if length <= 0:
            return None
        ux = dx / length
        uy = dy / length
        t = max(0.0, min(1.0, vehicle.progress / length))
        px = a.x + dx * t
        py = a.y + dy * t
        if not vehicle.is_emergency:
            # Right-hand lane offset; emergency vehicles use the central corridor.
            px += -uy * LANE_OFFSET
            py += ux * LANE_OFFSET
        return (px, py, ux, uy)

    def emergency_route_points(self, vehicle):
        """Visual polyline of the remaining emergency route: vehicle -> ... -> destination."""
        road = vehicle.current_road()
        if road is None:
            return []
        pos = self.vehicle_position(vehicle)
        points = []
        if pos is not None:
            points.append((pos[0], pos[1]))
        for node in vehicle.path[vehicle.road_index + 1:]:
            points.append(self._xy(node))
        return points
