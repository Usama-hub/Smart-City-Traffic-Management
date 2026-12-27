# Project State

Last updated: 2026-12-25

Coursework: **Project #3 - Smart City Traffic Management and Emergency Route System**
(city: Mianwali, Punjab, Pakistan). Python 3 + Pygame, offline desktop app.

## Overall status

Feature-complete for the coursework specification. All deliverables exist, the
full unit test suite passes, benchmarks have been run and saved, and all
documentation is written.

## Completed

### Core data structures (hand-written, no built-in queue/heap/list classes)
- `queue_ds.py` - linked FIFO `Queue` with `front` / `rear` pointers, O(1)
  `enqueue` / `dequeue` / `peek` / `is_empty` / `size`.
- `priority_queue.py` - binary min-heap `MinHeap` on a Python list with
  `(priority, counter, item)` entries, FIFO tie-breaking, `push`, `pop`,
  `pop_with_priority`, `peek`, `peek_priority`, `is_empty`, `size`, `clear`.
- `linked_list.py` - singly linked `VehicleList` with `head` / `tail`,
  duplicate-ID rejection on `insert`, `search`, `delete`, `display`, `to_list`.
- `stack_ds.py` - linked LIFO `EventStack(max_size=300)`, `push`, `pop`, `peek`,
  `is_empty`, `size`, `recent(n)`, trims the oldest event when full.
- `graph.py` - weighted undirected `Graph` as adjacency lists (`node -> [Road]`)
  plus a `road_id -> Road` dict; `Road` stores id, name, endpoints, distance,
  capacity, live vehicle count, background load, time factor, status, density,
  congestion level and estimated travel time.

### Map, vehicles, signals, routing, simulation
- `map_data.py` - 12 Mianwali locations, 20 roads, 5 signal intersections
  (Clock Tower, General Bus Stand, Kalabagh Chowk, Jinnah Stadium, District
  Courts), DHQ Hospital, `DATA_NOTE` clearly stating the map is sample /
  not verified data.
- `vehicles.py` - 7 vehicle types (Car, Motorcycle, Bus, Truck, Ambulance, Fire
  Brigade, Rescue Vehicle) with prefix, speed, size, colour and priority rank;
  `Vehicle` record with route, progress, state, wait time, ETA, request state.
- `traffic_signals.py` - two-phase 6-step signal cycle (25 / 3 / 2 / 25 / 3 / 2),
  adaptive green timing (0-3 -> 15 s, 4-8 -> 25 s, 9+ -> 40 s) at green start,
  emergency preemption via the custom min-heap (`request_priority`,
  `release_priority`, `cancel_priority`), conflict-safe yellow -> all-red
  transitions, `is_safe()`, countdown, reason text; `Intersection` with four
  FIFO approach queues and service-rate release (`release_ready`).
- `routing.py` - manual Dijkstra with `MinHeap`, `distance` and `time` modes,
  open roads only, stops when the destination is popped, clear messages for
  invalid start / destination / same location / disconnected network.
- `simulation.py` - state machine READY / RUNNING / PAUSED, fixed `SIM_DT = 0.05`
  step, speeds 1x / 2x / 5x on one simulation clock, frame-time clamp (0.1 s,
  max 40 steps per frame), no `time.sleep()`; 7 vehicle types with safe spacing
  and no overlap; signal queues and service rate; adaptive timing; emergency
  dispatch on fastest route with live ETA; approach detection (280 px) and
  priority requests; rerouting on road closure / reopening, stranded vehicles
  and recovery; road management (`close_road`, `reopen_road`, `update_density`,
  `update_travel_time`, `reset_road`, `select_road`, `select_next_road`);
  planned-route refresh; event stack logging; alerts; `stats()` for the
  dashboard; `vehicle_position()` and `emergency_route_points()` for drawing.
