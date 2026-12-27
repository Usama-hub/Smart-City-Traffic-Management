"""Benchmarks for the custom data structures and routing algorithms.

Run:  python benchmark.py            (uses 3 repetitions per measurement)
      python benchmark.py --repeats 2   (override the repetition count)

Every measurement uses time.perf_counter(), is repeated, and the average,
best and worst times are written to benchmark_results.md.

Benchmarks
    1. Dijkstra with the custom binary min-heap vs Dijkstra with an O(V)
       linear scan for the next node (random connected graph, distances mode)
    2. Binary min-heap: N pushes followed by N pops
    3. Linked FIFO queue vs a Python list used as a queue (append + pop(0))
    4. Singly linked list of vehicle records: insert at tail, search by ID

Sizes: 100, 500, 1000, 5000.
"""

import datetime
import platform
import random
import sys
import time

from graph import Graph, Road
from linked_list import VehicleList
from priority_queue import MinHeap
from queue_ds import Queue
from routing import dijkstra, DISTANCE_MODE
from vehicles import Vehicle

SIZES = [100, 500, 1000, 5000]
DEFAULT_REPEATS = 3
SEARCH_LOOKUPS = 200          # vehicle-ID searches timed per size


# ----------------------------------------------------------------------
# Timing helper
# ----------------------------------------------------------------------
def measure(func, repeats):
    """Run func() `repeats` times. Returns (average, best, worst) in seconds."""
    times = []
    for _ in range(repeats):
        start = time.perf_counter()
        func()
        times.append(time.perf_counter() - start)
    return sum(times) / len(times), min(times), max(times)


def ms(seconds):
    return f"{seconds * 1000.0:.3f}"


def us(seconds):
    return f"{seconds * 1_000_000.0:.2f}"


# ----------------------------------------------------------------------
# Random connected graph for the Dijkstra comparison
# ----------------------------------------------------------------------
def build_random_graph(n, seed=12345):
    """Connected undirected graph: random spanning tree + n//2 extra roads."""
    rng = random.Random(seed + n)
    graph = Graph()
    for i in range(n):
        graph.add_node(f"N{i}")
    road_id = 0

    def add(u, v):
        nonlocal road_id
        distance = round(rng.uniform(0.5, 6.0), 2)
        graph.add_road(Road(f"E{road_id}", f"Edge {road_id}", u, v, distance, 10, length_px=200.0))
        road_id += 1

    for i in range(1, n):                       # random spanning tree -> graph is connected
        add(f"N{rng.randrange(i)}", f"N{i}")

    existing = {frozenset((r.u, r.v)) for r in graph.all_roads()}
    extra = n // 2
    while extra > 0:                            # extra roads for a few shortcuts / cycles
        u = rng.randrange(n)
        v = rng.randrange(n)
        if u == v or frozenset((f"N{u}", f"N{v}")) in existing:
            continue
        existing.add(frozenset((f"N{u}", f"N{v}")))
        add(f"N{u}", f"N{v}")
        extra -= 1
    return graph


def dijkstra_linear_scan(graph, start, end):
    """Reference Dijkstra that finds the closest unvisited node with an O(V) scan.

    Same rules as routing.dijkstra (open roads only, stops when `end` is settled)
    but without a heap, so the two implementations can be compared directly.
    """
    infinity = float("inf")
    dist = {node: infinity for node in graph.adj}
    dist[start] = 0.0
    unvisited = set(graph.adj.keys())
    while unvisited:
        current = None
        best = infinity
        for node in unvisited:
            value = dist[node]
            if value < best:
                best = value
                current = node
        if current is None or current == end:
            break
        unvisited.remove(current)
        for road in graph.adj[current]:
            if road.status != "Open":
                continue
            other = road.other(current)
            if other in unvisited:
                new_dist = best + road.distance_km
                if new_dist < dist[other]:
                    dist[other] = new_dist
    return dist[end]


def bench_dijkstra(sizes, repeats):
    rows = []
    for n in sizes:
        graph = build_random_graph(n)
        start, end = "N0", f"N{n - 1}"
        heap_result = dijkstra(graph, start, end, DISTANCE_MODE)
        linear_result = dijkstra_linear_scan(graph, start, end)
        assert heap_result.found
        assert round(heap_result.total_distance_km, 9) == round(linear_result, 9), (
            f"heap and linear scan disagree at N={n}")
        edges = graph.road_count()
        heap_avg, heap_best, heap_worst = measure(lambda: dijkstra(graph, start, end, DISTANCE_MODE), repeats)
        linear_avg, linear_best, linear_worst = measure(
            lambda: dijkstra_linear_scan(graph, start, end), repeats)
        rows.append((n, edges, heap_result, heap_avg, heap_best, heap_worst,
                     linear_avg, linear_best, linear_worst))
        print(f"  dijkstra N={n:5d} (E={edges}): heap {ms(heap_avg)} ms | linear scan {ms(linear_avg)} ms")
    return rows


