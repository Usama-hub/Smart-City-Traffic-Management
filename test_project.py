"""Unit and integration tests for the Smart City Traffic Management system.

Run:  python -m unittest test_project -v

The test areas required by the project specification are marked with
[AREA n] tags in the test docstrings:

 1 graph creation                 13 signal transitions
 2 road insertion                 14 countdown timers
 3 queue (linked FIFO)            15 adaptive timing
 4 priority queue (min-heap)      16 vehicle stops at red
 5 linked list of vehicles        17 vehicle moves on green
 6 stack of recent events         18 emergency priority
 7 dijkstra shortest              19 emergency rerouting
 8 dijkstra fastest               20 vehicle arrival
 9 closed roads                   21 pause / resume (and speed)
10 disconnected / invalid         22 reset
11 duplicate IDs                 23 invalid actions
12 empty queue / stack / heap    24 long-running stability

The GUI tests at the bottom run with the SDL "dummy" video driver so they
work without opening a window.
"""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import math
import random
import time
import unittest

import map_data
import routing
import simulation as sim_mod
import traffic_signals as ts
from graph import Graph, Road, TIME_FACTORS, LOW_DENSITY, HIGH_DENSITY
from linked_list import VehicleList
from priority_queue import MinHeap
from queue_ds import Queue
from routing import dijkstra, DISTANCE_MODE, TIME_MODE
from stack_ds import EventStack
from traffic_signals import (
    Intersection, SignalController, adaptive_green_seconds,
    NS_GREEN, NS_YELLOW, EW_GREEN, EW_YELLOW, EM_GREEN, EM_YELLOW, ALL_RED,
    GREEN, YELLOW, RED, ACTIVE_LIGHTS, YELLOW_TIME, ALL_RED_TIME,
)
from vehicles import Vehicle, EMERGENCY_TYPES, VEHICLE_SPECS


# ----------------------------------------------------------------------
# Shared helpers
# ----------------------------------------------------------------------
def make_sim(seed=42, fleet=0, auto_spawn=False):
    """Deterministic simulation with no random traffic."""
    return sim_mod.Simulation(seed=seed, initial_fleet=fleet, auto_spawn=auto_spawn)


def make_vehicle(vehicle_id="C-1", vtype="Car", origin="L1", destination="L2"):
    road = Road("RX", "Test Road", origin, destination, 1.0, 10, length_px=100.0)
    return Vehicle(vehicle_id, vtype, origin, destination, [origin, destination], [road])


def add_road(graph, road_id, u, v, km, capacity=10, time_factor=1.0, load=0):
    road = Road(road_id, f"Road {road_id}", u, v, km, capacity, length_px=100.0)
    road.time_factor = time_factor
    road.background_load = load
    graph.add_road(road)
    return road


def run_steps(sim, count, dt=sim_mod.SIM_DT):
    for _ in range(count):
        sim.step(dt)


def floyd_warshall(graph, mode):
    """Independent all-pairs reference distances used to check Dijkstra."""
    nodes = graph.all_nodes()
    index = {n: i for i, n in enumerate(nodes)}
    size = len(nodes)
    inf = float("inf")
    dist = [[inf] * size for _ in range(size)]
    for i in range(size):
        dist[i][i] = 0.0
    for road in graph.all_roads():
        if road.status != "Open":
            continue
        weight = road.distance_km if mode == DISTANCE_MODE else road.estimated_time_min()
        i, j = index[road.u], index[road.v]
        if weight < dist[i][j]:
            dist[i][j] = weight
            dist[j][i] = weight
    for k in range(size):
        for i in range(size):
            dik = dist[i][k]
            if dik == inf:
                continue
            for j in range(size):
                alt = dik + dist[k][j]
                if alt < dist[i][j]:
                    dist[i][j] = alt
    return nodes, index, dist


def run_signal_until(testcase, signal, target_phase, max_steps=4000, dt=0.05, counts=None):
    """Step a SignalController until it reaches target_phase, checking safety each step."""
    for _ in range(max_steps):
        signal.update(dt, counts)
        testcase.assertTrue(signal.is_safe())
        if signal.phase == target_phase:
            return
    testcase.fail(f"phase {target_phase} not reached")


def check_heap_valid(testcase, heap):
    """Every parent must come before both of its children."""
    for i in range(len(heap.heap)):
        left, right = 2 * i + 1, 2 * i + 2
        if left < len(heap.heap):
            testcase.assertTrue(heap._comes_before(i, left))
        if right < len(heap.heap):
            testcase.assertTrue(heap._comes_before(i, right))


# ----------------------------------------------------------------------
# 1, 2: Graph creation and road insertion
# ----------------------------------------------------------------------
class TestGraphAndRoads(unittest.TestCase):

    def test_area01_graph_creation(self):
        """[AREA 1] Map graph has 12 nodes, 20 roads, symmetric adjacency."""
        graph = map_data.build_graph()
        self.assertEqual(graph.node_count(), 12)
        self.assertGreaterEqual(graph.node_count(), 10)
        self.assertLessEqual(graph.node_count(), 15)
        self.assertEqual(graph.road_count(), 20)
        self.assertGreaterEqual(graph.road_count(), 15)
        self.assertLessEqual(graph.road_count(), 25)

        locations = map_data.build_locations()
        kinds = [loc.kind for loc in locations.values()]
        self.assertGreaterEqual(kinds.count("signal"), 4)
        self.assertLessEqual(kinds.count("signal"), 6)
        self.assertIn("hospital", kinds)

        for road in graph.all_roads():
            self.assertIn(road.u, locations)
            self.assertIn(road.v, locations)
            self.assertEqual(road.status, "Open")
            self.assertGreater(road.distance_km, 0)
            self.assertGreater(road.capacity, 0)
            expected_px = math.hypot(locations[road.u].x - locations[road.v].x,
                                     locations[road.v].y - locations[road.u].y)
            self.assertAlmostEqual(road.length_px, expected_px, places=6)
            # the same Road object is stored in the adjacency list of both endpoints
            self.assertIn(road, graph.adj[road.u])
            self.assertIn(road, graph.adj[road.v])
            self.assertIn((road.v, road), graph.neighbors(road.u))
            self.assertIn((road.u, road), graph.neighbors(road.v))

        # the whole network is connected from Clock Tower
        seen = {"L1"}
        stack = ["L1"]
        while stack:
            node = stack.pop()
            for other, _road in graph.neighbors(node):
                if other not in seen:
                    seen.add(other)
                    stack.append(other)
        self.assertEqual(len(seen), graph.node_count())

        # data notice clearly marks the map as sample data
        self.assertIn("Sample", map_data.DATA_NOTE)
        self.assertIn("not verified", map_data.DATA_NOTE)

    def test_area02_road_insertion(self):
        """[AREA 2] add_road validates input; close/reopen toggle status."""
        graph = Graph()
        for name in ("A", "B", "C"):
            graph.add_node(name)
        r1 = add_road(graph, "R1", "A", "B", 2.0)
        self.assertEqual(graph.road_count(), 1)
        self.assertIs(graph.get_road("R1"), r1)
        self.assertEqual(graph.neighbors("A"), [("B", r1)])
        self.assertEqual(len(graph.neighbors("B")), 1)

        with self.assertRaises(ValueError):       # duplicate road id
            add_road(graph, "R1", "A", "C", 1.0)
        with self.assertRaises(ValueError):       # unknown endpoint
            add_road(graph, "R2", "A", "Z", 1.0)
        with self.assertRaises(ValueError):       # self loop
            add_road(graph, "R3", "A", "A", 1.0)
        with self.assertRaises(ValueError):       # non-positive distance
            Road("R4", "Bad", "A", "B", 0.0, 10)
        with self.assertRaises(ValueError):       # non-positive capacity
            Road("R5", "Bad", "A", "B", 1.0, 0)
        self.assertEqual(graph.road_count(), 1)

        self.assertTrue(graph.close_road("R1"))
        self.assertFalse(graph.close_road("R1"))          # already closed
        self.assertFalse(graph.close_road("NOPE"))        # unknown road
        self.assertEqual(graph.neighbors("A", only_open=True), [])
        self.assertEqual(len(graph.neighbors("A")), 1)    # still in graph, just closed
        self.assertTrue(graph.reopen_road("R1"))
        self.assertFalse(graph.reopen_road("R1"))         # already open
        self.assertEqual(len(graph.neighbors("A", only_open=True)), 1)

    def test_density_and_congestion_thresholds(self):
        """Density = vehicles / capacity; <0.4 Low, 0.4-0.75 Medium, >=0.75 High."""
        road = Road("R", "Test", "A", "B", 1.0, 10, length_px=100.0)
        base = road.base_time_min()
        self.assertEqual(road.density(), 0.0)
        self.assertEqual(road.congestion_level(), "Low")
        road.vehicles_on = 3
        self.assertAlmostEqual(road.density(), 0.30)
        self.assertEqual(road.congestion_level(), "Low")
        road.vehicles_on = 4
        self.assertAlmostEqual(road.density(), LOW_DENSITY)
        self.assertEqual(road.congestion_level(), "Medium")
        road.vehicles_on = 7
        self.assertEqual(road.congestion_level(), "Medium")
        road.vehicles_on = 8
        self.assertAlmostEqual(road.density(), 0.80)
        self.assertGreaterEqual(road.density(), HIGH_DENSITY)
        self.assertEqual(road.congestion_level(), "High")
        road2 = Road("R2", "Test 2", "A", "B", 1.0, 8, length_px=100.0)
        road2.vehicles_on = 6
        self.assertAlmostEqual(road2.density(), HIGH_DENSITY)     # exactly on the High boundary
        self.assertEqual(road2.congestion_level(), "High")

        road.vehicles_on = 0
        road.background_load = 8
        self.assertAlmostEqual(road.density(), 0.8)
        self.assertEqual(road.congestion_level(), "High")

        # estimated time rises with density and with the road-work factor
        road.background_load = 0
        free_time = road.estimated_time_min()
        self.assertAlmostEqual(free_time, base)
        road.background_load = 4
        medium_time = road.estimated_time_min()
        road.background_load = 8
        high_time = road.estimated_time_min()
        self.assertLess(free_time, medium_time)
        self.assertLess(medium_time, high_time)
        self.assertAlmostEqual(medium_time, base * (1 + 1.5 * 0.4))
        road.background_load = 0
        road.time_factor = 2.0
        self.assertAlmostEqual(road.estimated_time_min(), base * 2.0)
        road.status = "Closed"
        self.assertEqual(road.congestion_level(), "Closed")
        road.status = "Open"
        road.reset_conditions()
        self.assertEqual(road.time_factor, 1.0)
        self.assertEqual(road.background_load, 0)

    def test_sample_graph_has_realistic_scale(self):
        """Graph object itself (not only map_data) stores adjacency lists."""
        graph = map_data.build_graph()
        total_entries = sum(len(lst) for lst in graph.adj.values())
        self.assertEqual(total_entries, 2 * graph.road_count())
        for node in graph.all_nodes():
            self.assertIn(node, graph.adj)
        self.assertFalse(graph.has_node("L99"))


# ----------------------------------------------------------------------
# 3, 4, 5, 6, 11, 12: Linear data structures
# ----------------------------------------------------------------------
class TestQueue(unittest.TestCase):

    def test_area03_queue_fifo_order(self):
        """[AREA 3] Linked FIFO queue: enqueue adds at rear, dequeue takes front."""
        q = Queue()
        self.assertTrue(q.is_empty())
        for i in range(5):
            q.enqueue(f"v{i}")
        self.assertEqual(q.size(), 5)
        self.assertEqual(q.peek(), "v0")        # peek does not remove
        self.assertEqual(q.size(), 5)
        self.assertEqual([q.dequeue() for _ in range(5)], ["v0", "v1", "v2", "v3", "v4"])
        self.assertTrue(q.is_empty())
        self.assertEqual(q.size(), 0)

    def test_queue_interleaved_and_wraparound(self):
        q = Queue()
        q.enqueue(1)
        q.enqueue(2)
        self.assertEqual(q.dequeue(), 1)
        q.enqueue(3)
        q.enqueue(4)
        self.assertEqual(q.dequeue(), 2)
        self.assertEqual(q.dequeue(), 3)
        self.assertEqual(q.dequeue(), 4)
        self.assertTrue(q.is_empty())
        self.assertEqual(q.to_list(), [])

    def test_area12_empty_queue(self):
        """[AREA 12] Empty queue returns None for dequeue/peek and does not crash."""
        q = Queue()
        self.assertIsNone(q.dequeue())
        self.assertIsNone(q.peek())
        self.assertTrue(q.is_empty())
        self.assertEqual(q.size(), 0)
        self.assertEqual(q.to_list(), [])