- `ui.py` + `main.py` - Pygame window (1440 x 900): left map (roads coloured by
  congestion with legend, lane vehicles, emergency halos, signal badges with
  lamps and countdown, route highlights, Signal Inspector, alert banner), right
  panel with tabs Monitor / Route / Emergency / Roads / Events, bottom bar with
  START / PAUSE / RESUME / RESET / 1x / 2x / 5x / VIEW TRAFFIC HISTORY and the
  status message; keyboard shortcuts (SPACE, R, 1, 2, 3, TAB, H, ESC); mouse
  wheel scrolling; every button wired to a working action.

### Tests, benchmarks, documentation
- `test_project.py` - 72 unittest tests covering all 24 required areas plus
  headless UI click-through tests (dummy SDL video driver).
- `benchmark.py` + `benchmark_results.md` - `time.perf_counter()` benchmarks at
  N = 100, 500, 1000, 5000, 3 repeats each (average / best / worst), with
  comparisons of heap Dijkstra vs linear-scan Dijkstra, linked queue vs
  `list.pop(0)`, min-heap push/pop and vehicle list insert/search.
- `COMPLEXITY.md` - best / average / worst / space analysis for every data
  structure and algorithm, adjacency list vs matrix, heap vs linear-scan
  Dijkstra, linked queue vs array queue with shifting, simulation step cost,
  honest notes on `VehicleList.insert` O(N^2) for N inserts and stack trimming.
- `README.md` - overview, libraries, installation, how to run, controls,
  features, data structures, algorithms, project structure, testing, benchmark
  summary, known limitations.
- `requirements.txt` - `pygame>=2.5.0`.
- `PROJECT_STATE.md` - this file.

## Remaining tasks

None against the coursework specification. Optional future enhancements (not
required, not started):

- Replace sample map data with verified Mianwali road data (all in `map_data.py`).
- Double-linked stack or ring buffer to make event trimming O(1).
- O(1) duplicate check in `VehicleList.insert` (e.g. an auxiliary set of IDs).
- Configurable parameters from a settings file instead of module constants.

## Current bugs

None known. All 72 tests pass and the full click-through of every tab and control
was verified visually under the dummy video driver on 2026-12-25.

Bugs found and fixed during development:

1. **Stop-line check let queued vehicles creep through red lights**
   (`Simulation._move_vehicle`). The condition `progress < stop_pos - 1e-9`
   excluded a vehicle standing exactly at `stop_pos`, so once a vehicle stopped
   exactly on the line, the next step skipped the signal constraint and the
   vehicle drove through red while leaving a ghost entry in the approach queue.
   Fixed to `progress <= stop_pos + 1e-9`. After the fix, queues genuinely
   accumulate, so traffic parameters were re-tuned (see decisions below).
2. **Vehicle on a just-closed road was not rerouted** (`Simulation.close_road`).
   The loop skipped vehicles whose remaining roads did not include the closed
   road, which also skipped a vehicle currently driving on it. Such a vehicle
   now keeps the closed road it is on (no teleporting) and is rerouted from its
   next node immediately, so the reported route recalculation count, the
   highlighted route and the ETA are consistent for every affected vehicle. A
   test assertion in area 19 covers this.
3. **`Simulation.add_vehicle` could raise on invalid type/mode**; it now returns
   `None` for an invalid vehicle type or invalid mode.
4. **Benchmark trend text was wrong for `VehicleList.insert`** (described the
   append as O(1) per insert); rewritten to state the measured O(N^2) behaviour
   caused by the duplicate-ID scan.

## Important decisions

- **Manual data structures only.** No `queue.Queue`, `deque`, `heapq`, `set`-based
  FIFO, etc. for the five core structures. `dict` and `list` are used only as
  storage inside the graph, heap and adjacency lists, and for small name tables.
- **Emergency vehicles are exempt from `MAX_ACTIVE_VEHICLES`** (48 ordinary) so a
  dispatch is never refused because of ordinary traffic volume; the ordinary cap
  keeps the linked list and memory bounded.
- **Closed-road rule:** no new vehicle may enter a closed road; a vehicle already
  on a closed road finishes that road (no teleportation) and is rerouted from the
  next node to its destination on the fastest available route; if no route
  exists it becomes Stranded at the next node with a warning; reopening the road
  retries stranded vehicles automatically from their current position; new
  dispatches are refused with a message when no route exists.