# ----------------------------------------------------------------------
# 2. Binary min-heap
# ----------------------------------------------------------------------
def bench_min_heap(sizes, repeats):
    rows = []
    for n in sizes:
        rng = random.Random(100 + n)
        values = [rng.randint(0, n * 10) for _ in range(n)]

        def workload():
            heap = MinHeap()
            for index, priority in enumerate(values):
                heap.push(index, priority)
            previous = -1
            while not heap.is_empty():
                _, priority = heap.pop_with_priority()
                if priority < previous:
                    raise AssertionError("heap returned priorities out of order")
                previous = priority

        avg, best, worst = measure(workload, repeats)
        rows.append((n, avg, best, worst))
        print(f"  min-heap N={n:5d}: push+pop {ms(avg)} ms ({us(avg / (2 * n))} us/op)")
    return rows


# ----------------------------------------------------------------------
# 3. Linked queue vs list used as a queue
# ----------------------------------------------------------------------
def bench_queues(sizes, repeats):
    rows = []
    for n in sizes:
        def linked_workload():
            queue = Queue()
            for i in range(n):
                queue.enqueue(i)
            while not queue.is_empty():
                queue.dequeue()

        def array_workload():
            queue = []
            for i in range(n):
                queue.append(i)
            while queue:
                queue.pop(0)                    # O(n): every remaining element shifts left

        linked_avg, linked_best, linked_worst = measure(linked_workload, repeats)
        array_avg, array_best, array_worst = measure(array_workload, repeats)
        rows.append((n, linked_avg, linked_best, linked_worst, array_avg, array_best, array_worst))
        print(f"  queue N={n:5d}: linked {ms(linked_avg)} ms | list.pop(0) {ms(array_avg)} ms")
    return rows


# ----------------------------------------------------------------------
# 4. Linked list of vehicle records
# ----------------------------------------------------------------------
def make_records(n):
    """Build n ready-to-insert Vehicle objects (construction time not measured)."""
    road = Road("RX", "Bench Road", "L1", "L2", 1.0, 10, length_px=100.0)
    types = ["Car", "Motorcycle", "Bus", "Truck"]
    return [Vehicle(f"V-{i}", types[i % len(types)], "L1", "L2", ["L1", "L2"], [road]) for i in range(n)]


def bench_vehicle_list(sizes, repeats):
    rows = []
    for n in sizes:
        records = make_records(n)
        rng = random.Random(500 + n)
        lookups = [f"V-{rng.randrange(n)}" for _ in range(SEARCH_LOOKUPS)]

        def insert_workload():
            vehicle_list = VehicleList()
            for vehicle in records:
                vehicle_list.insert(vehicle)

        def search_workload():
            vehicle_list = VehicleList()
            for vehicle in records:
                vehicle_list.insert(vehicle)
            # only the lookups are timed below, insertion is excluded
            return vehicle_list

        insert_avg, insert_best, insert_worst = measure(insert_workload, repeats)

        lists = [search_workload() for _ in range(repeats)]

        def lookup_workload():
            vehicle_list = lists.pop()
            for vehicle_id in lookups:
                if vehicle_list.search(vehicle_id) is None:
                    raise AssertionError("record not found")

        lookup_avg, lookup_best, lookup_worst = measure(lookup_workload, repeats)
        rows.append((n, insert_avg, insert_best, insert_worst,
                     lookup_avg / SEARCH_LOOKUPS, lookup_best / SEARCH_LOOKUPS, lookup_worst / SEARCH_LOOKUPS))
        print(f"  vehicle list N={n:5d}: insert {ms(insert_avg)} ms | search {us(lookup_avg / SEARCH_LOOKUPS)} us/lookup")
    return rows


