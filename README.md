# Smart City Traffic Management and Emergency Route System

A desktop traffic simulation and route-planning application for **Mianwali, Punjab,
Pakistan**, built as a Data Structures and Algorithms (DSA) course project.

The application is a single offline Pygame program. It simulates a small road
network (12 locations, 20 roads, 5 signal-controlled intersections, 1 hospital)
with ordinary and emergency vehicles, adaptive traffic signals, manual Dijkstra
routing and road management. Every core data structure is implemented by hand:
a weighted graph, a linked FIFO queue, a binary min-heap priority queue, a
singly linked vehicle record list and a linked event stack.

## Map data notice

The location and road names are inspired by real Mianwali landmarks (Clock Tower /
Ghanta Ghar, DHQ Hospital, Kalabagh Chowk, Jinnah Stadium, Railway Station, etc.),
but **the coordinates, road connections, distances, capacities and signal
placements are sample data created for this coursework and are not verified
road data**. The notice is shown on the map and stored in `map_data.DATA_NOTE`.
All map data lives in `map_data.py`, so it can be replaced with verified data
without touching the simulation code.

## Libraries used

- **Python 3** (developed and tested on CPython 3.13.14)
- **Pygame** (tested with 2.6.1) - the only third-party library; used for the
  window, drawing, fonts, input events and the frame clock
- Standard library only for everything else: `math`, `random`, `time`,
  `datetime`, `platform`, `sys`, `os`, `unittest`

No web framework, database, network access or external service is used. The
application runs completely offline.