- **Emergency preemption:** a same-axis request holds the running green
  (`EM_GREEN`), a conflicting request cuts the current green short with 3 s
  yellow + 2 s all-red first; the emergency green has a 20 s safety timeout;
  clearance ends with yellow + all-red before normal adaptive operation or the
  next pending request. Requests are ordered by `(rank, arrival)` in a min-heap:
  Ambulance (1) > Fire Brigade (2) > Rescue Vehicle (3) > ordinary (4).
- **Adaptive timing** is evaluated only when a normal green begins, using the
  waiting counts of both axes; yellow and all-red are fixed; the first green
  after reset uses the fixed 25 s initial timing.
- **Travel time formula:** `base_time * time_factor * (1 + 1.5 * density)` with
  base speed 30 km/h; `UPDATE TRAVEL TIME` cycles the factor through
  1.00 / 1.25 / 1.50 / 1.75 / 2.00 / 0.75; `UPDATE DENSITY` adds +2 background
  vehicles wrapping at capacity; `RESET ROAD` clears both.
- **Tuned demonstration constants** (after the stop-line fix): `SPAWN_INTERVAL =
  0.50 s` (+0..0.4 random), `RELEASE_INTERVAL = 0.50 s`, `INITIAL_FLEET = 12`.
  Measured profile (seed 42, 120 s): about 37 active, 171 arrived, average wait
  about 10.9 s, 5 congested roads (1 high); 300 s with disturbances: 395
  arrived, 33 active, 0.25-0.27 ms per step.
- **Wheel scrolling** works only while the pointer is over the right panel (road
  table or event list), so the map area stays free for clicks.
- **Event history is capped at 300** (`EVENT_HISTORY_LIMIT`); the stack keeps the
  newest events and trims the oldest, which is documented as a bounded O(300)
  trim.
- **Sample map data is clearly labelled**: on-screen notice, `DATA_NOTE`, module
  docstring and README all state it is approximate and not verified.

## Last successful runs (2026-12-25)

| Check | Command | Result |
|---|---|---|
| Unit tests | `python -m unittest test_project` | **Ran 72 tests in 7.349 s - OK** (after the final `close_road` reroute fix and its test assertion; the run before that was 72 tests in 7.238 s - OK) |
| Benchmarks | `python benchmark.py` | Completed; wrote `benchmark_results.md` (2026-12-25 14:40 UTC, CPython 3.13.14, Windows-11-10.0.26300-SP0, 3 repeats, sizes 100 / 500 / 1000 / 5000) |
| Engine timing | ad-hoc script: 6000 steps with periodic dispatch / close / reopen / density / plan_route, two runs (before and after the final `close_road` fix) | 1.51 s / **0.251 ms per step** and 1.61 s / **0.269 ms per step**; sim 300 s, 395 arrived, 33 active in both runs |
| Route planning timing | ad-hoc script: 10 000 x `Simulation.plan_route` (time mode, L2 -> L6), two runs | **108.2 us** and **121.9 us** average |
| Visual check | headless screenshots (dummy SDL driver, then deleted) of Monitor, Route, Emergency, Roads, Events and Reset states | All tabs render; emergency green, closure, highlights, alert banner and history verified |

Environment: Windows 11 (10.0.26300), Python 3.13.14, Pygame 2.6.1 (SDL 2.28.4).

## Next step

Open `python main.py`, start the simulation and do a manual playthrough on a real
display: check the initial queue build-up at Clock Tower and Kalabagh Chowk,
dispatch an Ambulance during EW green to observe the cut-short sequence, close a
road used by an active emergency route, then reopen it. If the traffic density
feels too light or too heavy on a real monitor, adjust `SPAWN_INTERVAL` /
`RELEASE_INTERVAL` / `INITIAL_FLEET` at the top of `simulation.py` (re-run
`python -m unittest test_project` after any change).
