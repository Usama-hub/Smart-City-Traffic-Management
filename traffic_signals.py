"""Traffic signal controller and intersection queues.

Each signal-controlled intersection uses a two-phase controller:

    NS GREEN -> NS YELLOW -> ALL RED -> EW GREEN -> EW YELLOW -> ALL RED -> ...

Fixed demonstration timings (NOT official Mianwali signal timings):
    green 25 s, yellow 3 s, all-red clearance 2 s
    fixed cycle = 25 + 3 + 2 + 25 + 3 + 2 = 60 s

Adaptive mode (enabled by default) chooses the green duration at the start
of each green phase from the waiting queues of the direction being served:
    0-3 waiting  -> 15 s
    4-8 waiting  -> 25 s
    9+  waiting  -> 40 s
Yellow and all-red intervals always stay fixed. The two axes strictly
alternate, so no direction can be starved.

Emergency priority:
    A signal preemption request is placed in a custom binary min-heap keyed
    by (priority rank, arrival order): Ambulance 1, Fire Brigade 2,
    Rescue Vehicle 3. The current green is never switched instantly to a
    conflicting green: the controller always runs yellow and all-red
    clearance before the emergency axis receives green.
"""

import math

from priority_queue import MinHeap
from queue_ds import Queue

GREEN = "GREEN"
YELLOW = "YELLOW"
RED = "RED"

NS_GREEN = "NS_GREEN"
NS_YELLOW = "NS_YELLOW"
EW_GREEN = "EW_GREEN"
EW_YELLOW = "EW_YELLOW"
EM_GREEN = "EM_GREEN"
EM_YELLOW = "EM_YELLOW"
ALL_RED = "ALL_RED"

PHASE_LABELS = {
    NS_GREEN: "NS GREEN",
    NS_YELLOW: "NS YELLOW",
    EW_GREEN: "EW GREEN",
    EW_YELLOW: "EW YELLOW",
    EM_GREEN: "EMERGENCY GREEN",
    EM_YELLOW: "EMERGENCY YELLOW",
    ALL_RED: "ALL RED",
}

INITIAL_GREEN_TIME = 25.0
YELLOW_TIME = 3.0
ALL_RED_TIME = 2.0
EMERGENCY_GREEN_TIMEOUT = 20.0   # safety limit if an emergency vehicle never clears

ADAPTIVE_LOW = 15.0
ADAPTIVE_MEDIUM = 25.0
ADAPTIVE_HIGH = 40.0

ACTIVE_LIGHTS = (GREEN, YELLOW)


def other_axis(axis):
    return "EW" if axis == "NS" else "NS"


def axis_of(direction):
    """Compass approach direction -> signal axis."""
    if direction in ("N", "S"):
        return "NS"
    return "EW"


def approach_direction(inter_xy, other_xy):
    """Compass direction of `other_xy` as seen from the intersection.

    Used for both the approach label of a road arriving at an intersection
    (e.g. a road to the west of the signal is the "West" approach) and the
    compass direction of a road leaving the intersection.
    """
    dx = other_xy[0] - inter_xy[0]
    dy = other_xy[1] - inter_xy[1]
    if abs(dx) >= abs(dy):
        return "E" if dx > 0 else "W"
    return "S" if dy > 0 else "N"


def adaptive_green_seconds(waiting):
    """Adaptive green duration rule (demonstration values)."""
    if waiting <= 3:
        return ADAPTIVE_LOW
    if waiting <= 8:
        return ADAPTIVE_MEDIUM
    return ADAPTIVE_HIGH


def adaptive_reason(axis, waiting, seconds):
    """Human readable explanation of why this green duration was chosen."""
    if waiting <= 3:
        band = "0-3 waiting"
    elif waiting <= 8:
        band = "4-8 waiting"
    else:
        band = "9+ waiting"
    return f"{axis} waiting vehicles: {waiting} ({band}) -> green {int(seconds)} s"