# ----------------------------------------------------------------------
# Report
# ----------------------------------------------------------------------
def build_report(repeats, dijkstra_rows, heap_rows, queue_rows, list_rows):
    lines = []
    lines.append("# Benchmark Results")
    lines.append("")
    lines.append("Generated by `benchmark.py` (run `python benchmark.py` to reproduce these numbers).")
    lines.append("All timings use `time.perf_counter()` on this machine only; absolute numbers will")
    lines.append("differ on other hardware, but the growth trend with N is what matters.")
    lines.append("")
    lines.append(f"- Date (UTC): {datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d %H:%M')}")
    lines.append(f"- Python: {platform.python_implementation()} {platform.python_version()}")
    lines.append(f"- Platform: {platform.platform()}")
    lines.append(f"- Processor: {platform.processor() or platform.machine()}")
    lines.append(f"- Repetitions per measurement: {repeats} (average, best and worst shown)")
    lines.append(f"- Sizes tested: {', '.join(str(s) for s in SIZES)}")
    lines.append("")
    lines.append("## 1. Dijkstra: custom binary min-heap vs O(V) linear scan")
    lines.append("")
    lines.append("Random connected graph (N nodes, random spanning tree + N/2 extra roads),")
    lines.append("distance mode, from node N0 to node N-1. Both implementations returned the")
    lines.append("same total distance for every size (checked by the script with an assertion).")
    lines.append("")
    lines.append("| Nodes N | Roads E | Shortest distance (km) | Heap avg (ms) | Heap best (ms) | Heap worst (ms) "
                 "| Linear scan avg (ms) | Linear scan best (ms) | Linear scan worst (ms) | Linear scan / Heap |")
    lines.append("|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for n, edges, result, ha, hb, hw, la, lb, lw in dijkstra_rows:
        lines.append(f"| {n} | {edges} | {result.total_distance_km:.2f} | {ms(ha)} | {ms(hb)} | {ms(hw)} "
                     f"| {ms(la)} | {ms(lb)} | {ms(lw)} | {la / ha:.1f}x |")
    lines.append("")
    lines.append("Trend: the heap version grows roughly like (V + E) log V, while the linear-scan")
    lines.append("version scans all unvisited nodes for every extracted node (V^2). At N=100 the")
    lines.append("pure-Python heap overhead makes both versions about equal; from N=500 upward the")
    lines.append("heap wins clearly and the gap keeps widening (see the ratio column).")
    lines.append("")
    lines.append("## 2. Binary min-heap: N pushes then N pops (random priorities)")
    lines.append("")
    lines.append("| N | Repeats | Average (ms) | Best (ms) | Worst (ms) | Average per push/pop (us) |")
    lines.append("|---:|---:|---:|---:|---:|---:|")
    for n, avg, best, worst in heap_rows:
        lines.append(f"| {n} | {repeats} | {ms(avg)} | {ms(best)} | {ms(worst)} | {us(avg / (2 * n))} |")
    lines.append("")
    lines.append("Trend: total time grows slightly faster than N because each push and each pop is")
    lines.append("O(log N). The average cost per operation therefore rises only slowly and then")
    lines.append("levels off as N grows, which matches the expected O(log N) per operation.")
    lines.append("")
    lines.append("## 3. FIFO queue: linked queue vs Python list with pop(0)")
    lines.append("")
    lines.append("Each measurement enqueues N integers and then dequeues all N.")
    lines.append("")
    lines.append("| N | Linked avg (ms) | Linked best (ms) | Linked worst (ms) "
                 "| list.pop(0) avg (ms) | list.pop(0) best (ms) | list.pop(0) worst (ms) | list / Linked |")
    lines.append("|---:|---:|---:|---:|---:|---:|---:|---:|")
    for n, la, lb, lw, aa, ab, aw in queue_rows:
        lines.append(f"| {n} | {ms(la)} | {ms(lb)} | {ms(lw)} | {ms(aa)} | {ms(ab)} | {ms(aw)} | {aa / la:.1f}x |")
    lines.append("")
    lines.append("Trend: the linked queue takes linear time because enqueue and dequeue are O(1).")
    lines.append("`list.pop(0)` must shift every remaining element left (O(N) per dequeue, O(N^2)")
    lines.append("overall). At small N the shift runs in fast C code (memmove), so the Python-level")
    lines.append("linked queue is still slower there; the ratio column (list / linked) increases")
    lines.append("with N, showing that the list version degrades faster as the queue grows.")
    lines.append("")
    lines.append("## 4. Vehicle record linked list: insert at tail and search by ID")
    lines.append("")
    lines.append("| N | Insert N records avg (ms) | Insert best (ms) | Insert worst (ms) "
                 "| Search avg (us/lookup) | Search best (us) | Search worst (us) |")
    lines.append("|---:|---:|---:|---:|---:|---:|---:|")
    for n, ia, ib, iw, sa, sb, sw in list_rows:
        lines.append(f"| {n} | {ms(ia)} | {ms(ib)} | {ms(iw)} | {us(sa)} | {us(sb)} | {us(sw)} |")
    lines.append("")
    lines.append("Trend: the tail pointer makes the physical append O(1), but insert() also rejects")
    lines.append("duplicate IDs by walking the list (O(N)), so inserting N records costs O(N^2).")
    lines.append("The super-linear growth of the insert column shows this clearly. Search is a")
    lines.append(f"linear walk from the head (O(N)), so the average time per lookup grows with N")
    lines.append(f"({SEARCH_LOOKUPS} random lookups per measurement, IDs spread over the whole list).")
    lines.append("")
    return "\n".join(lines)


def main():
    repeats = DEFAULT_REPEATS
    if "--repeats" in sys.argv:
        repeats = max(1, int(sys.argv[sys.argv.index("--repeats") + 1]))

    print(f"Benchmarking sizes {SIZES}, {repeats} repetition(s) each")
    print("1/4 Dijkstra: heap vs linear scan")
    dijkstra_rows = bench_dijkstra(SIZES, repeats)
    print("2/4 Binary min-heap: push + pop")
    heap_rows = bench_min_heap(SIZES, repeats)
    print("3/4 Queue: linked list vs Python list.pop(0)")
    queue_rows = bench_queues(SIZES, repeats)
    print("4/4 Vehicle linked list: insert + search")
    list_rows = bench_vehicle_list(SIZES, repeats)

    report = build_report(repeats, dijkstra_rows, heap_rows, queue_rows, list_rows)
    with open("benchmark_results.md", "w", encoding="utf-8", newline="\n") as handle:
        handle.write(report + "\n")
    print("Saved benchmark_results.md")


if __name__ == "__main__":
    main()