class TestPriorityQueue(unittest.TestCase):

    def test_area04_min_heap_ordering(self):
        """[AREA 4] Binary min-heap pops items in ascending priority order."""
        heap = MinHeap()
        rng = random.Random(3)
        values = [rng.randint(0, 100) for _ in range(60)]
        for v in values:
            heap.push(f"item{v}", v)
        self.assertEqual(heap.size(), 60)
        self.assertEqual(heap.peek_priority(), min(values))
        popped = []
        while not heap.is_empty():
            popped.append(heap.pop_with_priority()[1])
        self.assertEqual(popped, sorted(values))
        self.assertEqual(heap.size(), 0)

    def test_area04_heap_tuple_priorities_and_fifo_tiebreak(self):
        """Tuple priorities: lower rank first, arrival order breaks ties (FIFO)."""
        heap = MinHeap()
        heap.push("rescue", (3, 1))
        heap.push("ambulance", (1, 2))
        heap.push("fire", (2, 3))
        heap.push("ambulance2", (1, 4))
        order = [heap.pop() for _ in range(4)]
        self.assertEqual(order, ["ambulance", "ambulance2", "fire", "rescue"])
        heap.push("a", (1, 1))
        heap.push("b", (1, 2))
        self.assertEqual(heap.peek(), "a")
        self.assertEqual(heap.pop(), "a")
        self.assertEqual(heap.pop(), "b")

    def test_area04_heap_invariant_after_many_operations(self):
        rng = random.Random(11)
        heap = MinHeap()
        reference = []
        for _ in range(400):
            if reference and rng.random() < 0.4:
                _, expected = reference.pop(0)
                item, priority = heap.pop_with_priority()
                self.assertEqual(priority, expected)
            else:
                priority = rng.randint(0, 50)
                heap.push(f"x{len(reference)}", priority)
                reference.append((priority, priority))
                reference.sort()
            check_heap_valid(self, heap)
        self.assertEqual(heap.size(), len(reference))

    def test_area12_empty_heap_raises(self):
        """[AREA 12] pop/peek on an empty heap raise IndexError, is_empty is True."""
        heap = MinHeap()
        self.assertTrue(heap.is_empty())
        self.assertEqual(heap.size(), 0)
        with self.assertRaises(IndexError):
            heap.pop()
        with self.assertRaises(IndexError):
            heap.peek()
        heap.push("only", 5)
        self.assertEqual(heap.pop(), "only")
        self.assertTrue(heap.is_empty())


class TestVehicleList(unittest.TestCase):

    def test_area05_linked_list_insert_search_delete_display(self):
        """[AREA 5] Singly linked list with tail pointer manages vehicle records."""
        records = VehicleList()
        self.assertTrue(records.is_empty())
        v1 = make_vehicle("C-1", "Car", "L1", "L2")
        v2 = make_vehicle("C-2", "Bus", "L2", "L3")
        v3 = make_vehicle("C-3", "Truck", "L3", "L4")
        self.assertTrue(records.insert(v1))
        self.assertTrue(records.insert(v2))
        self.assertTrue(records.insert(v3))
        self.assertEqual(records.size(), 3)
        self.assertIs(records.head.vehicle, v1)
        self.assertIs(records.tail.vehicle, v3)

        self.assertIs(records.search("C-2"), v2)
        self.assertIsNone(records.search("C-9"))

        lines = records.display()
        self.assertEqual(len(lines), 3)
        self.assertIn("C-1", lines[0])
        self.assertIn("Car", lines[0])
        self.assertIn("L1 -> L2", lines[0])
        self.assertIn("C-3", lines[2])

        self.assertTrue(records.delete("C-2"))          # middle
        self.assertFalse(records.delete("C-2"))         # already gone
        self.assertEqual([v.id for v in records.to_list()], ["C-1", "C-3"])
        self.assertTrue(records.delete("C-3"))          # tail
        self.assertIs(records.tail.vehicle, v1)
        self.assertTrue(records.delete("C-1"))          # head, last element
        self.assertTrue(records.is_empty())
        self.assertIsNone(records.head)
        self.assertIsNone(records.tail)
        self.assertFalse(records.delete("C-1"))

    def test_area11_duplicate_vehicle_ids_rejected(self):
        """[AREA 11] Duplicate vehicle IDs are rejected by the linked list."""
        records = VehicleList()
        self.assertTrue(records.insert(make_vehicle("C-7")))
        self.assertFalse(records.insert(make_vehicle("C-7", "Bus")))
        self.assertEqual(records.size(), 1)
        self.assertEqual(records.search("C-7").vtype, "Car")
        self.assertTrue(records.insert(make_vehicle("C-8")))
        self.assertEqual(records.size(), 2)

    def test_large_vehicle_list(self):
        records = VehicleList()
        for i in range(500):
            self.assertTrue(records.insert(make_vehicle(f"C-{i}")))
        self.assertEqual(records.size(), 500)
        self.assertEqual(records.search("C-499").id, "C-499")
        for i in range(0, 500, 2):
            self.assertTrue(records.delete(f"C-{i}"))
        self.assertEqual(records.size(), 250)
        remaining = [v.id for v in records.to_list()]
        self.assertEqual(len(remaining), 250)
        self.assertEqual(remaining[-1], "C-499")
        self.assertEqual(records.tail.vehicle.id, "C-499")


class TestEventStack(unittest.TestCase):

    def test_area06_stack_lifo_order(self):
        """[AREA 6] Event stack is LIFO: pop returns the most recent event."""
        stack = EventStack()
        self.assertTrue(stack.is_empty())
        for i in range(4):
            stack.push(f"event{i}")
        self.assertEqual(stack.size(), 4)
        self.assertEqual(stack.peek(), "event3")
        self.assertEqual(stack.pop(), "event3")
        self.assertEqual(stack.pop(), "event2")
        self.assertEqual(stack.recent(2), ["event1", "event0"])
        self.assertEqual(stack.size(), 2)

    def test_stack_max_size_drops_oldest(self):
        stack = EventStack(max_size=5)
        for i in range(12):
            stack.push({"time": i, "kind": "info", "text": f"e{i}"})
        self.assertEqual(stack.size(), 5)
        texts = [e["text"] for e in stack.recent(5)]
        self.assertEqual(texts, ["e11", "e10", "e9", "e8", "e7"])
        self.assertEqual(stack.pop()["text"], "e11")

    def test_area12_empty_stack(self):
        """[AREA 12] Empty stack returns None for pop/peek and does not crash."""
        stack = EventStack()
        self.assertIsNone(stack.pop())
        self.assertIsNone(stack.peek())
        self.assertEqual(stack.recent(3), [])
        self.assertEqual(stack.size(), 0)
        self.assertTrue(stack.is_empty())

    def test_recent_zero_and_clear(self):
        stack = EventStack()
        stack.push("a")
        stack.push("b")
        self.assertEqual(stack.recent(0), [])
        self.assertEqual(stack.recent(1), ["b"])
        self.assertEqual(stack.recent(100), ["b", "a"])
        stack.clear()
        self.assertTrue(stack.is_empty())


# ----------------------------------------------------------------------
# 7, 8, 9, 10: Dijkstra routing
# ----------------------------------------------------------------------
class TestRouting(unittest.TestCase):

    def _check_route_consistency(self, graph, result):
        """Path nodes and Road objects must describe one continuous open route."""
        self.assertTrue(result.found)
        self.assertEqual(result.path[0], result.start)
        self.assertEqual(result.path[-1], result.end)
        self.assertEqual(len(result.path), len(result.roads) + 1)
        for i, road in enumerate(result.roads):
            self.assertEqual(road.status, "Open")
            self.assertEqual({road.u, road.v}, {result.path[i], result.path[i + 1]})
        self.assertAlmostEqual(result.total_distance_km, sum(r.distance_km for r in result.roads))
        self.assertAlmostEqual(result.total_time_min, sum(r.estimated_time_min() for r in result.roads))

    def test_area07_dijkstra_shortest_distance(self):
        """[AREA 7] Shortest-distance route matches an independent Floyd-Warshall reference."""
        graph = map_data.build_graph()
        nodes, index, reference = floyd_warshall(graph, DISTANCE_MODE)
        names = {loc.id: loc.name for loc in map_data.build_locations().values()}
        checked = 0
        for a in nodes:
            for b in nodes:
                result = dijkstra(graph, a, b, DISTANCE_MODE, names)
                if a == b:
                    self.assertFalse(result.found)
                    continue
                self._check_route_consistency(graph, result)
                self.assertAlmostEqual(result.total_distance_km, reference[index[a]][index[b]], places=6)
                checked += 1
        self.assertEqual(checked, 12 * 11)

    def test_area08_dijkstra_fastest_time_live_conditions(self):
        """[AREA 8] Fastest-time route matches Floyd-Warshall using live estimated times."""
        graph = map_data.build_graph()
        rng = random.Random(5)
        for road in graph.all_roads():
            road.background_load = rng.randint(0, road.capacity)
            road.time_factor = rng.choice(TIME_FACTORS)
        nodes, index, reference = floyd_warshall(graph, TIME_MODE)
        for a in nodes:
            for b in nodes:
                if a == b:
                    continue
                result = dijkstra(graph, a, b, TIME_MODE)
                self._check_route_consistency(graph, result)
                self.assertAlmostEqual(result.total_time_min, reference[index[a]][index[b]], places=6)

    def test_area08_congestion_changes_route_choice(self):
        """A congested direct road makes Fastest Time prefer a longer free detour."""
        graph = Graph()
        for name in ("A", "B", "C"):
            graph.add_node(name)
        direct = add_road(graph, "R1", "A", "C", km=2.0, capacity=4)
        add_road(graph, "R2", "A", "B", km=1.3)
        add_road(graph, "R3", "B", "C", km=1.3)

        shortest = dijkstra(graph, "A", "C", DISTANCE_MODE)
        self.assertEqual(shortest.path, ["A", "C"])
        fastest_before = dijkstra(graph, "A", "C", TIME_MODE)
        self.assertEqual(fastest_before.path, ["A", "C"])   # 2.0 km beats 2.6 km at equal flow

        direct.background_load = 4                          # density 1.0 -> 2.5x travel time
        self.assertAlmostEqual(direct.estimated_time_min(), direct.base_time_min() * 2.5)
        fastest_after = dijkstra(graph, "A", "C", TIME_MODE)
        self.assertEqual(fastest_after.path, ["A", "B", "C"])
        self.assertLess(fastest_after.total_time_min, direct.estimated_time_min())

        direct.time_factor = 0.5                            # road works cleared -> direct wins again
        fastest_clear = dijkstra(graph, "A", "C", TIME_MODE)
        self.assertEqual(fastest_clear.path, ["A", "C"])

    def test_area08_fastest_also_respects_travel_time_factor(self):
        graph = Graph()
        for name in ("A", "B", "C"):
            graph.add_node(name)
        slow = add_road(graph, "R1", "A", "C", km=2.0, time_factor=2.0)
        add_road(graph, "R2", "A", "B", km=1.3)
        add_road(graph, "R3", "B", "C", km=1.3)
        fast = dijkstra(graph, "A", "C", TIME_MODE)
        self.assertEqual(fast.path, ["A", "B", "C"])
        slow.time_factor = 1.0
        again = dijkstra(graph, "A", "C", TIME_MODE)
        self.assertEqual(again.path, ["A", "C"])

    def test_area09_closed_roads_never_used(self):
        """[AREA 9] Closed roads are excluded and routes update to open detours."""
        graph = map_data.build_graph()
        base = dijkstra(graph, "L2", "L6", DISTANCE_MODE)
        self.assertTrue(base.found)
        closed_id = base.roads[0].road_id
        self.assertTrue(graph.close_road(closed_id))
        after = dijkstra(graph, "L2", "L6", DISTANCE_MODE)
        self.assertTrue(after.found)
        self.assertNotIn(closed_id, [r.road_id for r in after.roads])
        self.assertGreaterEqual(after.total_distance_km, base.total_distance_km)
        self._check_route_consistency(graph, after)

        # closing every road makes routing fail cleanly
        for road in graph.all_roads():
            graph.close_road(road.road_id)
        none_left = dijkstra(graph, "L2", "L6", DISTANCE_MODE)
        self.assertFalse(none_left.found)
        self.assertEqual(none_left.path, [])
        self.assertIn("No available route", none_left.message)

    def test_area09_time_mode_reroutes_around_closed_road(self):
        graph = Graph()
        for name in ("A", "B", "C", "D"):
            graph.add_node(name)
        add_road(graph, "R1", "A", "B", 1.0)
        add_road(graph, "R2", "B", "D", 1.0)
        add_road(graph, "R3", "A", "C", 1.5)
        add_road(graph, "R4", "C", "D", 1.5)
        first = dijkstra(graph, "A", "D", TIME_MODE)
        self.assertEqual(first.path, ["A", "B", "D"])
        graph.close_road("R2")
        second = dijkstra(graph, "A", "D", TIME_MODE)
        self.assertEqual(second.path, ["A", "C", "D"])
        self.assertAlmostEqual(second.total_distance_km, 3.0)

    def test_area10_disconnected_and_invalid_inputs(self):
        """[AREA 10] Invalid locations, same start/end, disconnected and bad mode."""
        graph = Graph()
        for name in ("A", "B", "C", "D"):
            graph.add_node(name)
        add_road(graph, "R1", "A", "B", 1.0)
        add_road(graph, "R2", "C", "D", 1.0)
        names = {"A": "Alpha", "B": "Beta", "C": "Gamma", "D": "Delta"}

        res = dijkstra(graph, "Z", "A", DISTANCE_MODE, names)
        self.assertFalse(res.found)
        self.assertIn("Invalid starting location", res.message)

        res = dijkstra(graph, "A", "Z", DISTANCE_MODE, names)
        self.assertFalse(res.found)
        self.assertIn("Invalid destination", res.message)

        res = dijkstra(graph, "A", "A", DISTANCE_MODE, names)
        self.assertFalse(res.found)
        self.assertIn("same location", res.message)

        res = dijkstra(graph, "A", "D", DISTANCE_MODE, names)
        self.assertFalse(res.found)
        self.assertIn("No available route", res.message)
        self.assertIn("Alpha", res.message)
        self.assertIn("Delta", res.message)

        with self.assertRaises(ValueError):
            dijkstra(graph, "A", "B", "scenic")

        # disconnecting by closing the only road is reported the same way
        graph.close_road("R1")
        res = dijkstra(graph, "A", "B", DISTANCE_MODE)
        self.assertFalse(res.found)
        self.assertIn("No available route", res.message)

    def test_route_result_path_text(self):
        graph = map_data.build_graph()
        result = dijkstra(graph, "L4", "L1", DISTANCE_MODE)
        self.assertEqual(result.path, ["L4", "L1"])
        self.assertEqual(result.path_text(), "L4 -> L1")
        self.assertEqual(result.path_text({"L4": "Bus Stand", "L1": "Clock Tower"}), "Bus Stand -> Clock Tower")


