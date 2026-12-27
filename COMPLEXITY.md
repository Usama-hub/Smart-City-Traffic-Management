# Complexity Analysis

This document analyses the time and space complexity of the data structures and
algorithms implemented in the project. All five core data structures (weighted
graph, FIFO queue, binary min-heap, vehicle linked list, event stack) are written
by hand. Python's built-in `dict` (hash table) and `list` (dynamic array) are used
only as the underlying storage: a `dict` for node/road lookups in the graph and a
`list` as the array inside the binary heap and behind each adjacency list.

## Notation

| Symbol | Meaning |
|---|---|
| `V` | number of locations (graph vertices); 12 in the sample Mianwali map |
| `E` | number of roads (undirected edges); 20 in the sample map |
| `N` | number of elements currently stored in a structure |
| `A` | active vehicles in the simulation (ordinary + emergency); ordinary capped at 48 |
| `R` | pending emergency priority requests at one signal |
| `M` | event stack capacity (`EVENT_HISTORY_LIMIT` = 300) |
| `S` | signal-controlled intersections; 5 in the sample map |

"Average" for `dict` lookups assumes a good hash function (no adversarial key
collisions), which is the standard assumption for Python dictionaries. The
worst-case column for `dict`-backed operations therefore lists the amortised
`dict` bound, not a pathological `O(V)` collision chain.

## 1. Summary - data structures

| Structure (file) | Operation | Best | Average | Worst | Extra space |
|---|---|---|---|---|---|
| **Graph** (`graph.py`) | `add_node` | O(1) | O(1) | O(V)* | O(1) |
| adjacency list | `add_road` | O(1) | O(1) | O(V)* | O(1) (two list appends) |
| | `get_road`, `close_road`, `reopen_road` | O(1) | O(1) | O(V)* | O(1) |
| | `neighbors(v, only_open)` | O(1) | O(deg(v)) | O(deg(v)) | O(deg(v)) result |
| | whole graph | - | - | - | **O(V + E)** |
| **Queue** (`queue_ds.py`) | `enqueue` | O(1) | O(1) | O(1) | O(1) node |
| singly linked, front/rear | `dequeue` | O(1) | O(1) | O(1) | releases one node |
| | `peek`, `is_empty`, `size` | O(1) | O(1) | O(1) | O(1) |
| | whole queue | - | - | - | O(N) |
| **MinHeap** (`priority_queue.py`) | `push` | O(1) no sift | O(1) for random keys | O(log N) | O(1) amortised append |
| binary min-heap in a `list` | `pop` / `pop_with_priority` | O(log N) | O(log N) | O(log N) | O(1) |
| | `peek`, `is_empty`, `size` | O(1) | O(1) | O(1) | O(1) |
| | whole heap | - | - | - | O(N) |
| **VehicleList** (`linked_list.py`) | `insert` (append + duplicate check) | O(1) empty list, O(N) otherwise | O(N) | O(N) | O(1) node |
| singly linked, head + tail | `search` | O(1) head | O(N) | O(N) | O(1) |
| | `delete` | O(1) head | O(N) | O(N) | O(1) |
| | `display`, `to_list` | O(N) | O(N) | O(N) | O(N) result |
| | whole list | - | - | - | O(N) |
| **EventStack** (`stack_ds.py`) | `push` while size < M | O(1) | O(1) | O(1) | O(1) node |
| linked LIFO, bounded | `push` when size == M (trim) | O(M) | O(M) | O(M) | drops one node |
| | `pop`, `peek`, `is_empty`, `size` | O(1) | O(1) | O(1) | O(1) |
| | `recent(k)` | O(k) | O(k) | O(min(k, N)) | O(k) result |
| | whole stack | - | - | - | O(M) = O(300) |

`*` Python `dict` operations are O(1) in the average case; the worst case for a
hash table is a linear scan of one bucket chain. This is listed for completeness
and is not a practical concern here.

## 2. Summary - algorithms