## Installation

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
```

`requirements.txt` contains only `pygame>=2.5.0`.

## How to run

| Task | Command |
|---|---|
| Start the application | `python main.py` |
| Run the unit test suite | `python -m unittest test_project -v` |
| Run the benchmarks (writes `benchmark_results.md`) | `python benchmark.py` |
| Benchmarks with a custom repetition count | `python benchmark.py --repeats 5` |

The window is 1440 x 900. A run needs no arguments, no data files and no network.

## Window layout

- **Left (980 x 780): the map.** Roads are coloured by live congestion, vehicles
  are drawn on their lane, signal intersections show NS/EW lamps and a countdown,
  and a legend, the signal inspector for the selected intersection and the alert
  banner are drawn over the map.
- **Right (460 px): the control panel** with five tabs: `Monitor`, `Route`,
  `Emergency`, `Roads`, `Events`.
- **Bottom bar:** `START`, `PAUSE`, `RESUME`, `RESET`, speed buttons `1x`, `2x`,
  `5x`, `VIEW TRAFFIC HISTORY`, and the status message of the last action.

## Controls

### Bottom bar (always visible)

| Button | Action |
|---|---|
| `START` | Start the simulation from READY (or after RESET) |
| `PAUSE` | Freeze the simulation clock, signals and vehicle movement |
| `RESUME` | Continue from PAUSED |
| `RESET` | Restore the initial state: time 0, speed 1x, all roads open, default density/time factors, signals reset, 12 ordinary vehicles |
| `1x` / `2x` / `5x` | Change the simulation speed (same simulation clock, only more fixed steps per real second) |
| `VIEW TRAFFIC HISTORY` | Open the `Events` tab (newest events first) |

Buttons that are not valid in the current state are shown disabled and explain
the reason in the status bar. Every action is also available from the keyboard:

| Key | Action |
|---|---|
| `SPACE` | Start when READY, pause when RUNNING, resume when PAUSED |
| `R` | Reset |
| `1` / `2` / `3` | Speed 1x / 2x / 5x |
| `TAB` | Next panel tab |
| `H` | View traffic history (`Events` tab) |
| `ESC` | Quit |

### Mouse on the map

- **Click a road:** selects it (cyan outline), opens its live info card in the
  `Roads` tab and shows density, level, capacity, distance, estimated time and
  time factor.
- **Click an intersection or its signal badge:** selects it and shows the
  Signal Inspector (phase, lights, countdown, timing reason, approach queues,
  pending priority requests).
- **Mouse wheel:** scrolls the road table or the event list while the pointer is
  over the right panel.

### Right-panel tabs

**Monitor** - live dashboard with 10 metrics: total vehicles, moving, waiting,
active emergencies, congested roads (with the number of High roads), closed
roads, simulation time, average waiting time, emergency ETA and arrived
vehicles. Below it are clickable signal cards for the 5 intersections and the
list of the most congested roads with their live density and level.

**Route** - choose `FROM` and `TO` with the `<` / `>` selectors, pick
`Shortest Distance` or `Fastest Time`, press `CALCULATE ROUTE`. The route is
highlighted on the map in cyan and the panel lists distance, estimated time,
travel time in the selected mode, the path and every road on the route. The
result refreshes automatically when roads close, reopen or change density /
travel time. Invalid start, same start and end, or no available route produce a
clear message instead of a route.

**Emergency** - choose the vehicle type (`Ambulance`, `Fire Brigade` or
`Rescue Vehicle`), `FROM` and `TO`, then press `DISPATCH EMERGENCY VEHICLE`.
The vehicle is routed on the fastest available route, highlighted in pink,
animates on the map and gets a live ETA. The list of active emergencies shows
the route and the current signal status (approaching, priority requested,
emergency green, stranded, etc.).

**Roads** - the road table (scrollable with `^` / `v`) and the actions
`SELECT ROAD`, `CLOSE ROAD`, `REOPEN ROAD`, `UPDATE DENSITY`,
`UPDATE TRAVEL TIME`, `RESET ROAD`. `SELECT ROAD` cycles through all roads;
a row in the table can also be clicked. Each action logs an event and shows a
message.

**Events** - the recent traffic event history (stack size shown as `n / 300`),
newest first, with `< Newer` / `Older >` navigation. Events include signal
phase changes, emergency priority requests, emergency green grants and
clearance, road closures and reopenings, reroutes, stranded vehicles and
arrivals.

## Features

### Map and roads

- 12 Mianwali locations, 20 undirected roads, 5 signal-controlled intersections
  (Clock Tower, General Bus Stand, Kalabagh Chowk, Jinnah Stadium, District
  Courts) and DHQ Hospital.
- Every road stores: `road_id`, `name`, `from`/`to` endpoints, `distance_km`,
  `capacity`, live `vehicles_on`, background load, `time_factor`, estimated
  travel time and `status` (Open / Closed).
- Colour legend: **Green** Low density, **Yellow** Medium density, **Red**
  High density, **Gray** Closed.
- The map legend, live road colours, click inspection (road card and Signal
  Inspector) and the alert banner make every vehicle, road and signal readable.

### Traffic simulation

- Seven vehicle types: Car, Motorcycle, Bus, Truck, Ambulance, Fire Brigade,
  Rescue Vehicle. Each has its own ID prefix, speed, length, width, colour and
  priority rank (Ambulance 1, Fire Brigade 2, Rescue Vehicle 3, ordinary 4).
- Each vehicle has a unique ID, type, origin, destination, current road and
  position, state (Moving / Waiting / Stranded / Arrived), wait time, live ETA
  for emergencies, and start time. Duplicate IDs are rejected by the linked list.
- Fixed simulation step `SIM_DT = 0.05 s`. The main loop uses
  `pygame.time.Clock().tick(60)` to pace frames and **never calls `time.sleep()`**;
  a slow frame adds at most 0.1 s of real time and at most 40 catch-up steps.
- Vehicles move at constant per-type speed, keep a safe bumper-to-bumper gap
  (`MIN_GAP = 6 px`), cannot overlap or teleport, and are drawn on the right-hand
  lane. Emergency vehicles use the road centre line.
- Speeds 1x, 2x, 5x all advance the same simulation clock by a different number
  of identical fixed steps (verified by tests).
- 12 ordinary vehicles exist at reset; new ordinary vehicles spawn every
  0.5-0.9 s up to 48 active ordinary vehicles. Emergency dispatches are never
  refused because of the ordinary cap.

### Congestion and travel time

- Density = `(vehicles_on + background_load) / capacity`.
- Level: **Low** if density < 0.40, **Medium** if 0.40 <= density < 0.75,
  **High** if density >= 0.75, **Closed** for closed roads.
- Free-flow time = `distance_km / 30 km/h * 60` minutes.
- Estimated travel time = `base_time * time_factor * (1 + 1.5 * density)`, so it
  rises with congestion and with the road-work factor. `UPDATE TRAVEL TIME`
  cycles `time_factor` through 1.00, 1.25, 1.50, 1.75, 2.00, 0.75.
- `UPDATE DENSITY` adds background load (cycling at capacity), `RESET ROAD`
  restores factor 1.0 and background load 0.

### Traffic signals

- Each signal runs a two-phase, six-step cycle (60 s with the fixed initial
  timing): NS GREEN 25 s -> NS YELLOW 3 s -> ALL RED 2 s -> EW GREEN 25 s ->
  EW YELLOW 3 s -> ALL RED 2 s (the first green uses the fixed 25 s timing and
  its reason is displayed).
- Conflicting greens are impossible: the controller only moves from a green to
  yellow to all-red before the other axis can receive green. `is_safe()` is
  checked throughout the tests and the long stability run.
- **Adaptive green timing** at the start of each normal green, based on the
  number of vehicles waiting on that axis: 0-3 -> 15 s, 4-8 -> 25 s, 9+ -> 40 s.
  Yellow and all-red are fixed. The reason and the waiting counts are shown in
  the Signal Inspector. Axes alternate, so no approach starves.
- **Queues:** ordinary vehicles stopped at red or yellow join the FIFO queue of
  their approach direction (N, S, E, W). At green, queued vehicles are released
  from the front at a configurable service rate (`RELEASE_INTERVAL = 0.50 s` per
  approach), one at a time.
- Vehicles stop at the stop line (26 px before the intersection centre) and
  never cross on yellow or red. Emergency vehicles do not use the normal queues;
  they pass only on `EM_GREEN` of their axis.

### Emergency priority

- Priority order: Ambulance > Fire Brigade > Rescue Vehicle > ordinary traffic.
  Requests at a signal are kept in a min-heap keyed by `(rank, arrival order)`,
  so the highest-priority request is served first and ties are served FIFO.
- Sequence for an emergency vehicle approaching a signal:
  1. **Approach:** detection within 280 px of the stop line; the vehicle sends a
     priority request for its approach axis.
  2. **Request:** the request is logged and shown in the inspector.
  3. **Safe transition:** if the conflicting axis is green it is cut short with
     yellow (3 s) and all-red (2 s); if the emergency axis is already green the
     green is simply held.
  4. **Emergency green:** `EM_GREEN` is granted to the emergency axis, with a
     20 s safety timeout if the vehicle never clears.
  5. **Pass:** the emergency vehicle drives through the intersection.
  6. **Return to normal:** when the vehicle clears, the axis goes yellow (3 s) ->
     all-red (2 s) -> normal adaptive operation (or the next pending request).
- The signal never switches green-to-green instantly for a conflicting request.
- Dispatch uses the **Fastest Time** route and highlights it in pink on the map,
  with a live ETA based on remaining distance and vehicle speed.

### Road closures and rerouting

- `CLOSE ROAD` marks a road closed: it turns gray, is removed from the routing
  graph (Dijkstra never uses closed roads, in either mode), blocks new vehicle
  entries, cancels spawning on it, and triggers rerouting for affected vehicles
  and the planned route.
- A vehicle **already on a closed road** finishes that road (there is no safe
  way to remove it mid-road without teleporting) and then continues on the newly
  computed fastest route from the next node, highlighted on the map with an
  updated ETA.
- If a route cannot be found, the emergency vehicle becomes **Stranded** with a
  warning event and an on-map `NO ROUTE` tag; it takes no new signal requests.
- `REOPEN ROAD` restores the road and automatically retries stranded vehicles
  from their current position. New emergency dispatches are refused with a clear
  message when no route exists.

## Data structures (all hand-written)

| Structure | File | Used for |
|---|---|---|
| Weighted **Graph** (adjacency list) | `graph.py` | Road network; `Road` objects shared by both endpoint lists so closing/reopening is an O(1) status change |
| Linked FIFO **Queue** (front / rear) | `queue_ds.py` | N, S, E, W approach queues at each signal; FIFO release at the service rate |
| Binary min-heap **PriorityQueue** (`MinHeap`) | `priority_queue.py` | Dijkstra's frontier (priority = tentative distance/time) and signal emergency requests (priority = `(rank, arrival)`) |
| Singly linked **VehicleList** (head / tail) | `linked_list.py` | Vehicle records; insert at tail, duplicate-ID rejection, search, delete, display |
| Linked **EventStack** (bounded, LIFO) | `stack_ds.py` | Recent traffic events, newest on top, capacity `EVENT_HISTORY_LIMIT = 300` |

Built-in containers such as `dict` and `list` are used only as storage inside
these implementations and for small lookups (e.g. node name tables). See
`COMPLEXITY.md` for the full best / average / worst / space analysis and the
measured comparisons.

## Algorithms

- **Dijkstra (`routing.py`)** - manual implementation with the custom min-heap
  and lazy deletion. Two weight modes: `distance` (minimise total km) and `time`
  (minimise total estimated minutes, which includes live density and road-work
  factors). Only open roads are relaxed. Stops when the destination is popped.
  O((V + E) log V) time. Invalid locations, same start and end, and disconnected
  networks return a `RouteResult` with `found = False` and an explanatory
  message. The planned route refreshes automatically when road conditions
  change; affected vehicle routes are recomputed on closure/reopening.
- **Adaptive signal timing** - waiting-band lookup (15 / 25 / 40 s) evaluated at
  the start of each normal green; yellow and all-red are fixed.
- **Emergency preemption state machine** - request heap, conflict-safe
  transition (yellow -> all-red), emergency green hold, clearance and return to
  normal, all inside `SignalController` (`traffic_signals.py`).
- **Traffic flow** - per-step vehicle update in `simulation.py`: signals advance
  first, queued vehicles are released on green at the service rate, then
  vehicles move in front-to-back order per lane stream (safe spacing and stop
  line constraints), then road density counts and emergency ETAs are refreshed.

## Project structure

| File | Purpose |
|---|---|
| `main.py` | Entry point (`python main.py`) |
| `ui.py` | Pygame window, map drawing, right-panel tabs, controls, event handling |
| `simulation.py` | Simulation state machine, spawning, movement, emergency preemption, rerouting, road operations, dashboard statistics |
| `traffic_signals.py` | `SignalController` (two-phase cycle, adaptive timing, emergency preemption) and `Intersection` (queues, release rate) |
| `routing.py` | Dijkstra and `RouteResult` |
| `vehicles.py` | `Vehicle` record and vehicle type specifications |
| `map_data.py` | Sample Mianwali map (locations, roads, `DATA_NOTE`, `build_graph`) |
| `graph.py` | `Graph` (adjacency list) and `Road` (density, estimated time, status) |
| `queue_ds.py` | Linked FIFO `Queue` |
| `priority_queue.py` | Binary min-heap `MinHeap` |
| `linked_list.py` | Singly linked `VehicleList` |
| `stack_ds.py` | Linked `EventStack` |
| `test_project.py` | Unit test suite (72 tests) |
| `benchmark.py` | Benchmark script (`time.perf_counter()`, repeated runs) |
| `benchmark_results.md` | Measured results at N = 100, 500, 1000, 5000 |
| `COMPLEXITY.md` | Complexity analysis and comparisons |
| `README.md`, `PROJECT_STATE.md` | Documentation and project status |
| `requirements.txt` | `pygame>=2.5.0` |

## Testing

Run the full suite (about 8-10 seconds):

```bash
python -m unittest test_project -v
```

The suite covers all 24 required areas, tagged in the test docstrings:

1. Graph creation (12 nodes, 20 roads, 5 signals, hospital, symmetric adjacency, connectivity)
2. Road insertion and validation; close / reopen
3. FIFO queue
4. Min-heap priority queue (order, tie-break, invariant, empty errors)
5. Linked vehicle list (insert, duplicate rejection, search, delete, display)
6. Event stack
7. Dijkstra shortest distance (checked against a Floyd-Warshall reference for all 132 ordered pairs)
8. Dijkstra fastest time (checked against Floyd-Warshall with random loads/factors; congestion changes the choice)
9. Closed roads never used; detour in time mode
10. Invalid locations, same start/end, disconnected network, invalid mode
11. Duplicate vehicle IDs
12. Empty queue / empty heap / empty stack behaviour
13. Signal phase transitions, timing (25/28/30/55/58/60 s), conflict-free lights
14. Countdown
15. Adaptive timing bands, reasons, no starvation
16. Vehicle stops at red / yellow and joins the queue
17. Vehicle moves on green at the service rate
18. Emergency priority order and full preemption sequence, detection distance, request heap
19. Emergency rerouting on road closure, stranded vehicles, reopening recovery, vehicles on closed roads, ETA updates, no-route refusal
20. Vehicle arrival, planned route refresh, road management updates
21. Pause / resume, speeds on the same clock, frame-time clamp
22. Reset
23. Invalid actions, vehicle specifications, live statistics, position geometry
24. Long-running stability (6000 steps with random dispatches, closures, reopenings, density/time changes; signal safety, invariants, bounded history, per-step time)

There are also headless UI tests (dummy SDL video driver) that click through
every button, tab, map click path and keyboard shortcut.

## Benchmarks

`python benchmark.py` measures with `time.perf_counter()`, repeats each
measurement (default 3 times, `--repeats N` to change), and writes average, best
and worst values with environment details into `benchmark_results.md`. Current
results (this machine, CPython 3.13.14, Windows 11):

| Benchmark | N = 100 | N = 500 | N = 1000 | N = 5000 |
|---|---:|---:|---:|---:|
| Dijkstra heap avg (ms) | 0.935 | 11.346 | 9.999 | 80.408 |
| Dijkstra linear scan avg (ms) | 0.802 | 28.433 | 60.375 | 2458.897 |
| Min-heap push + pop avg (ms) | 0.852 | 4.209 | 10.351 | 65.830 |
| Linked queue enqueue + dequeue avg (ms) | 0.095 | 0.409 | 0.806 | 4.852 |
| `list.pop(0)` queue avg (ms) | 0.030 | 0.120 | 0.254 | 4.623 |
| VehicleList insert N records avg (ms) | 0.503 | 12.066 | 46.446 | 1189.510 |
| VehicleList search avg (us/lookup) | 4.57 | 22.22 | 45.86 | 244.75 |

The engine itself was additionally timed at 0.25-0.27 ms per fixed step over
6000 steps with periodic dispatches, closures, reopenings and route planning
(two runs), and a `plan_route` call on the 12-location map averages 108-122 us.
See `benchmark_results.md` and `COMPLEXITY.md` for the analysis of these trends.

## Known limitations

- **Sample map data:** road connections, coordinates, distances, capacities and
  signal placements are approximate coursework data, not verified Mianwali road
  data (marked `not verified` in `map_data.DATA_NOTE`).
- **Vehicles move at constant speed** along a straight centre line per road with
  a fixed lane offset; there is no car-following acceleration model, no turning
  lanes and no collision physics other than the safe-spacing rule.
- **Discrete fixed-step simulation:** `SIM_DT = 0.05 s`; at 5x speed the motions
  are coarser in wall-clock time but identical in simulation time.
- **Emergency vehicles are exempt from `MAX_ACTIVE_VEHICLES`** (48 ordinary);
  dispatches are always accepted if a route exists. The ordinary cap keeps the
  linked list and memory bounded.
- **Vehicle already on a closed road** finishes that road and then reroutes from
  the next node (it is not teleported off the road).
- **Emergency green safety timeout** is 20 s; a slow emergency vehicle that does
  not clear in time releases the intersection through yellow and all-red.
- **Priority detection distance** is 280 px before the stop line; an emergency
  vehicle and the request heap are re-evaluated every step.
- **Waiting count** in the dashboard is every stored vehicle that is not moving
  (so it includes vehicles waiting at signals and stranded vehicles). **Average
  waiting time** is the total waiting time of arrived vehicles plus vehicles
  still in the list, divided by the number of vehicles created in the current
  run (arrived + still stored), so it is a per-vehicle average, not an average
  over only those that waited.
- **Parameters are demonstration values** (`SPAWN_INTERVAL = 0.50 s`,
  `RELEASE_INTERVAL = 0.50 s`, `INITIAL_FLEET = 12`, thresholds 0.40 / 0.75,
  base speed 30 km/h, time factor 1.5, 15/25/40 s adaptive bands, 25/3/2 s
  signal timings); they are defined as constants at the top of the relevant
  modules and can be tuned.
- **`VehicleList.insert` is O(N) per insert** because duplicate IDs are checked
  with a linear search; fine for the bounded demo traffic, documented in
  `COMPLEXITY.md`.
- **Event history is bounded at 300 events**; older events are trimmed (the
  linked stack walks to the bottom to do so, a bounded O(300) cost).
- **Single scenario / single city map:** the map is fixed in `map_data.py`;
  there is no map editor or file loader.
- **UI requires a display** (or SDL dummy driver for the headless tests); there
  is no web or mobile version.