# ----------------------------------------------------------------------
# 13, 14, 15: Signals
# ----------------------------------------------------------------------
class TestSignals(unittest.TestCase):

    def _run_until(self, signal, target_phase, max_steps=4000, dt=0.05, counts=None):
        for _ in range(max_steps):
            signal.update(dt, counts)
            self.assertTrue(signal.is_safe())
            if signal.phase == target_phase:
                return
        self.fail(f"phase {target_phase} not reached")

    def test_area13_signal_transition_sequence(self):
        """[AREA 13] Fixed two-phase cycle: NS G -> NS Y -> AR -> EW G -> EW Y -> AR (60 s)."""
        signal = SignalController("Test", adaptive=False)
        self.assertEqual(signal.phase, NS_GREEN)
        self.assertEqual(signal.countdown(), 25)
        phases = [signal.phase]
        changes_at = []
        elapsed = 0.0
        for _ in range(1400):                       # 70 simulated seconds
            signal.update(0.05)
            elapsed += 0.05
            self.assertTrue(signal.is_safe())
            if signal.phase != phases[-1]:
                phases.append(signal.phase)
                changes_at.append(round(elapsed, 2))
        self.assertEqual(phases[:7], [NS_GREEN, NS_YELLOW, ALL_RED, EW_GREEN, EW_YELLOW, ALL_RED, NS_GREEN])
        self.assertEqual(len(phases), 7)            # one full 60 s cycle in 60 s (+ initial)
        self.assertAlmostEqual(changes_at[0], 25.0, delta=0.11)
        self.assertAlmostEqual(changes_at[1], 28.0, delta=0.11)
        self.assertAlmostEqual(changes_at[2], 30.0, delta=0.11)
        self.assertAlmostEqual(changes_at[3], 55.0, delta=0.11)
        self.assertAlmostEqual(changes_at[4], 58.0, delta=0.11)
        self.assertAlmostEqual(changes_at[5], 60.0, delta=0.11)

    def test_area13_lights_follow_phase_and_never_conflict(self):
        signal = SignalController("Test", adaptive=True)
        expected = {
            NS_GREEN: {"NS": GREEN, "EW": RED},
            NS_YELLOW: {"NS": YELLOW, "EW": RED},
            EW_GREEN: {"NS": RED, "EW": GREEN},
            EW_YELLOW: {"NS": RED, "EW": YELLOW},
            ALL_RED: {"NS": RED, "EW": RED},
        }
        seen = set()
        for _ in range(4000):                       # 200 s, both adaptive extremes
            counts = {"NS": 12, "EW": 0} if int(signal.timer * 10) % 2 else {"NS": 0, "EW": 6}
            signal.update(0.05, counts)
            lights = signal.lights()
            self.assertEqual(lights, expected[signal.phase])
            self.assertTrue(signal.is_safe())
            if signal.phase in (NS_GREEN, EW_GREEN, NS_YELLOW, EW_YELLOW):
                self.assertFalse(lights["NS"] in ACTIVE_LIGHTS and lights["EW"] in ACTIVE_LIGHTS)
            seen.add(signal.phase)
        self.assertTrue({NS_GREEN, NS_YELLOW, EW_GREEN, EW_YELLOW, ALL_RED}.issubset(seen))
        self.assertEqual(signal.light_for_dir("N"), signal.lights()["NS"])
        self.assertEqual(signal.light_for_dir("E"), signal.lights()["EW"])

    def test_area14_countdown_timer(self):
        """[AREA 14] Countdown counts whole seconds left in the current phase."""
        signal = SignalController("Test", adaptive=False)
        self.assertEqual(signal.countdown(), 25)
        signal.update(10.2)
        self.assertEqual(signal.countdown(), 15)
        signal.update(9.0)
        self.assertEqual(signal.countdown(), 6)
        signal.update(5.6)                          # 25 - 24.8 = 0.2 left -> 1 s shown
        self.assertEqual(signal.phase, NS_GREEN)
        self.assertEqual(signal.countdown(), 1)
        signal.update(0.3)                          # crosses into yellow, timer 3.0
        self.assertEqual(signal.phase, NS_YELLOW)
        self.assertEqual(signal.countdown(), 3)
        signal.update(1.0)
        self.assertEqual(signal.countdown(), 2)
        signal.update(2.0)                          # yellow done -> all red 2 s
        self.assertEqual(signal.phase, ALL_RED)
        self.assertEqual(signal.countdown(), 2)
        self.assertEqual(signal.phase_label(), "ALL RED")

    def test_area15_adaptive_green_bands(self):
        """[AREA 15] Adaptive green at green start: 0-3 -> 15 s, 4-8 -> 25 s, 9+ -> 40 s."""
        self.assertEqual(adaptive_green_seconds(0), 15)
        self.assertEqual(adaptive_green_seconds(3), 15)
        self.assertEqual(adaptive_green_seconds(4), 25)
        self.assertEqual(adaptive_green_seconds(8), 25)
        self.assertEqual(adaptive_green_seconds(9), 40)
        self.assertEqual(adaptive_green_seconds(30), 40)

        signal = SignalController("Adaptive", adaptive=True)
        # initial phase is fixed 25 s
        self.assertEqual(signal.phase, NS_GREEN)
        self.assertEqual(signal.countdown(), 25)

        signal.update(25.0, {"NS": 5, "EW": 12})    # NS green done -> NS yellow 3 (fixed)
        self.assertEqual(signal.phase, NS_YELLOW)
        self.assertEqual(signal.countdown(), 3)
        signal.update(3.0, {"NS": 5, "EW": 12})
        self.assertEqual(signal.phase, ALL_RED)
        self.assertEqual(signal.countdown(), 2)
        signal.update(2.0, {"NS": 5, "EW": 12})
        self.assertEqual(signal.phase, EW_GREEN)
        self.assertEqual(signal.green_duration, 40)   # EW had 12 waiting -> 9+ band
        self.assertEqual(signal.countdown(), 40)
        self.assertIn("9+ waiting", signal.reason)
        self.assertIn("EW", signal.reason)

        signal.update(40.0, {"NS": 2, "EW": 0})
        self.assertEqual(signal.phase, EW_YELLOW)
        self.assertEqual(signal.countdown(), 3)
        signal.update(3.0, {"NS": 2, "EW": 0})
        self.assertEqual(signal.phase, ALL_RED)
        signal.update(2.0, {"NS": 2, "EW": 0})
        self.assertEqual(signal.phase, NS_GREEN)
        self.assertEqual(signal.green_duration, 15)   # NS had 2 waiting -> 0-3 band
        self.assertEqual(signal.countdown(), 15)
        self.assertIn("0-3 waiting", signal.reason)

        signal.update(15.0, {"NS": 0, "EW": 6})
        signal.update(3.0, {"NS": 0, "EW": 6})
        signal.update(2.0, {"NS": 0, "EW": 6})
        self.assertEqual(signal.phase, EW_GREEN)
        self.assertEqual(signal.green_duration, 25)   # EW had 6 waiting -> 4-8 band
        self.assertIn("4-8 waiting", signal.reason)

    def test_area15_adaptive_never_starves_an_axis(self):
        """Even with a very busy EW approach both axes get green regularly."""
        signal = SignalController("Adaptive", adaptive=True)
        green_starts = []
        previous = signal.phase
        for _ in range(4000):                       # 200 s
            signal.update(0.05, {"NS": 0, "EW": 20})
            if signal.phase != previous:
                if signal.phase in (NS_GREEN, EW_GREEN):
                    green_starts.append((signal.phase, round(signal.timer, 1)))
                previous = signal.phase
        axes = [g[0] for g in green_starts]
        self.assertIn(NS_GREEN, axes)
        self.assertIn(EW_GREEN, axes)
        for i in range(1, len(axes)):
            self.assertNotEqual(axes[i], axes[i - 1])   # strictly alternating
        ew_lengths = [length for phase, length in green_starts if phase == EW_GREEN and length > 30]
        self.assertTrue(ew_lengths)                     # busy axis gets long greens
        self.assertIn(15.0, [length for phase, length in green_starts if phase == NS_GREEN])