| Algorithm (file) | Time | Space |
|---|---|---|
| `dijkstra` - Shortest Distance or Fastest Time (`routing.py`) | **O((V + E) log V)** | O(V + E) graph + O(V) auxiliary + up to O(E) heap entries |
| Dijkstra with O(V) linear scan (reference only, `benchmark.py`) | O(V^2 + E) | O(V) |
| Path rebuild from parent pointers (`routing.py`) | O(V) (path length <= V) | O(V) |
| `Road.density`, `estimated_time_min`, `congestion_level` (`graph.py`) | O(1) | O(1) |
| `SignalController.update` (`traffic_signals.py`) | O(1) amortised; O(1) per phase change | O(1) |
| `SignalController.request_priority` | O(log R) | O(R) for the request heap |
| `SignalController.release_priority` | O(log R) (one pop) | O(1) |
| `SignalController.cancel_priority` | O(log R) if active green; O(R log R) worst when rebuilding the heap | O(R) |
| `Intersection.release_ready` | O(1) per step (4 fixed directions, one `dequeue` each at most) | O(1) |
| `Simulation.step` (one fixed 0.05 s step) | O(N + A log A + E + A log R) | O(N + A + E + V) |
| `Simulation.plan_route` / `dispatch_emergency` | O((V + E) log V) | O(V + E) |
| Road closure / reopening reroute for K affected vehicles | O(K * (V + E) log V) | O(V + E) per call |
| `Graph` build from `map_data.py` (`build_graph`) | O(V + E) | O(V + E) |
| `reset` | O(V + E + A + S) | O(V + E) |

## 3. Data structure details

### 3.1 Weighted Graph as an adjacency list (`graph.py`)

- `adj` is a `dict`: node ID -> `list` of `Road` objects touching that node.
- `roads` is a `dict`: road ID -> `Road` object.
- One `Road` object is stored in **both** endpoint adjacency lists, so closing or
  reopening a road is a single `O(1)` status change that both endpoints
  immediately see; no copying is needed.
- `neighbors(v, only_open=True)` walks `adj[v]`, which has exactly `deg(v)`
  entries, and skips closed roads in the same pass.
- Space: `V` list objects in `adj`, `2E` references to roads (two per undirected
  road), `E` `Road` objects, plus `V + E` `dict` entries: **O(V + E)**.

### 3.2 Linked FIFO Queue (`queue_ds.py`)

Two references, `front` and `rear`, plus a cached `_size`:

- `enqueue`: attach a new node after `rear` (or make it `front` when empty). One
  pointer change: **O(1) worst case**.
- `dequeue`: remove `front`, move `front` to `front.next`, reset `rear` when the
  queue becomes empty: **O(1) worst case**.
- `peek`, `is_empty`, `size`: **O(1)**.
- Space: one `QueueNode` per waiting vehicle, **O(N)**.

The queue is used for the four approach queues (N, S, E, W) of every signal
intersection. Each vehicle joins the back and is released from the front at a
fixed service interval (`RELEASE_INTERVAL`), so the release order is strictly
FIFO.

### 3.3 Binary Min-Heap priority queue (`priority_queue.py`)

`heap` is a Python `list` of `(priority, insertion_counter, item)` tuples:

- Priority is the first tuple field, so the smallest priority sits at index 0.
- The counter breaks ties, so equal priorities are served in FIFO order and
  `item` objects are never compared with each other (important because `dict`
  requests and node IDs could otherwise be unorderable).
- `push`: append at the end and sift up. Best case: the new entry already beats
  its parent or is the root -> O(1). For random priorities the expected number
  of sift-up steps is constant. Worst case (new minimum element): it climbs the
  tree height -> **O(log N)**.
- `pop` / `pop_with_priority`: move the last entry to the root and sift down
  through at most the tree height -> **O(log N)** in the best, average and worst
  case.
- `peek`, `peek_priority`, `is_empty`, `size`: **O(1)**.
- Space: **O(N)** tuples (one per entry).

