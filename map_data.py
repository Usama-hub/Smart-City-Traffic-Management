"""Mianwali City map data for the traffic simulation.

DATA NOTICE
-----------
The place names below are real Mianwali-area landmarks and road destinations,
but the coordinates, road connections, distances and capacities are SAMPLE
data created for this coursework simulation. They are approximate and are NOT
verified road data. Everything map-related lives in this one file, so the
sample data can be replaced later with verified Mianwali road information
without changing the simulation code.

Map coordinates use a 980 x 780 pixel map area (x right, y down).
"""

import math

from graph import Graph, Road

DATA_NOTE = ("Sample road network inspired by real Mianwali place names. "
             "Locations, connections and distances are approximate and not verified.")

# kind: "signal" = signal-controlled intersection, "hospital", "landmark", "outbound"
LOCATION_DATA = [
    {"id": "L1",  "name": "Clock Tower (Ghanta Ghar)",  "short": "Clock Tower",    "x": 480, "y": 390, "kind": "signal"},
    {"id": "L2",  "name": "Mianwali Railway Station",   "short": "Railway Stn",    "x": 310, "y": 190, "kind": "landmark"},
    {"id": "L3",  "name": "DHQ Hospital Mianwali",      "short": "DHQ Hospital",   "x": 650, "y": 190, "kind": "hospital"},
    {"id": "L4",  "name": "General Bus Stand",          "short": "Bus Stand",      "x": 310, "y": 390, "kind": "signal"},
    {"id": "L5",  "name": "Kalabagh Chowk",             "short": "Kalabagh Chowk", "x": 650, "y": 390, "kind": "signal"},
    {"id": "L6",  "name": "Jinnah Stadium",             "short": "Jinnah Stadium", "x": 650, "y": 600, "kind": "signal"},
    {"id": "L7",  "name": "District Courts (Kachehri)", "short": "District Courts", "x": 310, "y": 600, "kind": "signal"},
    {"id": "L8",  "name": "Kalabagh Road",              "short": "Kalabagh Rd",    "x": 120, "y": 390, "kind": "outbound"},
    {"id": "L9",  "name": "Talagang Road",              "short": "Talagang Rd",    "x": 840, "y": 190, "kind": "outbound"},
    {"id": "L10", "name": "Sargodha Road",              "short": "Sargodha Rd",    "x": 840, "y": 390, "kind": "outbound"},
    {"id": "L11", "name": "Piplan Road",                "short": "Piplan Rd",      "x": 480, "y": 615, "kind": "outbound"},
    {"id": "L12", "name": "Daud Khel Road",             "short": "Daud Khel Rd",   "x": 120, "y": 190, "kind": "outbound"},
]

ROAD_DATA = [
    {"id": "R01", "name": "Kalabagh Road",            "from": "L8",  "to": "L4",  "distance_km": 1.9, "capacity": 8},
    {"id": "R02", "name": "City Centre Road",         "from": "L4",  "to": "L1",  "distance_km": 1.7, "capacity": 10},
    {"id": "R03", "name": "Ghanta Ghar Road",         "from": "L1",  "to": "L5",  "distance_km": 1.7, "capacity": 10},
    {"id": "R04", "name": "Sargodha Road",            "from": "L5",  "to": "L10", "distance_km": 1.9, "capacity": 8},
    {"id": "R05", "name": "Daud Khel Road",           "from": "L12", "to": "L2",  "distance_km": 1.9, "capacity": 6},
    {"id": "R06", "name": "Railway Station Road",     "from": "L2",  "to": "L3",  "distance_km": 3.4, "capacity": 8},
    {"id": "R07", "name": "Talagang Road",            "from": "L3",  "to": "L9",  "distance_km": 1.9, "capacity": 6},
    {"id": "R08", "name": "Bus Stand Road",           "from": "L2",  "to": "L4",  "distance_km": 2.0, "capacity": 6},
    {"id": "R09", "name": "Hospital Road",            "from": "L3",  "to": "L5",  "distance_km": 2.0, "capacity": 8},
    {"id": "R10", "name": "Station Link Road",        "from": "L1",  "to": "L2",  "distance_km": 2.6, "capacity": 6},
    {"id": "R11", "name": "Hospital Link Road",       "from": "L1",  "to": "L3",  "distance_km": 2.6, "capacity": 6},
    {"id": "R12", "name": "Kachehri Road",            "from": "L4",  "to": "L7",  "distance_km": 2.1, "capacity": 6},
    {"id": "R13", "name": "Stadium Road",             "from": "L5",  "to": "L6",  "distance_km": 2.1, "capacity": 6},
    {"id": "R14", "name": "Piplan Road (West)",       "from": "L7",  "to": "L11", "distance_km": 1.7, "capacity": 6},
    {"id": "R15", "name": "Piplan Road (East)",       "from": "L11", "to": "L6",  "distance_km": 1.7, "capacity": 6},
    {"id": "R16", "name": "Ghanta Ghar-Piplan Road",  "from": "L1",  "to": "L11", "distance_km": 2.3, "capacity": 8},
    {"id": "R17", "name": "Kalabagh Bypass",          "from": "L7",  "to": "L8",  "distance_km": 2.8, "capacity": 5},
    {"id": "R18", "name": "Sargodha Bypass",          "from": "L6",  "to": "L10", "distance_km": 2.8, "capacity": 5},
    {"id": "R19", "name": "Kachehri Link Road",       "from": "L1",  "to": "L7",  "distance_km": 2.7, "capacity": 6},
    {"id": "R20", "name": "Talagang Link Road",       "from": "L5",  "to": "L9",  "distance_km": 2.7, "capacity": 6},
]

NODE_IDS = [d["id"] for d in LOCATION_DATA]
SIGNAL_IDS = [d["id"] for d in LOCATION_DATA if d["kind"] == "signal"]
_LOCATION_BY_ID = {d["id"]: d for d in LOCATION_DATA}


class Location:
    """One city location (graph vertex) with map coordinates."""

    def __init__(self, data):
        self.id = data["id"]
        self.name = data["name"]
        self.short = data["short"]
        self.x = data["x"]
        self.y = data["y"]
        self.kind = data["kind"]

    def xy(self):
        return (self.x, self.y)


def build_locations():
    """Return a fresh dict: location ID -> Location."""
    return {d["id"]: Location(d) for d in LOCATION_DATA}


def build_graph():
    """Return a fresh Graph built from ROAD_DATA (never reuse Road objects)."""
    graph = Graph()
    for data in LOCATION_DATA:
        graph.add_node(data["id"])
    for data in ROAD_DATA:
        a = _LOCATION_BY_ID[data["from"]]
        b = _LOCATION_BY_ID[data["to"]]
        length_px = math.hypot(b["x"] - a["x"], b["y"] - a["y"])
        road = Road(data["id"], data["name"], data["from"], data["to"],
                    data["distance_km"], data["capacity"], length_px=length_px)
        graph.add_road(road)
    return graph