class TestIntersectionQueues(unittest.TestCase):

    def test_queue_release_is_fifo_at_service_rate(self):
        inter = Intersection("L1", "Clock Tower", 0, 0, adaptive=False)
        vehicles = [make_vehicle(f"C-{i}") for i in range(4)]
        for v in vehicles:
            inter.enqueue(v, "N")
        self.assertEqual(inter.queue_snapshot(), {"N": 4, "S": 0, "E": 0, "W": 0})
        self.assertEqual(inter.counts(), {"NS": 4, "EW": 0})
        for v in vehicles:
            self.assertTrue(v.in_queue)
            self.assertEqual(v.queue_dir, "N")

        # NS is green at the start: one vehicle released immediately, then one per interval
        first = inter.release_ready(0.05, 0.65)
        self.assertEqual(first, [vehicles[0]])
        self.assertFalse(vehicles[0].in_queue)
        self.assertTrue(vehicles[0].released)
        self.assertEqual(inter.release_ready(0.30, 0.65), [])     # still servicing
        self.assertEqual(inter.release_ready(0.40, 0.65), [vehicles[1]])
        self.assertEqual(inter.release_ready(0.70, 0.65), [vehicles[2]])
        self.assertEqual(inter.release_ready(0.10, 0.65), [])
        self.assertEqual(inter.release_ready(0.60, 0.65), [vehicles[3]])
        self.assertTrue(inter.queues["N"].is_empty())

        # a red direction is never released and its timer resets
        inter.enqueue(make_vehicle("C-9"), "E")
        self.assertEqual(inter.release_ready(5.0, 0.65), [])
        self.assertEqual(inter.queue_snapshot()["E"], 1)
        self.assertEqual(inter.release_timers["E"], 0.0)

    def test_empty_queue_release_returns_nothing(self):
        inter = Intersection("L1", "Clock Tower", 0, 0)
        self.assertEqual(inter.release_ready(1.0, 0.65), [])
        self.assertEqual(inter.counts(), {"NS": 0, "EW": 0})


# ----------------------------------------------------------------------
# 16, 17, 18: Vehicles at signals + emergency priority
# ----------------------------------------------------------------------
class TestVehiclesAtSignals(unittest.TestCase):

    def test_area16_vehicle_stops_at_red(self):
        """[AREA 16] Ordinary vehicle stops at the red stop line and joins the FIFO queue."""
        sim = make_sim()
        sim.start()
        # L10 -> L5 -> L1 -> L4: first road R04 approaches L5 from the East (EW axis, red at t=0)
        vehicle = sim.add_vehicle("Car", "L10", "L4")
        self.assertIsNotNone(vehicle)
        road = vehicle.current_road()
        self.assertEqual(road.road_id, "R04")
        stop_pos = road.length_px - sim_mod.STOP_LINE_DIST

        run_steps(sim, 90)                          # 4.5 s: more than enough to reach the stop line
        self.assertEqual(vehicle.state, "Waiting")
        self.assertTrue(vehicle.in_queue)
        self.assertEqual(vehicle.queue_dir, "E")
        self.assertAlmostEqual(vehicle.progress, stop_pos, places=6)
        inter = sim.intersections["L5"]
        self.assertEqual(inter.queue_snapshot(), {"N": 0, "S": 0, "E": 1, "W": 0})
        self.assertEqual(inter.signal.phase, NS_GREEN)
        self.assertEqual(inter.signal.light_for_dir("E"), RED)
        self.assertEqual(vehicle.road_index, 0)
        self.assertGreater(vehicle.wait_time, 1.0)

        run_steps(sim, 300)                         # still red (t = 19.5 s)
        self.assertAlmostEqual(vehicle.progress, stop_pos, places=6)
        self.assertEqual(vehicle.state, "Waiting")

    def test_area17_vehicle_moves_on_green(self):
        """[AREA 17] Queued vehicle is released when its axis turns green and crosses."""
        sim = make_sim()
        sim.start()
        vehicle = sim.add_vehicle("Car", "L10", "L4")
        road = vehicle.current_road()
        stop_pos = road.length_px - sim_mod.STOP_LINE_DIST
        inter = sim.intersections["L5"]

        # run to just before the end of the NS green (t = 24.9 s)
        run_steps(sim, 498)
        self.assertEqual(inter.signal.phase, NS_GREEN)
        self.assertTrue(vehicle.in_queue)
        self.assertAlmostEqual(vehicle.progress, stop_pos, places=6)

        # through NS yellow, all-red, then EW green at t = 30 s
        release_step = None
        crossed_to = None
        for step in range(200):
            sim.step(sim_mod.SIM_DT)
            if vehicle.released and release_step is None:
                release_step = step
                self.assertEqual(inter.signal.light_for_dir("E"), GREEN)
                self.assertEqual(inter.signal.phase, EW_GREEN)
                self.assertFalse(vehicle.in_queue)
                self.assertTrue(inter.queues["E"].is_empty())
            if vehicle.road_index == 1 and crossed_to is None:
                crossed_to = vehicle.current_road().road_id
                self.assertFalse(vehicle.released)      # release flag resets on the next road
        self.assertIsNotNone(release_step)
        self.assertEqual(sim.arrived_count, 0)
        # after crossing L5 the vehicle continues on the second road of its route
        self.assertEqual(crossed_to, "R03")
        self.assertGreaterEqual(vehicle.road_index, 1)
        self.assertEqual(vehicle.current_road(), vehicle.roads[vehicle.road_index])

    def test_vehicle_does_not_cross_on_yellow(self):
        """A vehicle reaching the stop line as green turns yellow waits for the next green."""
        sim = make_sim()
        sim.start()
        inter = sim.intersections["L5"]
        run_steps(sim, 840)                         # t = 42.0 s: middle of EW green (30..45 s)
        self.assertEqual(inter.signal.phase, EW_GREEN)
        vehicle = sim.add_vehicle("Car", "L10", "L4")
        stop_pos = vehicle.current_road().length_px - sim_mod.STOP_LINE_DIST
        seen_yellow = False
        for _ in range(160):                        # to t = 50 s: through EW yellow and all-red
            sim.step(sim_mod.SIM_DT)
            if inter.signal.phase == EW_YELLOW:
                seen_yellow = True
                self.assertEqual(inter.signal.light_for_dir("E"), YELLOW)
            self.assertEqual(vehicle.road_index, 0)
        self.assertTrue(seen_yellow)
        self.assertEqual(inter.signal.phase, NS_GREEN)      # EW is red again at t = 50 s
        self.assertEqual(inter.signal.light_for_dir("E"), RED)
        self.assertEqual(vehicle.state, "Waiting")
        self.assertTrue(vehicle.in_queue)
        self.assertAlmostEqual(vehicle.progress, stop_pos, places=6)

    def test_waiting_vehicle_counts_update_in_dashboard(self):
        sim = make_sim()
        sim.start()
        sim.add_vehicle("Car", "L10", "L4")         # E approach at L5 (EW axis, red)
        sim.add_vehicle("Bus", "L1", "L10")         # W approach at L5 (EW axis, red)
        run_steps(sim, 120)                         # 6 s
        st = sim.stats()
        self.assertEqual(st["total"], 2)
        self.assertEqual(st["waiting"], 2)
        self.assertEqual(st["moving"], 0)
        self.assertEqual(st["arrived"], 0)
        inter = sim.intersections["L5"]
        self.assertEqual(inter.queue_snapshot(), {"N": 0, "S": 0, "E": 1, "W": 1})
        self.assertEqual(inter.counts(), {"NS": 0, "EW": 2})
        # FIFO: the first car is at the front of the east queue
        self.assertEqual(inter.queues["E"].peek().vtype, "Car")
        self.assertEqual(inter.queues["W"].peek().vtype, "Bus")
        self.assertGreater(st["avg_wait"], 2.0)
        self.assertLess(st["avg_wait"], 3.0)