Two users: Dijkstra's frontier (priority = tentative distance/time) and each
signal's emergency request queue (priority = `(rank, arrival_counter)` with rank
1 = Ambulance, 2 = Fire Brigade, 3 = Rescue Vehicle, so the most important
emergency is always served first and equal ranks are served in arrival order).

### 3.4 Singly linked list of vehicle records (`linked_list.py`)

`head` and `tail` references plus a cached `_size`:

- `insert`: first calls `search(vehicle.id)` to reject duplicate IDs, which is a
  walk of up to `N` nodes. The physical append at `tail` is O(1) thanks to the
  tail pointer, but the duplicate check dominates: **O(N) per insert** (best
  case O(1) only when the list is empty). Inserting `N` records therefore costs
  **O(N^2)**.
- `search`: linear walk from `head`, O(1) best (first node), **O(N)** average
  and worst.
- `delete`: linear walk keeping a `prev` pointer, unlink in O(1); O(1) best
  (head), **O(N)** average and worst. No walk to find the predecessor is needed
  beyond the search itself.
- `display`, `to_list`: one pass, **O(N)**; space O(N) for the returned list.
- Whole list: **O(N)** space, one node per vehicle record.

In the simulation the list holds every vehicle ever created in the current run
(active, stranded and arrived records stay stored for search/display), while only
active vehicles take part in movement. The active count is bounded by
`MAX_ACTIVE_VEHICLES` (48 ordinary) plus emergency vehicles, so the per-insert
walk is short in practice for a normal demo run; see section 7 for honest notes.

### 3.5 Linked Stack for recent traffic events (`stack_ds.py`)

- `push`: create a node, point it at the current `top`, move `top` -> O(1). If
  `max_size` is set and exceeded, `_drop_oldest()` walks from `top` to the node
  just above the bottom and cuts it off: **O(M)**. Since `M = 300` is a fixed
  constant, this trim is a bounded cost, but it means that once the history is
  full every push costs O(M) instead of O(1).
- `pop`, `peek`, `is_empty`, `size`: **O(1)**.
- `recent(k)`: visits the first `k` nodes from `top`, newest first, without
  mutating the stack: O(k).
- Space: **O(M)**, bounded by `EVENT_HISTORY_LIMIT = 300`, so event memory cannot
  grow without limit during a long simulation.

The stack is the "recent events" log: every simulation event (signal changes,
emergency requests, road closures, reroutes, arrivals) is pushed on top, and the
Events tab reads it newest-first through `recent()`.

## 4. Dijkstra routing (`routing.py`)

`dijkstra(graph, start, end, mode)`:

- Weights: Shortest Distance mode uses `road.distance_km`; Fastest Time mode uses
  `road.estimated_time_min() = base_time * time_factor * (1 + 1.5 * density)`,
  which is O(1) per edge relaxation.
- Only open roads are relaxed (`graph.neighbors(node, only_open=True)`), so closed
  roads can never appear on a route.
- Lazy deletion: a node can be pushed several times with improving tentative
  distances; when an entry is popped, a `visited` set skips stale entries. The
  heap therefore holds at most `O(E)` entries, and each edge relaxation causes at
  most one push.
- The search stops as soon as `end` is popped from the heap, which in practice
  settles fewer than `V` nodes.

Cost:

- At most `V` nodes are settled and at most `E` relaxations happen per undirected
  road (twice per road in the worst case, once from each endpoint).
- Each relaxation that improves a tentative distance does one `push`: O(log V)
  (the heap can hold up to O(E) entries, and `log E <= 2 log V` for simple
  graphs).
- Each stale or fresh entry is popped at most once: O(E) pops of O(log V).
- Total: **O((V + E) log V)** time. Path rebuild walks parent pointers once:
  O(V).
- Space: graph O(V + E), `distance`/`parent_node`/`parent_road`/`visited` O(V),
  heap up to O(E) in the worst case: **O(V + E)**.

For the sample Mianwali map (V = 12, E = 20) this is a few dozen heap operations
per route; a full `Simulation.plan_route` call (Dijkstra plus result assembly)
measured **108.2 us and 121.9 us on average** in two separate runs of 10 000
calls on the development machine (timings vary a few percent between runs).