class SignalController:
    """Two-phase signal controller with adaptive green timing and emergency priority."""

    def __init__(self, name="Intersection", log=None, adaptive=True):
        self.name = name
        self.log = log                  # optional callback log(kind, text)
        self.adaptive = adaptive

        self.phase = NS_GREEN
        self.timer = INITIAL_GREEN_TIME
        self.green_duration = INITIAL_GREEN_TIME
        self.reason = "Initial fixed timing: NS green 25 s"
        self.cleared_axis = "NS"        # axis that was just cleared before ALL_RED

        # Emergency priority state.
        self.requests = MinHeap()       # pending requests ordered by (rank, arrival)
        self._pending_ids = set()
        self._request_counter = 0
        self.emergency_vehicle = None   # vehicle currently holding EM_GREEN
        self.emergency_axis = None

    # ------------------------------------------------------------------
    # Read-only helpers
    # ------------------------------------------------------------------
    def _log(self, kind, text):
        if self.log is not None:
            self.log(kind, text)

    def lights(self):
        """Return the current lamp colour for both axes: {'NS': .., 'EW': ..}."""
        if self.phase == ALL_RED:
            return {"NS": RED, "EW": RED}
        if self.phase == NS_GREEN:
            return {"NS": GREEN, "EW": RED}
        if self.phase == NS_YELLOW:
            return {"NS": YELLOW, "EW": RED}
        if self.phase == EW_GREEN:
            return {"NS": RED, "EW": GREEN}
        if self.phase == EW_YELLOW:
            return {"NS": RED, "EW": YELLOW}
        # EM_GREEN / EM_YELLOW: only the emergency axis is served.
        axis = self.emergency_axis or "NS"
        colour = GREEN if self.phase == EM_GREEN else YELLOW
        return {axis: colour, other_axis(axis): RED}

    def light_for_dir(self, direction):
        """Lamp colour for a compass approach direction (N/S/E/W)."""
        return self.lights()[axis_of(direction)]

    def countdown(self):
        """Whole seconds remaining in the current phase (for display)."""
        return int(math.ceil(max(self.timer, 0.0)))

    def phase_label(self):
        return PHASE_LABELS.get(self.phase, self.phase)

    def is_safe(self):
        """True when no conflicting green/yellow is shown at the same time."""
        lights = self.lights()
        return not (lights["NS"] in ACTIVE_LIGHTS and lights["EW"] in ACTIVE_LIGHTS)

    # ------------------------------------------------------------------
    # Emergency priority interface
    # ------------------------------------------------------------------
    def request_priority(self, vehicle_id, axis, rank):
        """Queue an emergency preemption request. Returns False for duplicates."""
        if vehicle_id == self.emergency_vehicle or vehicle_id in self._pending_ids:
            return False
        self._request_counter += 1
        request = {"vehicle_id": vehicle_id, "axis": axis, "rank": rank}
        self.requests.push(request, (rank, self._request_counter))
        self._pending_ids.add(vehicle_id)
        return True

    def has_request(self, vehicle_id):
        return vehicle_id == self.emergency_vehicle or vehicle_id in self._pending_ids

    def cancel_priority(self, vehicle_id):
        """Remove a pending request or end an active emergency green for this vehicle."""
        if vehicle_id in self._pending_ids:
            kept = []
            while not self.requests.is_empty():
                request, priority = self.requests.pop_with_priority()
                if request["vehicle_id"] != vehicle_id:
                    kept.append((request, priority))
            for request, priority in kept:
                self.requests.push(request, priority)
            self._pending_ids.discard(vehicle_id)
            return True
        if vehicle_id == self.emergency_vehicle:
            self._end_emergency_green(carry=False)
            return True
        return False

    def release_priority(self, vehicle_id):
        """Called when the emergency vehicle has passed the intersection."""
        if vehicle_id == self.emergency_vehicle:
            self._end_emergency_green(carry=False)
            return True
        return False

    # ------------------------------------------------------------------
    # Internal phase transitions
    # ------------------------------------------------------------------
    def _begin_yellow(self, axis, carry):
        self.phase = NS_YELLOW if axis == "NS" else EW_YELLOW
        self.timer = (self.timer + YELLOW_TIME) if carry else YELLOW_TIME
        self.reason = f"{axis} yellow clearance: {int(YELLOW_TIME)} s"

    def _begin_all_red(self, cleared_axis, carry):
        self.phase = ALL_RED
        self.cleared_axis = cleared_axis
        self.timer = (self.timer + ALL_RED_TIME) if carry else ALL_RED_TIME
        self.reason = f"All-red clearance: {int(ALL_RED_TIME)} s before next green"

    def _begin_normal_green(self, axis, counts, carry):
        waiting = counts.get(axis, 0)
        if self.adaptive:
            duration = adaptive_green_seconds(waiting)
            self.reason = adaptive_reason(axis, waiting, duration)
        else:
            duration = INITIAL_GREEN_TIME
            self.reason = f"Fixed timing: {axis} green {int(duration)} s"
        self.phase = NS_GREEN if axis == "NS" else EW_GREEN
        self.green_duration = duration
        self.timer = (self.timer + duration) if carry else duration

    def _begin_em_green(self, request, carry):
        self.emergency_vehicle = request["vehicle_id"]
        self.emergency_axis = request["axis"]
        self.phase = EM_GREEN
        self.green_duration = EMERGENCY_GREEN_TIMEOUT
        self.timer = (self.timer + EMERGENCY_GREEN_TIMEOUT) if carry else EMERGENCY_GREEN_TIMEOUT
        self.reason = (f"EMERGENCY: {request['vehicle_id']} (rank {request['rank']}) on "
                       f"{request['axis']} - green held until it clears")
        self._log("emergency", f"{self.name}: {request['axis']} green granted to emergency vehicle "
                               f"{request['vehicle_id']} (priority rank {request['rank']})")

    def _end_emergency_green(self, carry):
        axis = self.emergency_axis or "NS"
        vehicle_id = self.emergency_vehicle
        self.emergency_vehicle = None
        self.emergency_axis = None
        self.cleared_axis = axis
        self._begin_yellow(axis, carry)
        if vehicle_id is not None:
            self._log("emergency", f"{self.name}: {vehicle_id} cleared - {axis} yellow {int(YELLOW_TIME)} s, "
                                   f"all-red {int(ALL_RED_TIME)} s, then normal signal operation")

    def _advance(self, counts):
        """Finish the current phase and start the next one (carries overshoot time)."""
        if self.phase == NS_GREEN:
            self._begin_yellow("NS", True)
        elif self.phase == EW_GREEN:
            self._begin_yellow("EW", True)
        elif self.phase == NS_YELLOW:
            self._begin_all_red("NS", True)
        elif self.phase == EW_YELLOW:
            self._begin_all_red("EW", True)
        elif self.phase == EM_GREEN:
            # Safety timeout: the emergency vehicle never reported clearing.
            axis = self.emergency_axis or "NS"
            self._log("alert", f"{self.name}: emergency green timed out - clearing with yellow and all-red")
            self.emergency_vehicle = None
            self.emergency_axis = None
            self.cleared_axis = axis
            self._begin_yellow(axis, True)
        elif self.phase == EM_YELLOW:
            self._begin_all_red(self.cleared_axis, True)
        elif self.phase == ALL_RED:
            if not self.requests.is_empty():
                request = self.requests.pop()
                self._pending_ids.discard(request["vehicle_id"])
                self._begin_em_green(request, True)
            else:
                self._begin_normal_green(other_axis(self.cleared_axis), counts, True)

    # ------------------------------------------------------------------
    # Main update
    # ------------------------------------------------------------------
    def update(self, dt, counts=None):
        """Advance the signal by dt seconds.

        counts = {"NS": waiting_vehicles, "EW": waiting_vehicles} is used
        when a new normal green phase starts (adaptive timing).
        """
        if counts is None:
            counts = {"NS": 0, "EW": 0}

        # 1) Emergency preemption while a normal green is running.
        if self.phase in (NS_GREEN, EW_GREEN) and not self.requests.is_empty():
            current_axis = "NS" if self.phase == NS_GREEN else "EW"
            top = self.requests.peek()
            if top["axis"] == current_axis:
                # Same axis is already green: hold it for the emergency vehicle.
                request = self.requests.pop()
                self._pending_ids.discard(request["vehicle_id"])
                self._begin_em_green(request, carry=False)
            else:
                # Conflicting request: never switch green instantly to green.
                self._log("emergency", f"{self.name}: {current_axis} green cut short for emergency "
                                       f"{top['vehicle_id']} - yellow {int(YELLOW_TIME)} s, all-red {int(ALL_RED_TIME)} s required first")
                self._begin_yellow(current_axis, carry=False)

        # 2) Count down and finish phases whose timer has expired.
        self.timer -= dt
        guard = 0
        while self.timer <= 0.0 and guard < 10:
            guard += 1
            self._advance(counts)