class TestEmergencyPriority(unittest.TestCase):

    def test_area18_emergency_priority_sequence(self):
        """[AREA 18] Approach -> request -> yellow -> all-red -> emergency green -> pass -> normal."""
        sim = make_sim()
        sim.start()
        em = sim.add_vehicle("Ambulance", "L10", "L4")
        self.assertTrue(em.is_emergency)
        self.assertEqual(em.priority_rank, 1)
        sig = sim.intersections["L5"].signal
        self.assertEqual(sig.phase, NS_GREEN)
        phases = [sig.phase]
        saw_waiting_on_red = False
        conflict_free = True
        for _ in range(400):                        # 20 s
            sim.step(sim_mod.SIM_DT)
            if not sig.is_safe():
                conflict_free = False
            lights = sig.lights()
            if lights["NS"] in ACTIVE_LIGHTS and lights["EW"] in ACTIVE_LIGHTS:
                conflict_free = False
            if sig.phase != phases[-1]:
                phases.append(sig.phase)
            if em.state == "Waiting" and sig.light_for_dir("E") == RED and em.current_road_id() == "R04":
                saw_waiting_on_red = True
            if len(phases) >= 7:                    # full cycle back to normal NS green
                break
        self.assertTrue(conflict_free)
        self.assertTrue(saw_waiting_on_red)         # it obeyed the red until cleared
        self.assertEqual(phases, [NS_GREEN, NS_YELLOW, ALL_RED, EM_GREEN, EW_YELLOW, ALL_RED, NS_GREEN])
        self.assertIsNone(sig.emergency_vehicle)    # priority released after passing
        self.assertGreaterEqual(em.road_index, 1)
        self.assertEqual(em.current_road().road_id, "R03")
        texts = [e["text"] for e in sim.events.recent(sim.events.size())]
        joined = " | ".join(texts)
        self.assertIn("requested emergency priority", joined)
        self.assertIn("yellow 3 s, all-red 2 s required first", joined)
        self.assertIn("green granted to emergency vehicle AMB-1", joined)
        self.assertIn("cleared", joined)

    def test_area18_priority_rank_order_in_heap(self):
        """[AREA 18] Ambulance > Fire Brigade > Rescue Vehicle via min-heap of (rank, arrival)."""
        signal = SignalController("Ranking", adaptive=False)
        self.assertTrue(signal.request_priority("RES-1", "EW", 3))
        self.assertTrue(signal.request_priority("AMB-1", "EW", 1))
        self.assertTrue(signal.request_priority("FIRE-1", "EW", 2))
        self.assertFalse(signal.request_priority("AMB-1", "EW", 1))    # duplicate ignored
        self.assertEqual(signal.requests.size(), 3)
        check_heap_valid(self, signal.requests)

        order = []
        for _ in range(3):
            run_signal_until(self, signal, EM_GREEN)
            served = signal.emergency_vehicle
            order.append(served)
            self.assertEqual(signal.lights(), {"NS": RED, "EW": GREEN})
            self.assertEqual(signal.phase, EM_GREEN)
            self.assertTrue(signal.is_safe())
            self.assertTrue(signal.release_priority(served))
            self.assertEqual(signal.phase, EW_YELLOW)   # clearance before anything else
            run_signal_until(self, signal, ALL_RED)
        self.assertEqual(order, ["AMB-1", "FIRE-1", "RES-1"])
        # with no requests left the signal returns to its normal alternating cycle
        run_signal_until(self, signal, NS_GREEN)
        self.assertIsNone(signal.emergency_vehicle)
        self.assertTrue(signal.requests.is_empty())

    def test_area18_same_axis_emergency_holds_green(self):
        """A request on the already-green axis is served without a conflicting switch."""
        signal = SignalController("SameAxis", adaptive=False)
        signal.request_priority("AMB-2", "NS", 1)
        signal.update(0.05)
        self.assertEqual(signal.phase, EM_GREEN)
        self.assertEqual(signal.lights(), {"NS": GREEN, "EW": RED})
        self.assertEqual(signal.emergency_vehicle, "AMB-2")
        self.assertEqual(signal.countdown(), 20)     # safety timeout while held
        signal.update(10.0)
        self.assertEqual(signal.phase, EM_GREEN)
        self.assertTrue(signal.release_priority("AMB-2"))
        self.assertEqual(signal.phase, NS_YELLOW)
        self.assertIsNone(signal.emergency_vehicle)

    def test_area18_conflicting_request_waits_for_clearance(self):
        signal = SignalController("Clearance", adaptive=False)
        signal.update(30.0)                          # NS yellow + all-red done -> EW green
        self.assertEqual(signal.phase, EW_GREEN)
        signal.request_priority("AMB-3", "NS", 1)
        signal.update(0.05)
        self.assertEqual(signal.phase, EW_YELLOW)    # must clear EW first
        self.assertEqual(signal.lights(), {"NS": RED, "EW": YELLOW})
        self.assertGreaterEqual(signal.timer, 2.9)
        signal.update(3.0)
        self.assertEqual(signal.phase, ALL_RED)
        self.assertEqual(signal.lights(), {"NS": RED, "EW": RED})
        signal.update(2.0)
        self.assertEqual(signal.phase, EM_GREEN)
        self.assertEqual(signal.emergency_vehicle, "AMB-3")
        self.assertEqual(signal.lights(), {"NS": GREEN, "EW": RED})

    def test_area18_cancel_pending_request(self):
        signal = SignalController("Cancel", adaptive=False)
        self.assertTrue(signal.request_priority("RES-9", "EW", 3))
        self.assertTrue(signal.cancel_priority("RES-9"))
        self.assertTrue(signal.requests.is_empty())
        self.assertFalse(signal.cancel_priority("RES-9"))
        signal.update(0.05)                          # no request -> NS green keeps running
        self.assertEqual(signal.phase, NS_GREEN)

    def test_area18_emergency_detection_distance(self):
        """Priority is requested only when the emergency vehicle is close to the signal."""
        sim = make_sim()
        sim.start()
        # L12 -> L2 -> L4: R05 (no signal at L2), then R08 arriving at signal L4 from the North
        em = sim.add_vehicle("Ambulance", "L12", "L4")
        self.assertEqual([r.road_id for r in em.roads], ["R05", "R08"])
        self.assertIsNone(em.emergency_requested_for)
        sim.step(sim_mod.SIM_DT)
        self.assertIsNone(em.emergency_requested_for)          # still on R05, far from L4
        run_steps(sim, 69)                                     # 3.5 s -> on R08, ~83 px in
        self.assertEqual(em.current_road().road_id, "R08")
        self.assertIsNotNone(em.emergency_requested_for)
        self.assertEqual(em.emergency_requested_for, "L4")
        texts = [e["text"] for e in sim.events.recent(sim.events.size())]
        self.assertTrue(any("requested emergency priority" in t and "AMB-1" in t for t in texts))
        self.assertTrue(any("green granted to emergency vehicle AMB-1" in t for t in texts))

    def test_emergency_priority_order_in_simulation(self):
        """Two emergencies approaching the same signal: rank 1 is served before rank 3."""
        sim = make_sim()
        sim.start()
        rescue = sim.add_vehicle("Rescue Vehicle", "L10", "L1")   # E approach at L5, rank 3
        ambulance = sim.add_vehicle("Ambulance", "L9", "L1")      # N approach at L5, rank 1
        self.assertEqual((rescue.id, rescue.priority_rank), ("RES-1", 3))
        self.assertEqual((ambulance.id, ambulance.priority_rank), ("AMB-1", 1))
        sig = sim.intersections["L5"].signal
        run_steps(sim, 2)
        # the Ambulance (rank 1, already-green NS axis) is served at once; Rescue still waits
        self.assertEqual(sig.emergency_vehicle, "AMB-1")
        self.assertEqual(sig.requests.size(), 1)
        self.assertTrue(sig.has_request("RES-1"))
        served = []
        for _ in range(300):                                     # 15 s
            sim.step(sim_mod.SIM_DT)
            self.assertTrue(sig.is_safe())
            current = sig.emergency_vehicle
            if current is not None and (not served or served[-1] != current):
                served.append(current)
        self.assertEqual(served, ["AMB-1", "RES-1"])


# ----------------------------------------------------------------------
# 19, 20: Emergency rerouting and arrivals
# ----------------------------------------------------------------------
class TestSimulationFlows(unittest.TestCase):

    def test_area19_emergency_rerouted_on_road_closure(self):
        """[AREA 19] Closing a road on the emergency route reroutes it and updates the ETA."""
        sim = make_sim()                                 # empty network: routes depend on closures only
        sim.start()
        result = sim.dispatch_emergency("Ambulance", "L12", "L9")
        self.assertTrue(result["ok"])
        em = result["vehicle"]
        # free-flow fastest route: L12 -> L2 -> L3 -> L9 (R05, R06, R07)
        self.assertEqual(em.path, ["L12", "L2", "L3", "L9"])
        self.assertEqual([r.road_id for r in em.roads], ["R05", "R06", "R07"])
        eta_before = em.eta_seconds
        run_steps(sim, 30)                               # 1.5 s: vehicle is on R05 heading to L2
        self.assertEqual(em.current_road_id(), "R05")
        self.assertGreater(em.progress, 0.0)
        progress_before = em.progress

        self.assertTrue(sim.close_road("R07"))
        # rerouted from the next reachable node L2: L2 -> L1 -> L5 -> L9 (no R06, no R07)
        self.assertEqual([r.road_id for r in em.roads], ["R05", "R10", "R03", "R20"])
        self.assertEqual(em.path, ["L12", "L2", "L1", "L5", "L9"])
        self.assertEqual(em.current_road_id(), "R05")    # keeps moving on its current road
        self.assertAlmostEqual(em.progress, progress_before)
        self.assertEqual(em.state, "Moving")
        self.assertIsNotNone(em.eta_seconds)
        self.assertGreater(em.eta_seconds, eta_before)   # detour is longer

        remaining_px = (em.current_road().length_px - em.progress)
        remaining_px += sum(r.length_px for r in em.roads[em.road_index + 1:])
        self.assertAlmostEqual(em.eta_seconds, remaining_px / em.speed, places=6)
        self.assertAlmostEqual(sim.active_emergencies()[0]["eta"], em.eta_seconds)

        texts = [e["text"] for e in sim.events.recent(sim.events.size())]
        joined = " | ".join(texts)
        self.assertIn("Emergency Ambulance AMB-1 rerouted after R07 closed", joined)
        self.assertIn("Road R07", joined)
        self.assertIn("CLOSED", joined)
        self.assertIn("recalculated", joined)

        # the new route survives to arrival (no closed road is used)
        run_steps(sim, 600)
        self.assertEqual(sim.arrived_count, 1)
        self.assertEqual(sim.active_emergencies(), [])

    def test_area19_no_alternative_route_strands_then_reopen_recovers(self):
        """[AREA 19] No route after closure -> warning, vehicle waits; reopening resumes it."""
        sim = make_sim()
        sim.start()
        result = sim.dispatch_emergency("Fire Brigade", "L1", "L10")
        self.assertTrue(result["ok"])
        em = result["vehicle"]
        run_steps(sim, 5)                                # on the first road out of L1
        self.assertEqual(em.road_index, 0)
        self.assertTrue(sim.close_road("R04"))           # L5 -> L10 closed: reroute via L6
        self.assertIn("R18", [r.road_id for r in em.roads])
        self.assertTrue(sim.close_road("R18"))           # L6 -> L10 also closed: L10 isolated
        self.assertEqual(em.path, ["L1", "L5"])          # only the current road remains
        self.assertEqual([r.road_id for r in em.roads], ["R03"])

        run_steps(sim, 200)                              # 10 s: reaches L5 and finds no onward road
        self.assertEqual(em.state, "Stranded")
        self.assertEqual(em.path[-1], "L5")
        info = sim.active_emergencies()[0]
        self.assertEqual(info["state"], "Stranded")
        self.assertIsNone(info["eta"])
        self.assertIsNone(info["priority_at"])
        self.assertFalse(sim.intersections["L5"].signal.has_request(em.id))
        self.assertNotIn("R04", [r.road_id for r in em.roads])
        joined = " | ".join(e["text"] for e in sim.events.recent(sim.events.size()))
        self.assertIn("WARNING: no route available", joined)
        self.assertEqual(sim.alert_kind, "warning")

        # a new emergency to the isolated node is refused with a clear message
        refused = sim.dispatch_emergency("Ambulance", "L1", "L10")
        self.assertFalse(refused["ok"])
        self.assertIn("No available route", refused["message"])

        # reopening a road lets the stranded vehicle resume from where it stopped
        self.assertTrue(sim.reopen_road("R04"))
        self.assertEqual(em.state, "Moving")
        self.assertEqual(em.path, ["L5", "L10"])
        self.assertEqual([r.road_id for r in em.roads], ["R04"])
        self.assertEqual(em.road_index, 0)
        self.assertEqual(em.progress, 0.0)
        self.assertIsNotNone(em.eta_seconds)
        self.assertIn("1 stranded vehicle(s) resumed", sim.events.peek()["text"])
        self.assertIn("REOPENED", sim.events.peek()["text"])

    def test_area19_vehicle_on_closed_road_finishes_it(self):
        """Documented rule: a vehicle already on a road that closes finishes that road."""
        sim = make_sim()
        sim.start()
        fire = sim.add_vehicle("Fire Brigade", "L12", "L2")   # single road R05
        run_steps(sim, 10)
        self.assertEqual(fire.current_road_id(), "R05")
        self.assertTrue(sim.close_road("R05"))
        self.assertEqual(fire.state, "Moving")
        self.assertEqual(fire.current_road_id(), "R05")
        self.assertEqual([r.road_id for r in fire.roads], ["R05"])
        # it keeps the closed road it is on and is rerouted from its next node (the destination)
        self.assertIn("1 vehicle route(s) recalculated", sim.events.peek()["text"])
        # no new vehicle may enter the closed road
        self.assertIsNone(sim.add_vehicle("Car", "L12", "L2"))
        spawned = 0
        for a in map_data.NODE_IDS:
            for b in map_data.NODE_IDS:
                if a == b:
                    continue
                res = dijkstra(sim.graph, a, b, TIME_MODE)
                if res.found:
                    self.assertNotIn("R05", [r.road_id for r in res.roads])
                    spawned += 1
        self.assertGreater(spawned, 0)
        run_steps(sim, 200)
        self.assertEqual(sim.arrived_count, 1)
        self.assertEqual(sim.vehicles.size(), 0)

    def test_area20_ordinary_vehicle_arrival(self):
        """[AREA 20] A vehicle reaching its destination is removed and counted."""
        sim = make_sim()
        sim.start()
        car = sim.add_vehicle("Car", "L4", "L2")         # R08: 200 px, no signal at L2
        self.assertEqual(len(car.roads), 1)
        self.assertEqual(sim.vehicles.size(), 1)
        run_steps(sim, 40)                               # 2 s -> not yet arrived
        self.assertEqual(sim.arrived_count, 0)
        self.assertIn(car, sim.vehicles.to_list())
        run_steps(sim, 100)                              # 7 s total -> arrived
        self.assertEqual(car.state, "Arrived")
        self.assertEqual(sim.arrived_count, 1)
        self.assertEqual(sim.vehicles.size(), 0)
        self.assertIsNone(sim.vehicles.search(car.id))
        st = sim.stats()
        self.assertEqual(st["arrived"], 1)
        self.assertEqual(st["total"], 0)
        self.assertEqual(st["moving"], 0)
        self.assertEqual(st["waiting"], 0)
        self.assertGreaterEqual(st["avg_wait"], 0.0)     # free-flow trip: no waiting time
        self.assertIn("reached", sim.events.peek()["text"])

    def test_area19_planned_route_refreshes_on_condition_change(self):
        """Route planner result updates automatically when conditions change."""
        sim = make_sim()
        res = sim.plan_route("L2", "L6", DISTANCE_MODE)
        self.assertTrue(res.found)
        first_ids = [r.road_id for r in res.roads]
        self.assertTrue(sim.close_road(first_ids[0]))
        self.assertTrue(sim.planned.found)
        self.assertNotIn(first_ids[0], [r.road_id for r in sim.planned.roads])
        # isolate destination -> planned becomes not found
        for road in sim.graph.all_roads():
            if "L6" in (road.u, road.v):
                sim.close_road(road.road_id)
        self.assertFalse(sim.planned.found)
        self.assertIn("No available route", sim.planned.message)

    def test_road_management_updates(self):
        sim = make_sim()
        road = sim.graph.get_road(sim.selected_road_id)
        self.assertEqual(sim.selected_road_id, road.road_id)
        self.assertEqual(sim.select_next_road(), sim.graph.all_roads()[1].road_id)
        self.assertFalse(sim.select_road("NOPE"))
        self.assertTrue(sim.select_road("R03"))

        self.assertTrue(sim.update_density("R03"))
        self.assertEqual(sim.graph.get_road("R03").background_load, 2)
        self.assertTrue(sim.update_density("R03"))
        self.assertEqual(sim.graph.get_road("R03").background_load, 4)
        self.assertIn("background load set to 4", sim.events.peek()["text"])
        # wrap-around once the load exceeds capacity
        for _ in range(4):
            sim.update_density("R03")
        self.assertEqual(sim.graph.get_road("R03").background_load, 0)

        self.assertTrue(sim.update_travel_time("R03"))
        self.assertEqual(sim.graph.get_road("R03").time_factor, TIME_FACTORS[1])
        self.assertIn("travel-time factor", sim.events.peek()["text"])
        self.assertTrue(sim.reset_road("R03"))
        self.assertEqual(sim.graph.get_road("R03").time_factor, 1.0)
        self.assertEqual(sim.graph.get_road("R03").background_load, 0)

        self.assertFalse(sim.close_road("NOPE"))
        self.assertFalse(sim.reopen_road("R03"))
        self.assertTrue(sim.close_road("R03"))
        self.assertEqual(sim.graph.get_road("R03").congestion_level(), "Closed")
        self.assertEqual(sim.stats()["closed"], 1)
        self.assertIn("CLOSED", sim.events.peek()["text"])
        self.assertTrue(sim.reopen_road("R03"))
        self.assertEqual(sim.stats()["closed"], 0)
        self.assertIn("REOPENED", sim.events.peek()["text"])