### 4.1 Binary heap Dijkstra vs O(V) linear-scan Dijkstra

| | Custom min-heap | Linear scan of all unvisited nodes |
|---|---|---|
| Pick next node | `pop` from heap: O(log V) | scan every unvisited node: O(V) per extraction |
| Over all extractions | O(V log V) + O(E log V) pushes | O(V^2) |
| Relaxation | O(E) total | O(E) total |
| Total time | **O((V + E) log V)** | **O(V^2 + E)** |
| Extra space | O(V) arrays + O(E) heap entries | O(V) |

When each wins:

- Sparse graphs (`E` close to `V`, like a road network): the heap's O((V+E) log V)
  beats O(V^2) as soon as `V` is more than a small constant, and the gap grows
  with `V`.
- Dense graphs (`E` on the order of `V^2`): `log V` is much smaller than `V`, so
  the heap still wins asymptotically, though relaxation work O(E) starts to
  dominate both.
- Very small graphs: the heap has a larger constant factor (tuple creation,
  sift operations in Python), so a plain scan can be as fast or faster. On the
  12-node city map both versions take microseconds and the difference is not
  measurable in the application.

Measured on random connected graphs (see `benchmark_results.md`, section 1, 3
repetitions, average ms):

| Nodes N | Roads E | Heap avg (ms) | Linear scan avg (ms) | Linear scan / Heap |
|---:|---:|---:|---:|---:|
| 100 | 149 | 0.935 | 0.802 | 0.9x |
| 500 | 749 | 11.346 | 28.433 | 2.5x |
| 1000 | 1499 | 9.999 | 60.375 | 6.0x |
| 5000 | 7499 | 80.408 | 2458.897 | 30.6x |

The trend matches the analysis: the heap version grows slowly while the linear
scan grows by roughly 5x-7x every time the graph size grows 5x. At N = 100 both
are essentially equal because Python-level heap bookkeeping costs more than a
short C-level set scan; from N = 500 upward the heap wins by an increasing margin
(30.6x at N = 5000). The non-monotonic heap time between N = 500 (11.3 ms) and
N = 1000 (10.0 ms) comes from the random graph generator using a different seed
per size (`12345 + n`): the amount of work depends on how many nodes are settled
before the destination is popped, which varies with the graph shape and the
chosen start/end pair. The linear-scan time depends mostly on `V` and is
monotonic.

### 4.2 Min-heap priority queue vs list-based priority queues

| Implementation | push | pop (minimum) | peek |
|---|---|---|---|
| Unsorted list | O(1) append | O(N) scan for min + remove | O(N) |
| Sorted list | O(N) insert in order | O(1) remove from front (O(N) if front removal shifts) | O(1) |
| **Binary min-heap (used)** | **O(log N)** | **O(log N)** | **O(1)** |

A binary heap gives a balanced O(log N) bound for both insertion and removal,
which is what Dijkstra needs (it interleaves pushes and pops), and what the
signal request queue needs (requests arrive at any time while the highest
priority one is popped at phase changes).

Measured (`benchmark_results.md`, section 2, N pushes then N pops, random
priorities): 0.852 ms at N = 100, 4.209 ms at 500, 10.351 ms at 1000, 65.830 ms
at 5000. Total time grows slightly faster than N, and the average cost per
operation stays between 4.2 us and 6.6 us (4.26 -> 4.21 -> 5.18 -> 6.58 us for
N = 100 -> 5000), consistent with O(log N) per operation plus constant Python
overhead.

## 5. Signal controller and intersection (`traffic_signals.py`)

- `SignalController.update(dt, counts)`: a constant number of comparisons and
  timer updates. With normal timers it is O(1). The `while self.timer <= 0`
  loop is bounded by `guard < 10`, so even a very large `dt` cannot make one
  update unbounded (a phase chain NS_GREEN -> NS_YELLOW -> ALL_RED -> EW_GREEN
  takes at most 3 iterations for the normal values used).