class Intersection:
    """A signal-controlled intersection with one FIFO queue per approach direction."""

    DIRECTIONS = ("N", "S", "E", "W")

    def __init__(self, node_id, name, x, y, log=None, adaptive=True):
        self.id = node_id
        self.name = name
        self.x = x
        self.y = y
        self.signal = SignalController(name, log=log, adaptive=adaptive)
        self.queues = {d: Queue() for d in self.DIRECTIONS}
        self.release_timers = {d: 0.0 for d in self.DIRECTIONS}

    def enqueue(self, vehicle, direction):
        """An ordinary vehicle stopped by a red/yellow signal joins its approach queue."""
        vehicle.in_queue = True
        vehicle.queue_dir = direction
        self.queues[direction].enqueue(vehicle)

    def counts(self):
        """Total waiting ordinary vehicles per axis."""
        return {
            "NS": self.queues["N"].size() + self.queues["S"].size(),
            "EW": self.queues["E"].size() + self.queues["W"].size(),
        }

    def queue_snapshot(self):
        return {d: self.queues[d].size() for d in self.DIRECTIONS}

    def release_ready(self, dt, interval):
        """Release queued vehicles on green approaches at the service rate.

        At most one vehicle per approach is released every `interval` seconds,
        which models a configurable service rate and safe spacing. Ordinary
        vehicles leave in strict FIFO order.
        """
        released = []
        for d in self.DIRECTIONS:
            if self.signal.light_for_dir(d) != GREEN:
                self.release_timers[d] = 0.0
                continue
            self.release_timers[d] = max(0.0, self.release_timers[d] - dt)
            if self.release_timers[d] <= 0.0 and not self.queues[d].is_empty():
                vehicle = self.queues[d].dequeue()
                vehicle.in_queue = False
                vehicle.queue_dir = None
                vehicle.released = True
                self.release_timers[d] = interval
                released.append(vehicle)
        return released