# ----------------------------------------------------------------------
# 20, 21, 22, 23: Simulation lifecycle, stats and invalid actions
# ----------------------------------------------------------------------
class TestLifecycle(unittest.TestCase):

    def test_area21_pause_resume_and_speed(self):
        """[AREA 21] Pause freezes clock/vehicles; speed 1x/2x/5x use the same sim clock."""
        sim = make_sim(seed=1, fleet=10, auto_spawn=True)
        self.assertEqual(sim.state, sim_mod.READY)
        sim.update(0.5)
        self.assertEqual(sim.sim_time, 0.0)              # READY does not advance
        self.assertTrue(sim.start())
        sim.update(0.05)
        self.assertGreater(sim.sim_time, 0.0)
        self.assertTrue(sim.pause())
        self.assertEqual(sim.state, sim_mod.PAUSED)

        frozen_time = sim.sim_time
        positions = {v.id: (v.road_index, v.progress) for v in sim.vehicles.to_list()}
        signal_timers = {nid: i.signal.timer for nid, i in sim.intersections.items()}
        for _ in range(50):
            sim.update(0.05)
        self.assertEqual(sim.sim_time, frozen_time)
        self.assertEqual({v.id: (v.road_index, v.progress) for v in sim.vehicles.to_list()}, positions)
        self.assertEqual({nid: i.signal.timer for nid, i in sim.intersections.items()}, signal_timers)

        self.assertTrue(sim.resume())
        sim.update(0.05)
        self.assertGreater(sim.sim_time, frozen_time)

        # speed multipliers use the same fixed simulation step
        sim.set_speed(1)
        t0 = sim.sim_time
        sim.update(0.05)
        delta1 = sim.sim_time - t0                    # 1 step = 0.05 s of sim time
        sim.set_speed(2)
        t0 = sim.sim_time
        sim.update(0.05)
        delta2 = sim.sim_time - t0
        sim.set_speed(5)
        t0 = sim.sim_time
        sim.update(0.05)
        delta5 = sim.sim_time - t0
        self.assertAlmostEqual(delta1, 0.05, places=6)
        self.assertAlmostEqual(delta2, 0.10, places=6)
        self.assertAlmostEqual(delta5, 0.25, places=6)
        self.assertEqual(sim_mod.SPEEDS, (1, 2, 5))

        # pause again stops everything, resume continues
        sim.pause()
        t0 = sim.sim_time
        sim.update(0.1)
        self.assertEqual(sim.sim_time, t0)
        sim.resume()
        sim.update(0.1)
        self.assertGreater(sim.sim_time, t0)

    def test_area21_speed_does_not_change_simulation_result(self):
        """1x and 5x run the same fixed steps, so they reach the same sim state for the same sim time."""
        a = make_sim(seed=9, fleet=8, auto_spawn=True)
        b = make_sim(seed=9, fleet=8, auto_spawn=True)
        a.start()
        b.start()
        run_steps(a, 100)                                 # 5.0 s of simulation in 100 steps
        b.set_speed(5)
        for _ in range(20):                               # 20 real frames of 0.05 s at 5x = 5.0 s sim
            b.update(0.05)
        self.assertAlmostEqual(a.sim_time, b.sim_time, places=6)
        self.assertEqual(a.arrived_count, b.arrived_count)
        self.assertEqual(a.vehicles.size(), b.vehicles.size())
        for va, vb in zip(a.vehicles.to_list(), b.vehicles.to_list()):
            self.assertEqual(va.id, vb.id)
            self.assertEqual(va.road_index, vb.road_index)
            self.assertAlmostEqual(va.progress, vb.progress, places=6)

    def test_update_caps_long_frames(self):
        sim = make_sim(seed=2, fleet=4, auto_spawn=True)
        sim.start()
        sim.update(5.0)                                   # huge frame is clamped to 0.1 s real
        self.assertLessEqual(sim.sim_time, 0.101)

    def test_area22_reset(self):
        """[AREA 22] Reset restores time 0, all roads open, no emergencies, initial fleet."""
        sim = make_sim(seed=4, fleet=6, auto_spawn=True)
        sim.start()
        run_steps(sim, 300)
        sim.close_road("R02")
        sim.update_density("R03")
        sim.update_travel_time("R03")
        sim.dispatch_emergency("Ambulance", "L3", "L7")
        sim.select_road("R09")
        sim.pause()
        self.assertGreater(sim.sim_time, 0.0)

        sim.reset()
        self.assertEqual(sim.state, sim_mod.READY)
        self.assertEqual(sim.speed, 1)
        self.assertEqual(sim.sim_time, 0.0)
        self.assertAlmostEqual(sim.spawn_timer, 0.6)
        self.assertEqual(sim.arrived_count, 0)
        self.assertEqual(sim.vehicles.size(), 6)
        self.assertTrue(all(not v.is_emergency for v in sim.vehicles.to_list()))
        self.assertTrue(all(v.road_index == 0 and v.progress == 0.0 for v in sim.vehicles.to_list()))
        for road in sim.graph.all_roads():
            self.assertEqual(road.status, "Open")
            self.assertEqual(road.background_load, 0)
            self.assertEqual(road.time_factor, 1.0)
        for inter in sim.intersections.values():
            self.assertEqual(inter.signal.phase, NS_GREEN)
            self.assertEqual(inter.signal.timer, ts.INITIAL_GREEN_TIME)
            self.assertTrue(inter.signal.requests.is_empty())
            self.assertEqual(inter.counts(), {"NS": 0, "EW": 0})
        self.assertEqual(sim.events.size(), 1)
        self.assertIn("reset", sim.events.peek()["text"])
        self.assertEqual(sim.planned, None)
        self.assertEqual(sim.active_emergencies(), [])
        st = sim.stats()
        self.assertEqual(st["total"], 6)
        self.assertEqual(st["emergencies"], 0)
        self.assertEqual(st["closed"], 0)
        self.assertEqual(st["arrived"], 0)
        self.assertEqual(st["sim_time"], 0.0)
        self.assertEqual(sim.start(), True)               # can start again after reset
        self.assertTrue(sim.start() is False)

    def test_area23_invalid_actions(self):
        """[AREA 23] Invalid actions fail gracefully with clear results."""
        sim = make_sim()
        self.assertTrue(sim.start())
        self.assertFalse(sim.start())                     # already running
        self.assertTrue(sim.pause())
        self.assertFalse(sim.pause())                     # already paused
        self.assertTrue(sim.resume())
        self.assertFalse(sim.resume())                    # already running
        self.assertFalse(sim.set_speed(3))
        self.assertFalse(sim.set_speed(0))
        self.assertFalse(sim.set_speed("fast"))
        self.assertEqual(sim.speed, 1)

        self.assertIsNone(sim.add_vehicle("Car", "L1", "L1"))
        self.assertIsNone(sim.add_vehicle("Car", "L1", "NOWHERE"))
        self.assertIsNone(sim.add_vehicle("Truck", "L1", "L2", mode="teleport"))
        self.assertIsNone(sim.add_vehicle("Spaceship", "L1", "L2"))

        bad = sim.dispatch_emergency("Helicopter", "L3", "L6")
        self.assertFalse(bad["ok"])
        self.assertIn("Invalid emergency vehicle type", bad["message"])
        bad = sim.dispatch_emergency("Ambulance", "L99", "L6")
        self.assertFalse(bad["ok"])
        self.assertIn("Invalid starting location", bad["message"])
        bad = sim.dispatch_emergency("Ambulance", "L3", "L99")
        self.assertFalse(bad["ok"])
        self.assertIn("Invalid destination", bad["message"])
        bad = sim.dispatch_emergency("Ambulance", "L3", "L3")
        self.assertFalse(bad["ok"])
        self.assertIn("same location", bad["message"])
        self.assertEqual(sim.vehicles.size(), 0)

        self.assertFalse(sim.close_road("R99"))
        self.assertFalse(sim.reopen_road("R99"))
        self.assertFalse(sim.update_density("R99"))
        self.assertFalse(sim.update_travel_time("R99"))
        self.assertFalse(sim.reset_road("R99"))
        self.assertFalse(sim.select_road("R99"))
        self.assertEqual(sim.selected_road_id, "R01")

        res = sim.plan_route("L1", "L1", DISTANCE_MODE)
        self.assertFalse(res.found)
        self.assertIn("same location", res.message)
        res = sim.plan_route("L1", "L99", TIME_MODE)
        self.assertFalse(res.found)
        self.assertIn("Invalid destination", res.message)
        with self.assertRaises(ValueError):
            sim.plan_route("L1", "L2", "bad-mode")

    def test_vehicle_type_specs(self):
        self.assertEqual(set(VEHICLE_SPECS), {"Car", "Motorcycle", "Bus", "Truck", "Ambulance",
                                               "Fire Brigade", "Rescue Vehicle"})
        self.assertEqual(set(EMERGENCY_TYPES), {"Ambulance", "Fire Brigade", "Rescue Vehicle"})
        ranks = {t: VEHICLE_SPECS[t]["rank"] for t in EMERGENCY_TYPES}
        self.assertEqual(ranks, {"Ambulance": 1, "Fire Brigade": 2, "Rescue Vehicle": 3})
        for ordinary in ("Car", "Motorcycle", "Bus", "Truck"):
            self.assertGreater(VEHICLE_SPECS[ordinary]["rank"], 3)
        for spec in VEHICLE_SPECS.values():
            self.assertGreater(spec["speed"], 0)
            self.assertGreater(spec["length"], 0)
            self.assertGreater(spec["width"], 0)
            self.assertEqual(len(spec["color"]), 3)
        car = make_vehicle("C-1", "Car")
        self.assertEqual((car.id, car.vtype, car.origin, car.destination, car.road_index, car.state),
                         ("C-1", "Car", "L1", "L2", 0, "Moving"))
        self.assertEqual((car.speed, car.length, car.width, car.color), (50.0, 14, 8, (96, 165, 250)))
        self.assertFalse(car.is_emergency)
        self.assertTrue(make_vehicle("AMB-1", "Ambulance").is_emergency)

    def test_stats_are_live(self):
        sim = make_sim()
        sim.start()
        sim.add_vehicle("Car", "L4", "L2")
        sim.add_vehicle("Bus", "L10", "L4")
        run_steps(sim, 120)                               # 6 s: car arrived, bus waiting at L5
        st = sim.stats()
        self.assertEqual(st["total"], 1)
        self.assertEqual(st["waiting"], 1)
        self.assertEqual(st["moving"], 0)
        self.assertEqual(st["arrived"], 1)
        self.assertEqual(st["emergencies"], 0)
        self.assertIsNone(st["emergency_eta"])
        self.assertAlmostEqual(st["avg_wait"], st["avg_wait"])   # numeric
        self.assertGreater(st["avg_wait"], 0.0)
        self.assertAlmostEqual(st["sim_time"], 6.0, places=6)

        result = sim.dispatch_emergency("Ambulance", "L12", "L9")
        self.assertTrue(result["ok"])
        st = sim.stats()
        self.assertEqual(st["emergencies"], 1)
        self.assertIsNotNone(st["emergency_eta"])
        self.assertAlmostEqual(st["emergency_eta"], result["vehicle"].eta_seconds)

        top = sim.most_congested(3)
        self.assertLessEqual(len(top), 3)
        densities = [r.density() for r in top]
        self.assertEqual(densities, sorted(densities, reverse=True))
        self.assertTrue(all(r.is_open() for r in top))

    def test_emergency_dispatch_validations_and_eta(self):
        sim = make_sim()
        for vtype, rank in (("Ambulance", 1), ("Fire Brigade", 2), ("Rescue Vehicle", 3)):
            result = sim.dispatch_emergency(vtype, "L3", "L6")
            self.assertTrue(result["ok"], result["message"])
            em = result["vehicle"]
            self.assertEqual(em.vtype, vtype)
            self.assertEqual(em.priority_rank, rank)
            self.assertAlmostEqual(result["eta"], em.eta_seconds)
            self.assertGreater(em.eta_seconds, 0)
            self.assertIn("dispatched", result["message"])
            self.assertIn("live ETA", result["message"])
        self.assertEqual(len(sim.active_emergencies()), 3)
        # the fastest-time route is used, ETA decreases while it travels
        em = sim.active_emergencies()[0]["vehicle"]
        eta0 = em.eta_seconds
        run_steps(sim, 40)
        self.assertLess(em.eta_seconds, eta0)

    def test_vehicle_position_geometry(self):
        sim = make_sim()
        sim.start()
        car = sim.add_vehicle("Car", "L8", "L4")          # horizontal road R01 going East
        em = sim.add_vehicle("Ambulance", "L8", "L4")
        self.assertEqual(car.current_road().road_id, "R01")
        run_steps(sim, 20)
        px, py, ux, uy = sim.vehicle_position(car)
        self.assertAlmostEqual(ux, 1.0)
        self.assertAlmostEqual(uy, 0.0)
        self.assertAlmostEqual(px, 120 + car.progress, places=6)
        self.assertAlmostEqual(py, 390 + sim_mod.LANE_OFFSET, places=6)   # right-hand lane
        ex, ey, eux, euy = sim.vehicle_position(em)
        self.assertAlmostEqual(ey, 390.0, places=6)       # emergency uses central corridor
        points = sim.emergency_route_points(em)
        self.assertEqual(points[0], (ex, ey))
        self.assertEqual(points[-1], sim.locations["L4"].xy())
        self.assertEqual(car.state, "Moving")