- Adaptive timing: `adaptive_green_seconds(waiting)` is three comparisons:
  O(1). It is evaluated only when a normal green begins.
- `request_priority(vehicle_id, axis, rank)`: one heap push with priority
  `(rank, counter)`: O(log R). `has_request` is a set lookup plus a string
  compare: O(1) average.
- Popping the highest-priority request at a green start or all-red end: one heap
  pop: O(log R).
- `release_priority(vehicle_id)`: O(1) when the vehicle is not the active
  emergency, one heap pop (O(log R)) is not even needed because the active
  emergency was already popped when `EM_GREEN` began; ending the green is O(1).
- `cancel_priority(vehicle_id)` for a pending request: the binary heap does not
  support arbitrary deletion, so the method pops every entry and re-pushes the
  ones to keep: O(R log R) worst case. `R` is the number of emergency vehicles
  currently requesting priority at that one intersection (at most a handful in
  any realistic scenario), so this is small; it only runs when an emergency
  vehicle is stranded or removed before entering the intersection. Cancelling an
  active emergency green is O(1).
- `Intersection.release_ready(dt, interval)`: loops over four fixed directions,
  checks the light, decrements a timer, and dequeues at most one vehicle per
  approach: O(1) per step regardless of queue length (enqueue and dequeue are
  O(1)).
- `counts()` and `queue_snapshot()`: four O(1) `size()` calls: O(1).

Total for all signals per simulation step: O(S) with `S = 5`: O(1) relative to
traffic size.

## 6. Simulation step (`simulation.py`)

`Simulation.step(dt)` with `dt = SIM_DT = 0.05` does, in order:

1. `_update_spawning`: O(1) timer check; when the timer fires it plans a route
   O((V + E) log V), checks start blockage by scanning active vehicles O(A), and
   inserts into `VehicleList` O(N). This happens only once every ~0.5-0.7 s of
   simulation time, not every step.
2. `_update_emergency_requests`: scans the active vehicles once and processes
   only emergency vehicles; each new request is a heap push O(log R), each
   completed/stranded request a heap pop O(log R) plus possibly a cancel
   rebuild O(R log R). Worst case O(A log R + A) per step, typically O(A).
3. For every intersection: `signal.update` O(1) and `release_ready` O(1). The
   signal's `counts()` is O(1) thanks to cached queue sizes. Total O(S).
4. `_move_all_vehicles`: builds the active vehicle list O(N) (the linked list
   `to_list`, filtering out arrived and stranded records), sorts active vehicles
   by descending `progress` with the ID as tie-break so the front-most vehicle
   is handled first: O(A log A). The sorted vehicles are grouped into lane
   streams keyed by `(road_id, next_node, is_emergency)` using a dict of lists
   (O(A) expected); each stream keeps the sorted order, so every vehicle is
   moved with the already-updated vehicle in front of it (`ahead`). Each vehicle
   then does O(1) work per step: compute the signal stop constraint, the spacing
   constraint from `ahead`, move by `speed * dt`, update wait time, and possibly
   cross into the next road or arrive. Queue join and road crossing are O(1)
   (`Queue.enqueue`; the `VehicleList` is not touched during movement).
   Total O(N + A log A).
5. `_update_road_counts`: resets `vehicles_on` on every road O(E), then adds one
   count per active vehicle O(A). Total O(E + A).
6. `_update_etas`: scans the stored vehicles once O(N) and, for every emergency
   vehicle, recomputes its live ETA from the remaining pixel distance (rest of
   the current road plus the remaining roads on its route) divided by its
   speed: O(path length) <= O(E) per emergency vehicle. Total O(N + E * number
   of emergency vehicles), with at most a few emergency vehicles in practice.

So the per-step cost is **O(N + A log A + E + A log R)**, where `N` is the
number of stored vehicle records (it grows slowly as vehicles accumulate).
Because the active fleet is capped (`MAX_ACTIVE_VEHICLES = 48` ordinary plus
emergency vehicles) and the map has `E = 20` roads, `A log A` and `E` are small
bounded quantities in a normal run.

Measured on the development machine (seed 123, 6000 steps = 300 s of simulated
time, with a periodic emergency dispatch every 700 steps, a road closure every
500 steps, a reopening at the next closure slot, a density change every 300
steps and a route plan every 300 steps): **1.51 s and 1.61 s total in two runs
(0.251 and 0.269 ms per step)**, resulting in 395 arrived vehicles and 33 active
vehicles at the end in both runs. At the 1x speed the engine needs 20 steps per
simulated second (~5-5.5 ms of CPU per simulated second); at 5x speed it needs
100 steps per real second (~25-27 ms), which leaves plenty of headroom for
rendering at 60 FPS. `update()` also clamps a single frame's real-elapsed time
to 0.1 s and at most 40 steps per frame, so a slow frame can never trigger a
spiral of catch-up work.

Route planning from the UI (`plan_route`) is only done when the user presses a
button or when a road change invalidates a planned route/vehicle route, and
costs O((V + E) log V) per call. When a road closes, each affected vehicle is
rerouted once (a loop over active vehicles calling Dijkstra per affected one):
O(A * (V + E) log V) for the closure event itself.

## 7. Linked queue vs array queue with shifting

| Operation | Linked queue (used) | Array queue with shifting (`list.append` + `list.pop(0)`) | Circular array queue |
|---|---|---|---|
| enqueue | O(1) worst case | O(1) amortised (append) | O(1) |
| dequeue | O(1) worst case | **O(N) worst case**: every remaining element shifts one slot left | O(1) |
| peek | O(1) | O(1) | O(1) |
| N enqueues + N dequeues | **O(N)** | **O(N^2)** | O(N) |
| Space | O(N) nodes, each with a `next` reference (extra memory per element) | O(N) contiguous slots, no per-element link overhead | O(capacity), fixed; resize is O(N) when full |

The linked queue gives a true worst-case O(1) dequeue, which matters because
every signal intersection releases vehicles from the front of its approach
queues at every step. An array list with `pop(0)` has to shift the whole tail
each time; a Python `collections.deque` or a circular array would also give O(1)
dequeues, but the coursework requires a hand-written linked FIFO queue, and a
linked queue has no fixed capacity to resize.

Measured (`benchmark_results.md`, section 3, enqueue N then dequeue all N,
average ms):

| N | Linked queue avg (ms) | `list.pop(0)` avg (ms) | list / linked |
|---:|---:|---:|---:|
| 100 | 0.095 | 0.030 | 0.3x |
| 500 | 0.409 | 0.120 | 0.3x |
| 1000 | 0.806 | 0.254 | 0.3x |
| 5000 | 4.852 | 4.623 | 1.0x |

How to read these numbers honestly:

- The linked queue grows linearly: 0.095 -> 0.409 -> 0.806 -> 4.852 ms for
  5x, 2x, 5x growth in N.
- The `list.pop(0)` version grows faster: 0.030 -> 0.120 -> 0.254 -> 4.623 ms,
  about 154x growth for 50x more elements, i.e. super-linear, matching O(N^2).
- Even so, the list version is still slightly faster at N = 5000 (4.623 vs
  4.852 ms) and clearly faster at small N. The reason is that `list.pop(0)`
  shifts elements inside the C implementation of CPython (a fast `memmove`),
  whereas the linked queue performs Python-level attribute access, node
  creation and garbage collection for every operation. The ratio column
  (list / linked) grows from 0.3x to 1.0x as N increases; asymptotically the
  linked queue wins, but for the small queues in this simulation (a handful of
  vehicles per approach) both are microseconds and the real reason for the
  linked queue is the strict O(1) worst-case bound and the coursework
  requirement.

## 8. Adjacency list vs adjacency matrix