# ----------------------------------------------------------------------
# 24: Long-running stability
# ----------------------------------------------------------------------
class TestLongRunningStability(unittest.TestCase):

    def test_area24_long_running_stability(self):
        """[AREA 24] 5 simulated minutes with traffic, emergencies and road closures:
        no conflicting greens, no broken queues, valid heap, bounded memory."""
        sim = sim_mod.Simulation(seed=123, initial_fleet=sim_mod.INITIAL_FLEET, auto_spawn=True)
        sim.start()
        sim.set_speed(5)
        rng = random.Random(99)
        steps = 6000                                       # 300 s of simulation time
        max_vehicles = 0
        max_events = 0
        phases = set()
        dispatches = 0
        closures = 0
        routed = 0
        started = time.perf_counter()
        for step in range(steps):
            if step % 700 == 350:                          # regular emergency dispatches
                origin, dest = rng.sample(map_data.NODE_IDS, 2)
                res = sim.dispatch_emergency(rng.choice(list(EMERGENCY_TYPES)), origin, dest)
                if res["ok"]:
                    dispatches += 1
            if step % 500 == 250:                          # close a random open road
                road = rng.choice(sim.graph.all_roads())
                if sim.close_road(road.road_id):
                    closures += 1
            if step % 500 == 420:                          # reopen roads again
                closed = [r.road_id for r in sim.graph.all_roads() if not r.is_open()]
                if closed:
                    sim.reopen_road(rng.choice(closed))
            if step % 300 == 100:                          # operator condition changes + route planning
                road = rng.choice(sim.graph.all_roads())
                if step % 600 == 100:
                    sim.update_density(road.road_id)
                else:
                    sim.update_travel_time(road.road_id)
                a, b = rng.sample(map_data.NODE_IDS, 2)
                if sim.plan_route(a, b, rng.choice([DISTANCE_MODE, TIME_MODE])).found:
                    routed += 1

            sim.step(sim_mod.SIM_DT)

            # --- invariants checked every single step ---
            st = sim.stats()
            max_vehicles = max(max_vehicles, st["total"])
            ordinary_count = sum(1 for v in sim.vehicles.to_list() if not v.is_emergency)
            # ordinary traffic is capped; dispatched emergency vehicles are exempt from the cap
            self.assertLessEqual(ordinary_count, sim_mod.MAX_ACTIVE_VEHICLES)
            self.assertLessEqual(st["total"], sim_mod.MAX_ACTIVE_VEHICLES + 8)
            for nid, inter in sim.intersections.items():
                sig = inter.signal
                self.assertTrue(sig.is_safe(), f"conflicting lights at {nid} step {step}")
                phases.add(sig.phase)
                for axis in ("NS", "EW"):
                    queued = sum(inter.queues[d].size() for d in "NSEW" if ts.axis_of(d) == axis)
                    self.assertEqual(queued, inter.counts()[axis])
                for d in "NSEW":
                    self.assertLessEqual(inter.queues[d].size(), sim_mod.MAX_ACTIVE_VEHICLES)
                    self.assertGreaterEqual(inter.release_timers[d], 0.0)
                check_heap_valid(self, sig.requests)
                for request in sig.requests.heap:
                    self.assertIn(request[2]["vehicle_id"], {"AMB-1", "AMB-2", "AMB-3", "AMB-4", "AMB-5", "AMB-6",
                                                             "AMB-7", "AMB-8", "AMB-9", "AMB-10",
                                                             "FIRE-1", "FIRE-2", "FIRE-3", "FIRE-4", "FIRE-5",
                                                             "FIRE-6", "FIRE-7", "FIRE-8", "FIRE-9", "FIRE-10",
                                                             "RES-1", "RES-2", "RES-3", "RES-4", "RES-5",
                                                             "RES-6", "RES-7", "RES-8", "RES-9", "RES-10"})
            seen_ids = set()
            for vehicle in sim.vehicles.to_list():
                self.assertNotIn(vehicle.id, seen_ids)
                seen_ids.add(vehicle.id)
                self.assertIn(vehicle.state, ("Moving", "Waiting", "Stranded"))
                self.assertIsNotNone(vehicle.current_road())
                road = vehicle.current_road()
                self.assertGreaterEqual(vehicle.progress, -1e-6)
                self.assertLessEqual(vehicle.progress, road.length_px + 1e-6)
                self.assertGreaterEqual(vehicle.road_index, 0)
                self.assertLess(vehicle.road_index, len(vehicle.roads))
                self.assertEqual(vehicle.current_road(), vehicle.roads[vehicle.road_index])
                if vehicle.state == "Stranded":
                    self.assertEqual(vehicle.next_node(), vehicle.path[-1])
            self.assertEqual(sim.vehicles.size(), len(seen_ids))

            if step % 25 == 0:
                max_events = max(max_events, sim.events.size())
                self.assertLessEqual(sim.events.size(), sim_mod.EVENT_HISTORY_LIMIT)
                # no vehicle that is still moving plans to use a closed road ahead
                for vehicle in sim.vehicles.to_list():
                    if vehicle.state == "Stranded":
                        continue
                    for road in vehicle.roads[vehicle.road_index + 1:]:
                        self.assertTrue(road.is_open(),
                                        f"{vehicle.id} plans closed road {road.road_id} at step {step}")
                for road in sim.graph.all_roads():
                    if not road.is_open():
                        self.assertEqual(road.congestion_level(), "Closed")

        elapsed = time.perf_counter() - started
        st = sim.stats()
        self.assertAlmostEqual(sim.sim_time, steps * sim_mod.SIM_DT, places=6)
        self.assertGreater(st["arrived"], 50)             # traffic keeps flowing
        self.assertGreater(dispatches, 5)
        self.assertGreater(closures, 5)
        self.assertGreater(routed, 10)
        self.assertLessEqual(max_events, sim_mod.EVENT_HISTORY_LIMIT)
        self.assertLessEqual(max_vehicles, sim_mod.MAX_ACTIVE_VEHICLES + 8)
        self.assertTrue({NS_GREEN, NS_YELLOW, EW_GREEN, EW_YELLOW, ALL_RED}.issubset(phases))
        # bounded state after the long run (no uncontrolled growth)
        self.assertEqual(len(sim.vehicles.to_list()), sim.vehicles.size())
        self.assertLessEqual(sim.vehicles.size(), sim_mod.MAX_ACTIVE_VEHICLES)
        self.assertLessEqual(sim.events.size(), sim_mod.EVENT_HISTORY_LIMIT)
        self.assertLessEqual(len(sim.intersections), 6)
        # the engine itself stays fast enough for a 60 FPS UI
        per_step_ms = elapsed * 1000.0 / steps
        self.assertLess(per_step_ms, 25.0, f"engine too slow: {per_step_ms:.2f} ms/step")

    def test_long_run_no_conflicting_greens_without_closures(self):
        """Simulation with heavy random traffic only: signals stay conflict free."""
        sim = sim_mod.Simulation(seed=7, initial_fleet=sim_mod.INITIAL_FLEET, auto_spawn=True)
        sim.start()
        for _ in range(2400):                              # 120 s
            sim.step(sim_mod.SIM_DT)
            for inter in sim.intersections.values():
                lights = inter.signal.lights()
                self.assertFalse(lights["NS"] in ACTIVE_LIGHTS and lights["EW"] in ACTIVE_LIGHTS)
            for vehicle in sim.vehicles.to_list():
                self.assertLessEqual(vehicle.progress, vehicle.current_road().length_px + 1e-6)
        st = sim.stats()
        self.assertGreater(st["arrived"], 50)
        self.assertEqual(sim.vehicles.size(), st["total"])