| | Adjacency list (used) | Adjacency matrix |
|---|---|---|
| Space | **O(V + E)**: V lists + 2E entries | **O(V^2)**: V x V cells |
| Add edge | O(1): append to two lists | O(1): set two cells |
| Check whether edge (u, v) exists | O(deg(u)) scan (or O(1) with the `roads` dict by road ID) | **O(1)** direct cell access |
| Iterate all neighbours of v | **O(deg(v))** | O(V) (must scan the whole row, including missing edges) |
| Remove / close an edge | O(1) status change on the shared `Road` object | O(1): set cells to infinity / flag |
| Dijkstra with a heap | relaxations iterate only real roads: total O(E) relaxations, O((V + E) log V) | each settled node scans V cells: **O(V^2)** scanning even when the graph is sparse |

On the sample Mianwali map (V = 12 locations, E = 20 roads):

- Adjacency list: 12 node lists plus 2 x 20 = 40 road references, i.e. 52
  entries. Each road's data (distance, density, capacity, status, ...) is stored
  once as a `Road` object shared by both endpoints.
- Adjacency matrix: 12 x 12 = 144 cells, of which only 40 (27.8 %) represent
  actual roads; the other 72.2 % are empty. A matrix of weights would need a
  separate copy of the weight in both directions (and a second matrix for the
  time mode), so the empty-cell waste is even larger in practice.
- Growth: if the city map grew to 100 locations and 250 roads, the adjacency
  list would need about 100 + 500 = 600 entries, while a matrix would need
  10 000 cells (16x more, with 94 % empty).

The matrix wins only for dense graphs with an O(1) "is there an edge (u, v)?"
query and no need to iterate neighbours. A road network is sparse (each
intersection touches only a few roads), the simulation needs neighbour iteration
for Dijkstra and map drawing, and the `roads` dict already gives O(1) lookup by
road ID, so the adjacency list is the better fit.

## 9. Honest notes and known inefficiencies

- **`VehicleList.insert` is O(N) per insert, O(N^2) for N inserts.** The tail
  pointer makes the append O(1), but the duplicate-ID rule requires a linear
  scan first. Measured: inserting 100 records 0.503 ms, 500 records 12.066 ms,
  1000 records 46.446 ms, 5000 records 1189.510 ms; search is 4.57 us per lookup
  at N = 100, 244.75 us at N = 5000. In the simulation the record count grows by
  roughly one per second of simulated time (plus emergency dispatches), so a
  300 s run has around 400 records and the cumulative insertion cost is small
  compared with movement and rendering. If records were expected to reach
  hundreds of thousands, a `set` of IDs alongside the linked list would make the
  duplicate check O(1), or the list could keep only active records; neither was
  done because the coursework asks for a hand-written linked list and the simple
  version is adequate for the bounded demo fleet.
- **`EventStack.push` is O(M) once the history is full** because `_drop_oldest`
  walks to the bottom of the singly linked stack to trim the oldest event
  (`M = EVENT_HISTORY_LIMIT = 300`). With M fixed this is a bounded constant
  (at most 300 pointer hops) and events are produced only on state changes, not
  every step, so it does not affect the frame rate. A doubly linked stack or a
  ring buffer would make the trim O(1).
- **`cancel_priority` rebuilds the request heap** (O(R log R) worst case) because
  a binary heap does not support arbitrary deletion. R is tiny at one signal
  (one entry per waiting emergency vehicle), and the heap is chosen for its
  O(log R) insert/extract-min behaviour that Dijkstra also relies on.
- **`Graph` relies on Python `dict` average O(1)**; the theoretical worst case
  for hash collisions is ignored, as is standard in algorithm analysis of
  hash-table-backed code.
- **Spawning performs a route calculation** on each new ordinary vehicle, so the
  worst-case cost of a step that spawns is O((V + E) log V + N), not the plain
  per-step bound. At the demo spawn interval (0.5-0.9 s of simulated time) this
  is at most a few route calculations per simulated second, each ~100 us on the
  sample map.
- **Memory is bounded by design**: at most 48 ordinary active vehicles plus
  emergency vehicles, 300 stored events, and one record per vehicle created in
  the current run. `RESET` clears the vehicle list, stack and queues.