# ----------------------------------------------------------------------
# GUI tests (headless)
# ----------------------------------------------------------------------
class TestUI(unittest.TestCase):

    def setUp(self):
        import ui
        self.ui = ui
        self.sim = sim_mod.Simulation(seed=5)
        self.app = ui.App(sim=self.sim)
        self.app.draw()

    def tearDown(self):
        self.app.buttons = []

    def _buttons(self, label):
        return [b for b in self.app.buttons if b.label == label]

    def _click(self, label, index=0):
        found = self._buttons(label)
        self.assertTrue(found, f"button '{label}' not found on screen; have {[b.label for b in self.app.buttons]}")
        button = found[index]
        self.assertTrue(button.enabled, f"button '{label}' is disabled")
        hit = self.app.on_click(button.rect.center)
        self.assertTrue(hit)
        self.app.draw()
        return button

    def test_required_controls_exist(self):
        labels = [b.label for b in self.app.buttons]
        for required in ("START", "PAUSE", "RESUME", "RESET", "1x", "2x", "5x", "VIEW TRAFFIC HISTORY",
                         "Monitor", "Route", "Emergency", "Roads", "Events"):
            self.assertIn(required, labels)

    def test_start_pause_resume_reset_buttons(self):
        self._click("START")
        self.assertEqual(self.sim.state, sim_mod.RUNNING)
        self.sim.update(0.05)
        self.assertGreater(self.sim.sim_time, 0.0)
        self._click("PAUSE")
        self.assertEqual(self.sim.state, sim_mod.PAUSED)
        t0 = self.sim.sim_time
        self.sim.update(0.2)
        self.assertEqual(self.sim.sim_time, t0)
        self._click("RESUME")
        self.assertEqual(self.sim.state, sim_mod.RUNNING)
        self.sim.update(0.05)
        self.assertGreater(self.sim.sim_time, t0)
        self._click("RESET")
        self.assertEqual(self.sim.state, sim_mod.READY)
        self.assertEqual(self.sim.sim_time, 0.0)
        for label, speed in (("2x", 2), ("5x", 5), ("1x", 1)):
            self._click(label)
            self.assertEqual(self.sim.speed, speed)
        # invalid state actions give a message instead of crashing
        self.app.do_action("pause")
        self.assertIn("Cannot pause", self.app.message)
        self.app.do_action("speed", 9)
        self.assertIn("Invalid speed", self.app.message)
        self.app.draw()

    def test_route_tab_buttons(self):
        self._click("Route")
        self.assertEqual(self.app.tab, "Route")
        self._click(">", 0)                     # next FROM
        self.assertNotEqual(self.app.route_from, "L2")
        self._click("<", 0)                     # back to previous FROM
        self.assertEqual(self.app.route_from, "L2")
        self._click("Fastest Time")
        self.assertEqual(self.app.route_mode, TIME_MODE)
        self._click("Shortest Distance")
        self.assertEqual(self.app.route_mode, DISTANCE_MODE)
        self._click("CALCULATE ROUTE")
        self.assertIsNotNone(self.sim.planned)
        self.assertTrue(self.sim.planned.found)
        self.assertIn("Shortest route", self.app.message)
        # same start and destination is reported, not crashed
        self.app.route_to = self.app.route_from
        self._click("CALCULATE ROUTE")
        self.assertFalse(self.sim.planned.found)
        self.assertIn("same location", self.app.message)
        self.app.draw()

    def test_emergency_tab_buttons(self):
        self._click("Emergency")
        self.assertEqual(self.app.tab, "Emergency")
        for vtype in EMERGENCY_TYPES:
            self._click(vtype)
            self.assertEqual(self.app.em_type, vtype)
        self._click("Ambulance")                          # leave Ambulance selected
        self.assertEqual(self.app.em_type, "Ambulance")
        self.app.em_from = "L3"
        self.app.em_to = "L7"
        self.app.draw()
        self._click("DISPATCH EMERGENCY VEHICLE")
        self.assertIn("dispatched", self.app.em_message)
        self.assertEqual(len(self.sim.active_emergencies()), 1)
        for _ in range(60):
            self.sim.step(sim_mod.SIM_DT)
        self.app.draw()
        info = self.sim.active_emergencies()[0]
        self.assertEqual(info["id"], "AMB-1")
        # dispatch failure (isolate L10 first)
        self.sim.close_road("R04")
        self.sim.close_road("R18")
        self.app.em_from = "L3"
        self.app.em_to = "L10"
        self.app.draw()
        self._click("DISPATCH EMERGENCY VEHICLE")
        self.assertIn("No available route", self.app.em_message)
        self.app.draw()

    def test_roads_tab_buttons(self):
        self._click("Roads")
        self.assertEqual(self.app.tab, "Roads")
        first = self.sim.selected_road_id
        self._click("SELECT ROAD")
        second = self.sim.selected_road_id
        self.assertNotEqual(first, second)
        self._click("CLOSE ROAD")
        self.assertFalse(self.sim.graph.get_road(second).is_open())
        self.assertIn("CLOSED", self.app.road_message)
        self._click("CLOSE ROAD")                         # already closed -> message only
        self.assertIn("already closed", self.app.road_message)
        self._click("UPDATE DENSITY")
        self.assertEqual(self.sim.graph.get_road(second).background_load, 2)
        self._click("UPDATE TRAVEL TIME")
        self.assertEqual(self.sim.graph.get_road(second).time_factor, TIME_FACTORS[1])
        self._click("RESET ROAD")
        self.assertEqual(self.sim.graph.get_road(second).time_factor, 1.0)
        self._click("REOPEN ROAD")
        self.assertTrue(self.sim.graph.get_road(second).is_open())
        self.assertIn("REOPENED", self.app.road_message)
        self._click("REOPEN ROAD")                        # already open
        self.assertIn("already open", self.app.road_message)
        scroll0 = self.app.road_scroll
        self._click("v")
        self.assertEqual(self.app.road_scroll, scroll0 + 1)
        self._click("^")
        self.assertEqual(self.app.road_scroll, scroll0)
        # select a road straight from the table
        row = [b for b in self.app.buttons if b.action == "select_road" and b.payload == "R05"]
        self.assertTrue(row)
        self.assertTrue(self.app.on_click(row[0].rect.center))
        self.app.draw()
        self.assertEqual(self.sim.selected_road_id, "R05")

    def test_events_tab_and_view_history_button(self):
        self._click("START")
        run_steps(self.sim, 150)                           # 7.5 s of traffic -> a few log events
        self.app.draw()
        n = self.sim.events.size()
        self.assertGreater(n, 3)
        self._click("VIEW TRAFFIC HISTORY")
        self.assertEqual(self.app.tab, "Events")
        self.assertIn("Traffic history", self.app.message)
        self.assertIn(f"{n} stored event(s)", self.app.message)
        self.assertFalse(self._buttons("< Newer")[0].enabled)     # already at the newest event
        self._click("Older >")
        self.assertEqual(self.app.events_scroll, 1)
        self._click("< Newer")
        self.assertEqual(self.app.events_scroll, 0)
        for _ in range(n - 1):
            self._click("Older >")
        self.assertEqual(self.app.events_scroll, n - 1)
        self.assertFalse(self._buttons("Older >")[0].enabled)     # reached the oldest event
        self.app.do_action("events_older")                        # stays clamped
        self.assertEqual(self.app.events_scroll, n - 1)
        self.app.do_action("events_newer")
        self.assertEqual(self.app.events_scroll, n - 2)
        self.app.draw()

    def test_map_clicks_select_roads_and_signals(self):
        # click the middle of road R06 (Railway Station Road, horizontal at y = 190)
        road = self.sim.graph.get_road("R06")
        a = self.sim.locations[road.u]
        b = self.sim.locations[road.v]
        self.assertTrue(self.app.on_click(((a.x + b.x) // 2, a.y + 4)))
        self.app.draw()
        self.assertEqual(self.sim.selected_road_id, "R06")
        self.assertEqual(self.app.tab, "Roads")
        # click the Clock Tower signal node
        loc = self.sim.locations["L1"]
        self.assertTrue(self.app.on_click((loc.x, loc.y)))
        self.app.draw()
        self.assertEqual(self.app.selected_signal, "L1")
        self.assertEqual(self.app.tab, "Monitor")
        # click a signal badge above the node
        loc5 = self.sim.locations["L5"]
        self.assertTrue(self.app.on_click((loc5.x, loc5.y - 35)))
        self.app.draw()
        self.assertEqual(self.app.selected_signal, "L5")
        # click empty space on the map selects nothing
        self.assertFalse(self.app.on_click((40, 740)))
        # click outside the map and panels does nothing (bottom bar gap)
        self.assertFalse(self.app.on_click((960, 820)))
        self.app.draw()

    def test_monitor_signal_cards_clickable(self):
        cards = [b for b in self.app.buttons if b.action == "select_signal"]
        self.assertEqual(len(cards), len(map_data.SIGNAL_IDS))
        target = [b for b in cards if b.payload == "L5"][0]
        self.assertTrue(self.app.on_click(target.rect.center))
        self.app.draw()
        self.assertEqual(self.app.selected_signal, "L5")

    def test_keyboard_shortcuts(self):
        import pygame
        self.app.on_key(pygame.K_SPACE)
        self.assertEqual(self.sim.state, sim_mod.RUNNING)
        self.app.on_key(pygame.K_SPACE)
        self.assertEqual(self.sim.state, sim_mod.PAUSED)
        self.app.on_key(pygame.K_SPACE)
        self.assertEqual(self.sim.state, sim_mod.RUNNING)
        self.app.on_key(pygame.K_2)
        self.assertEqual(self.sim.speed, 2)
        self.app.on_key(pygame.K_3)
        self.assertEqual(self.sim.speed, 5)
        self.app.on_key(pygame.K_1)
        self.assertEqual(self.sim.speed, 1)
        self.app.on_key(pygame.K_TAB)
        self.assertEqual(self.app.tab, "Route")
        self.app.on_key(pygame.K_h)
        self.assertEqual(self.app.tab, "Events")
        self.app.on_key(pygame.K_r)
        self.assertEqual(self.sim.state, sim_mod.READY)
        self.assertEqual(self.app.tab, "Monitor")
        self.assertIsNone(self.app.selected_signal)
        self.app.on_key(pygame.K_ESCAPE)
        self.assertFalse(self.app.running)

    def test_all_tabs_render_under_busy_state(self):
        """Every tab draws without errors while traffic, emergency and closures are active."""
        sim = self.sim
        sim.start()
        for _ in range(900):                               # 45 s of traffic
            sim.step(sim_mod.SIM_DT)
        sim.plan_route("L2", "L6", DISTANCE_MODE)
        sim.dispatch_emergency("Ambulance", "L3", "L7")
        for _ in range(120):
            sim.step(sim_mod.SIM_DT)
        sim.select_road("R03")
        sim.close_road("R07")
        sim.update_density("R03")
        sim.update_travel_time("R05")
        self.app.selected_signal = "L1"
        for name in self.ui.TABS:
            self.app.do_action("tab", name)
            self.app.draw()
            self.assertEqual(self.app.tab, name)
        # drawing many frames stays responsive and creates no growing button list
        start = time.perf_counter()
        for _ in range(30):
            self.app.draw()
        elapsed = time.perf_counter() - start
        self.assertLess(elapsed / 30.0, 0.25)              # < 250 ms per frame on a test machine
        self.assertLess(len(self.app.buttons), 80)         # stale buttons are discarded every frame

    def test_event_handling_entry_points(self):
        import pygame
        self.app.handle_event(pygame.event.Event(pygame.QUIT))
        self.assertFalse(self.app.running)
        self.app.running = True
        self.app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_SPACE))
        self.assertEqual(self.sim.state, sim_mod.RUNNING)
        self.app.draw()
        start_btn = self._buttons("PAUSE")[0]
        self.app.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=start_btn.rect.center))
        self.assertEqual(self.sim.state, sim_mod.PAUSED)
        self.app.draw()
        self.app.handle_event(pygame.event.Event(pygame.MOUSEWHEEL, y=-2))
        self.app.draw()


if __name__ == "__main__":
    unittest.main(verbosity=2)
