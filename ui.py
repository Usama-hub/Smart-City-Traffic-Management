"""Pygame GUI for the Smart City Traffic Management and Emergency Route System.

Layout (1440 x 900):
    * LEFT  (0..980, 0..780)    live city map with moving vehicles, signals, route highlights
    * RIGHT (980..1440, 0..780) dashboard cards + tabbed panels
                                (Monitor, Route, Emergency, Roads, Events)
    * BOTTOM (0..1440, 780..900) simulation controls, status and "View traffic history"

The GUI only reads simulation state and calls public Simulation methods; all
simulation rules live in simulation.py / traffic_signals.py / routing.py.
"""

import math

import pygame

import map_data
from graph import LOW_DENSITY
from routing import DISTANCE_MODE, TIME_MODE
from simulation import (
    Simulation, format_clock, READY, RUNNING, PAUSED, SPEEDS,
    MAX_ACTIVE_VEHICLES, EVENT_HISTORY_LIMIT,
)
from traffic_signals import (
    GREEN, YELLOW, RED, EM_GREEN, EM_YELLOW, NS_YELLOW, EW_YELLOW, ALL_RED,
)
from vehicles import EMERGENCY_TYPES, VEHICLE_SPECS

WIDTH = 1440
HEIGHT = 900
MAP_W = 980
MAP_H = 780
PANEL_X = 980
BAR_Y = 780
ROAD_ROWS = 8

WINDOW_TITLE = "Mianwali Smart Traffic - Traffic Management & Emergency Route System"

# --- Colour palette ---
MAP_C = (13, 22, 40)
PANEL_C = (11, 19, 34)
CARD_C = (20, 32, 54)
CARD_HOVER_C = (30, 46, 76)
BORDER_C = (38, 54, 82)
TEXT_C = (232, 238, 248)
MUTED_C = (138, 156, 184)
SOFT_C = (125, 160, 196)
ACCENT_C = (56, 189, 248)
GREEN_C = (34, 197, 94)
YELLOW_C = (250, 204, 21)
RED_C = (239, 68, 68)
GRAY_C = (100, 116, 139)
CYAN_C = (125, 211, 252)
PINK_C = (244, 114, 182)
PINK_BG_C = (80, 20, 55)
ROAD_CASING = (4, 10, 22)
BAR_C = (6, 12, 24)

TABS = ("Monitor", "Route", "Emergency", "Roads", "Events")

DEFAULT_ROUTE_FROM = "L2"
DEFAULT_ROUTE_TO = "L6"
DEFAULT_EM_FROM = "L3"
DEFAULT_EM_TO = "L6"

BUTTON_STYLES = {
    "default": {"bg": CARD_C, "hover": CARD_HOVER_C, "border": BORDER_C, "text": TEXT_C},
    "ghost": {"bg": CARD_C, "hover": (26, 44, 72), "border": ACCENT_C, "text": (186, 230, 253)},
    "primary": {"bg": (21, 128, 61), "hover": (28, 152, 74), "border": GREEN_C, "text": (240, 253, 244)},
    "accent": {"bg": (8, 84, 120), "hover": (12, 104, 148), "border": ACCENT_C, "text": (240, 249, 255)},
    "amber": {"bg": (120, 73, 10), "hover": (146, 90, 16), "border": YELLOW_C, "text": (254, 249, 195)},
    "warn": {"bg": (127, 29, 29), "hover": (153, 40, 40), "border": RED_C, "text": (254, 226, 226)},
    "pink": {"bg": (157, 23, 77), "hover": (184, 32, 94), "border": PINK_C, "text": (253, 242, 248)},
    "active": {"bg": (14, 116, 144), "hover": (16, 130, 160), "border": CYAN_C, "text": (240, 249, 255)},
}
DISABLED_STYLE = {"bg": (17, 25, 40), "hover": (17, 25, 40), "border": (30, 41, 59), "text": (90, 104, 128)}

EVENT_COLORS = {
    "info": (ACCENT_C, (224, 242, 254)),
    "arrival": ((148, 163, 184), (203, 213, 225)),
    "road": (YELLOW_C, (254, 240, 138)),
    "road_open": ((74, 222, 128), (187, 247, 208)),
    "road_close": ((248, 113, 113), (254, 202, 202)),
    "reroute": ((251, 146, 60), (254, 215, 170)),
    "alert": (RED_C, (254, 202, 202)),
    "emergency": (PINK_C, (252, 231, 243)),
}

MESSAGE_COLORS = {
    "info": (186, 230, 253),
    "success": (134, 239, 172),
    "warning": (253, 186, 186),
}


# ----------------------------------------------------------------------
# Small drawing / text helpers
# ----------------------------------------------------------------------
def draw_text(surface, text, font, color, x, y, anchor="topleft"):
    image = font.render(text, True, color)
    rect = image.get_rect(**{anchor: (int(x), int(y))})
    surface.blit(image, rect)
    return rect


def fit_text(text, font, max_width):
    """Shorten text with '...' so it fits in max_width pixels."""
    if font.size(text)[0] <= max_width:
        return text
    cut = text
    while cut and font.size(cut + "...")[0] > max_width:
        cut = cut[:-1]
    return cut.rstrip() + "..."


def wrap_text(text, font, max_width):
    """Split text into lines that fit in max_width pixels."""
    words = text.split()
    lines = []
    current = ""
    for word in words:
        trial = (current + " " + word).strip()
        if not current or font.size(trial)[0] <= max_width:
            current = trial
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def wrap_fit(text, font, max_width, max_lines):
    """Wrap text and keep at most max_lines lines (last line gets '...')."""
    lines = wrap_text(text, font, max_width)
    if len(lines) <= max_lines:
        return lines
    kept = lines[:max_lines]
    last = kept[-1]
    while last and font.size(last + "...")[0] > max_width:
        last = last[:-1]
    kept[-1] = last.rstrip() + "..."
    return kept


def draw_card(surface, rect, bg=CARD_C, border=BORDER_C, radius=8, width=1):
    rect = pygame.Rect(rect)
    pygame.draw.rect(surface, bg, rect, border_radius=radius)
    if border is not None:
        pygame.draw.rect(surface, border, rect, width=width, border_radius=radius)
    return rect


def draw_pill(surface, text, font, color, pos, anchor="center", bg=(10, 18, 34),
              border=None, pad_x=5, pad_y=2):
    width = font.size(text)[0] + pad_x * 2
    height = font.size(text)[1] + pad_y * 2
    rect = pygame.Rect(0, 0, width, height)
    setattr(rect, anchor, (int(pos[0]), int(pos[1])))
    pygame.draw.rect(surface, bg, rect, border_radius=4)
    if border is not None:
        pygame.draw.rect(surface, border, rect, width=1, border_radius=4)
    draw_text(surface, text, font, color, rect.centerx, rect.centery, "center")
    return rect


def dist_point_segment(px, py, ax, ay, bx, by):
    dx = bx - ax
    dy = by - ay
    length_sq = dx * dx + dy * dy
    if length_sq == 0:
        return math.hypot(px - ax, py - ay)
    t = ((px - ax) * dx + (py - ay) * dy) / float(length_sq)
    t = max(0.0, min(1.0, t))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def light_color(state):
    if state == GREEN:
        return GREEN_C
    if state == YELLOW:
        return YELLOW_C
    return RED_C


def level_color(level):
    if level == "Low":
        return GREEN_C
    if level == "Medium":
        return YELLOW_C
    if level == "High":
        return RED_C
    return GRAY_C


def road_color(road):
    if not road.is_open():
        return GRAY_C
    return level_color(road.congestion_level())


def vehicle_corners(px, py, ux, uy, half_len, half_wid):
    perp_x, perp_y = -uy, ux
    fx, fy = px + ux * half_len, py + uy * half_len
    rx, ry = px - ux * half_len, py - uy * half_len
    return [
        (fx + perp_x * half_wid, fy + perp_y * half_wid),
        (fx - perp_x * half_wid, fy - perp_y * half_wid),
        (rx - perp_x * half_wid, ry - perp_y * half_wid),
        (rx + perp_x * half_wid, ry + perp_y * half_wid),
    ]


class Button:
    """Clickable rectangle registered while drawing a frame."""

    def __init__(self, rect, label, action, payload=None, style="default",
                 enabled=True, font_size=13, dot=None):
        self.rect = pygame.Rect(rect)
        self.label = label
        self.action = action
        self.payload = payload
        self.style = style
        self.enabled = enabled
        self.font_size = font_size
        self.dot = dot


# ----------------------------------------------------------------------
# Application
# ----------------------------------------------------------------------
class App:
    """Pygame application: simulation + map + control panels."""

    def __init__(self, sim=None, screen=None):
        pygame.font.init()
        self.sim = sim if sim is not None else Simulation()
        if screen is None:
            pygame.display.init()
            screen = pygame.display.set_mode((WIDTH, HEIGHT))
            pygame.display.set_caption(WINDOW_TITLE)
        self.screen = screen
        self.buttons = []
        self.mouse_pos = (0, 0)
        self.running = True
        self._fonts = {}
        self.map_bg = self._build_map_bg()
        self.glow = pygame.Surface((MAP_W, MAP_H), pygame.SRCALPHA)
        self._reset_view_state()

    # ------------------------------------------------------------------
    # State helpers
    # ------------------------------------------------------------------
    def _reset_view_state(self):
        self.tab = "Monitor"
        self.selected_signal = None
        self.events_scroll = 0
        self.road_scroll = 0
        self.route_from = DEFAULT_ROUTE_FROM
        self.route_to = DEFAULT_ROUTE_TO
        self.route_mode = DISTANCE_MODE
        self.em_type = "Ambulance"
        self.em_from = DEFAULT_EM_FROM
        self.em_to = DEFAULT_EM_TO
        self.message = "Simulation ready. Press START (or SPACE) to begin."
        self.message_kind = "info"
        self.em_message = ""
        self.em_message_kind = "info"
        self.road_message = ""
        self.road_message_kind = "info"

    def set_message(self, text, kind="info"):
        self.message = text
        self.message_kind = kind

    def font(self, size, bold=False):
        key = (size, bold)
        if key not in self._fonts:
            self._fonts[key] = pygame.font.SysFont("segoeui,arial,dejavusans", size, bold=bold)
        return self._fonts[key]

    def _build_map_bg(self):
        surface = pygame.Surface((MAP_W, MAP_H))
        surface.fill(MAP_C)
        for x in range(20, MAP_W, 40):
            for y in range(20, MAP_H, 40):
                pygame.draw.circle(surface, (21, 34, 58), (x, y), 1)
        return surface

    @staticmethod
    def _cycle(current, options, step):
        index = options.index(current) if current in options else 0
        return options[(index + step) % len(options)]

    def _ensure_road_visible(self):
        ids = [r.road_id for r in self.sim.graph.all_roads()]
        if self.sim.selected_road_id in ids:
            index = ids.index(self.sim.selected_road_id)
            if index < self.road_scroll:
                self.road_scroll = index
            elif index >= self.road_scroll + ROAD_ROWS:
                self.road_scroll = index - ROAD_ROWS + 1
        self.road_scroll = max(0, min(self.road_scroll, max(0, len(ids) - ROAD_ROWS)))

    # ------------------------------------------------------------------
    # Event handling
    # ------------------------------------------------------------------
    def handle_event(self, event):
        if event.type == pygame.QUIT:
            self.running = False
        elif event.type == pygame.KEYDOWN:
            self.on_key(event.key)
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self.on_click(event.pos)
        elif event.type == pygame.MOUSEWHEEL:
            self.on_wheel(event.y)

    def on_key(self, key):
        sim = self.sim
        if key == pygame.K_SPACE:
            if sim.state == READY:
                self.do_action("start")
            elif sim.state == RUNNING:
                self.do_action("pause")
            else:
                self.do_action("resume")
        elif key == pygame.K_r:
            self.do_action("reset")
        elif key in (pygame.K_1, pygame.K_KP1):
            self.do_action("speed", 1)
        elif key in (pygame.K_2, pygame.K_KP2):
            self.do_action("speed", 2)
        elif key in (pygame.K_3, pygame.K_KP3):
            self.do_action("speed", 5)
        elif key == pygame.K_TAB:
            self.do_action("tab", TABS[(TABS.index(self.tab) + 1) % len(TABS)])
        elif key == pygame.K_h:
            self.do_action("view_history")
        elif key == pygame.K_ESCAPE:
            self.running = False

    def on_wheel(self, amount):
        mx, my = self.mouse_pos
        if mx < PANEL_X or amount == 0:
            return
        if my < 254:
            return
        if self.tab == "Events":
            count = self.sim.events.size()
            self.events_scroll = max(0, min(max(0, count - 1), self.events_scroll - int(amount)))
        elif self.tab == "Roads" and my >= 578:
            total = self.sim.graph.road_count()
            self.road_scroll = max(0, min(max(0, total - ROAD_ROWS), self.road_scroll - int(amount)))

    def on_click(self, pos):
        for button in reversed(self.buttons):
            if button.rect.collidepoint(pos):
                if button.enabled:
                    self.do_action(button.action, button.payload)
                    return True
                return False
        if 0 <= pos[0] < MAP_W and 0 <= pos[1] < MAP_H:
            return self._on_map_click(pos)
        return False

    def _on_map_click(self, pos):
        sim = self.sim
        mx, my = pos
        for nid, inter in sim.intersections.items():
            on_circle = (mx - inter.x) ** 2 + (my - inter.y) ** 2 <= 18 * 18
            on_badge = pygame.Rect(inter.x - 58, inter.y - 46, 116, 22).collidepoint(pos)
            if on_circle or on_badge:
                self.selected_signal = nid
                self.tab = "Monitor"
                self.set_message(f"Signal selected: {inter.name}. See Signal Inspector on the map.", "info")
                return True
        best = None
        best_dist = 9.0
        for road in sim.graph.all_roads():
            a = sim.locations[road.u]
            b = sim.locations[road.v]
            dist = dist_point_segment(mx, my, a.x, a.y, b.x, b.y)
            if dist < best_dist:
                best_dist = dist
                best = road
        if best is not None:
            sim.select_road(best.road_id)
            self._ensure_road_visible()
            self.tab = "Roads"
            self.set_message(f"Road selected: {best.road_id} - {best.name}.", "info")
            return True
        return False

    # ------------------------------------------------------------------
    # Actions (every button / shortcut ends up here)
    # ------------------------------------------------------------------
    def do_action(self, action, payload=None):
        sim = self.sim
        if action == "start":
            if sim.start():
                self.set_message("Simulation started.", "success")
            else:
                self.set_message(f"Cannot start: simulation is already {sim.state}. Use PAUSE, RESUME or RESET.", "info")
        elif action == "pause":
            if sim.pause():
                self.set_message("Simulation paused - signals, vehicles and clock are frozen.", "info")
            else:
                self.set_message(f"Cannot pause: simulation is {sim.state}.", "info")
        elif action == "resume":
            if sim.resume():
                self.set_message("Simulation resumed.", "success")
            else:
                self.set_message(f"Cannot resume: simulation is {sim.state}.", "info")
        elif action == "reset":
            sim.reset()
            self._reset_view_state()
            self.set_message("Simulation reset to initial state (time 0, all roads open).", "info")
        elif action == "speed":
            try:
                value = int(payload)
            except (TypeError, ValueError):
                value = -1
            if sim.set_speed(value):
                self.set_message(f"Simulation speed set to {value}x (same simulation clock).", "info")
            else:
                self.set_message(f"Invalid speed: {payload}. Use 1x, 2x or 5x.", "warning")
        elif action == "tab":
            if payload in TABS:
                self.tab = payload
        elif action == "select_signal":
            if payload in sim.intersections:
                self.selected_signal = payload
                self.tab = "Monitor"
                self.set_message(f"Signal selected: {sim.intersections[payload].name}.", "info")
        elif action in ("route_from_prev", "route_from_next"):
            step = -1 if action.endswith("prev") else 1
            self.route_from = self._cycle(self.route_from, map_data.NODE_IDS, step)
            self.set_message(f"Route start: {sim.names[self.route_from]}. Press CALCULATE ROUTE.", "info")
        elif action in ("route_to_prev", "route_to_next"):
            step = -1 if action.endswith("prev") else 1
            self.route_to = self._cycle(self.route_to, map_data.NODE_IDS, step)
            self.set_message(f"Route destination: {sim.names[self.route_to]}. Press CALCULATE ROUTE.", "info")
        elif action == "route_mode":
            self.route_mode = TIME_MODE if self.route_mode == DISTANCE_MODE else DISTANCE_MODE
            label = "Fastest Time" if self.route_mode == TIME_MODE else "Shortest Distance"
            self.set_message(f"Routing mode: {label}. Press CALCULATE ROUTE.", "info")
        elif action == "calc_route":
            result = sim.plan_route(self.route_from, self.route_to, self.route_mode)
            self.tab = "Route"
            if result.found:
                what = "Fastest route" if self.route_mode == TIME_MODE else "Shortest route"
                self.set_message(
                    f"{what}: {result.total_distance_km:.1f} km, est. {result.total_time_min:.1f} min, "
                    f"{len(result.roads)} road(s) - highlighted in cyan on the map.", "success")
            else:
                self.set_message(result.message, "warning")
        elif action == "em_type":
            if payload in EMERGENCY_TYPES:
                self.em_type = payload
                self.set_message(f"Emergency vehicle type: {payload}.", "info")
        elif action in ("em_from_prev", "em_from_next"):
            step = -1 if action.endswith("prev") else 1
            self.em_from = self._cycle(self.em_from, map_data.NODE_IDS, step)
            self.set_message(f"Emergency start: {sim.names[self.em_from]}.", "info")
        elif action in ("em_to_prev", "em_to_next"):
            step = -1 if action.endswith("prev") else 1
            self.em_to = self._cycle(self.em_to, map_data.NODE_IDS, step)
            self.set_message(f"Emergency destination: {sim.names[self.em_to]}.", "info")
        elif action == "dispatch_emergency":
            result = sim.dispatch_emergency(self.em_type, self.em_from, self.em_to)
            self.em_message = result["message"]
            self.em_message_kind = "success" if result["ok"] else "warning"
            prefix = "Emergency dispatched: " if result["ok"] else "Dispatch failed: "
            self.set_message(prefix + result["message"], self.em_message_kind)
            self.tab = "Emergency"
        elif action == "select_next_road":
            rid = sim.select_next_road()
            self._ensure_road_visible()
            self.set_message(f"Selected road {rid} - {sim.graph.get_road(rid).name}.", "info")
        elif action == "select_road":
            if sim.select_road(payload):
                self._ensure_road_visible()
                self.set_message(f"Selected road {payload} - {sim.graph.get_road(payload).name}.", "info")
        elif action in ("close_road", "reopen_road", "update_density", "update_time", "reset_road"):
            self._run_road_action(action)
        elif action == "view_history":
            self.tab = "Events"
            self.events_scroll = 0
            self.set_message(f"Traffic history: {sim.events.size()} stored event(s), newest first.", "info")
        elif action == "events_newer":
            self.events_scroll = max(0, self.events_scroll - 1)
        elif action == "events_older":
            count = sim.events.size()
            self.events_scroll = min(max(0, count - 1), self.events_scroll + 1)
        elif action == "roads_up":
            self.road_scroll = max(0, self.road_scroll - 1)
        elif action == "roads_down":
            total = sim.graph.road_count()
            self.road_scroll = min(max(0, total - ROAD_ROWS), self.road_scroll + 1)

    def _run_road_action(self, action):
        sim = self.sim
        rid = sim.selected_road_id
        if action == "close_road":
            ok, fail = sim.close_road(rid), f"Road {rid} is already closed (or does not exist)."
        elif action == "reopen_road":
            ok, fail = sim.reopen_road(rid), f"Road {rid} is already open."
        elif action == "update_density":
            ok, fail = sim.update_density(rid), "Road not found."
        elif action == "update_time":
            ok, fail = sim.update_travel_time(rid), "Road not found."
        else:
            ok, fail = sim.reset_road(rid), "Road not found."
        if ok:
            text = sim.events.peek()["text"] if not sim.events.is_empty() else f"Road {rid} updated."
            kind = "warning" if "WARNING" in text else "info"
            self.road_message, self.road_message_kind = text, kind
            self.set_message(text, kind)
        else:
            self.road_message, self.road_message_kind = fail, "warning"
            self.set_message(fail, "warning")

    # ------------------------------------------------------------------
    # Main loop
    # ------------------------------------------------------------------
    def run(self):
        clock = pygame.time.Clock()
        while self.running:
            dt = clock.tick(60) / 1000.0
            for event in pygame.event.get():
                self.handle_event(event)
            self.sim.update(dt)
            self.draw()
            pygame.display.flip()
        pygame.quit()

    def draw(self):
        self.buttons = []
        try:
            self.mouse_pos = pygame.mouse.get_pos()
        except Exception:
            self.mouse_pos = (0, 0)
        self.screen.fill(PANEL_C)
        self.draw_map()
        self.draw_right_panel()
        self.draw_bottom_bar()

    def _add_button(self, rect, label, action, payload=None, style="default",
                    enabled=True, font_size=13, dot=None):
        button = Button(rect, label, action, payload, style, enabled, font_size, dot)
        self.buttons.append(button)
        if style != "invisible":
            self._draw_button(button)
        return button

    def _draw_button(self, button):
        rect = button.rect
        if button.enabled:
            style = BUTTON_STYLES.get(button.style, BUTTON_STYLES["default"])
        else:
            style = DISABLED_STYLE
        hovered = button.enabled and rect.collidepoint(self.mouse_pos)
        bg = style["hover"] if hovered else style["bg"]
        radius = min(8, rect.h // 2)
        pygame.draw.rect(self.screen, bg, rect, border_radius=radius)
        pygame.draw.rect(self.screen, style["border"], rect, width=1, border_radius=radius)
        font = self.font(button.font_size, True)
        text_w = font.size(button.label)[0]
        dot_w = 13 if button.dot else 0
        start = rect.centerx - (text_w + dot_w) // 2
        if button.dot:
            pygame.draw.circle(self.screen, button.dot, (start + 4, rect.centery), 4)
        draw_text(self.screen, button.label, font, style["text"], start + dot_w, rect.centery, "midleft")

    # ------------------------------------------------------------------
    # LEFT: map
    # ------------------------------------------------------------------
    def draw_map(self):
        sim = self.sim
        surf = self.screen
        surf.blit(self.map_bg, (0, 0))

        # Route highlights are drawn on a translucent layer beneath the roads
        # so they appear as a coloured glow around the road line.
        self.glow.fill((0, 0, 0, 0))
        planned = sim.planned
        if planned is not None and planned.found and len(planned.path) >= 2:
            points = [sim.locations[n].xy() for n in planned.path]
            pygame.draw.lines(self.glow, (56, 189, 248, 70), False, points, 28)
            pygame.draw.lines(self.glow, (56, 189, 248, 160), False, points, 20)
        for item in sim.active_emergencies():
            points = sim.emergency_route_points(item["vehicle"])
            if len(points) >= 2:
                pygame.draw.lines(self.glow, (244, 114, 182, 80), False, points, 28)
                pygame.draw.lines(self.glow, (244, 114, 182, 180), False, points, 20)
        surf.blit(self.glow, (0, 0))

        roads = sim.graph.all_roads()
        for road in roads:
            if road.road_id != sim.selected_road_id:
                self._draw_road(road, selected=False)
        for road in roads:
            if road.road_id == sim.selected_road_id:
                self._draw_road(road, selected=True)
        for road in roads:
            self._draw_road_label(road, road.road_id == sim.selected_road_id)

        self._draw_vehicles()
        self._draw_nodes()
        self._draw_map_overlays()

    def _draw_road(self, road, selected):
        a = self.sim.locations[road.u]
        b = self.sim.locations[road.v]
        p1, p2 = (a.x, a.y), (b.x, b.y)
        if selected:
            pygame.draw.line(self.screen, ACCENT_C, p1, p2, 22)
        pygame.draw.line(self.screen, ROAD_CASING, p1, p2, 16)
        pygame.draw.line(self.screen, road_color(road), p1, p2, 9)

    def _draw_road_label(self, road, selected):
        a = self.sim.locations[road.u]
        b = self.sim.locations[road.v]
        dx, dy = b.x - a.x, b.y - a.y
        mx, my = (a.x + b.x) / 2.0, (a.y + b.y) / 2.0
        if abs(dx) >= abs(dy):
            cx, cy = mx, my - 16
        else:
            cx, cy = mx + 26, my
        font = self.font(10, True)
        if selected:
            draw_pill(self.screen, f"{road.road_id} {road.name}", font, (224, 242, 254), (cx, cy),
                      bg=(12, 40, 64), border=ACCENT_C)
        else:
            draw_pill(self.screen, road.road_id, font, (148, 163, 184), (cx, cy))

    def _draw_vehicles(self):
        vehicles = [v for v in self.sim.vehicles.to_list() if v.state != "Arrived"]
        vehicles.sort(key=lambda v: (v.is_emergency, v.id))
        for vehicle in vehicles:
            pos = self.sim.vehicle_position(vehicle)
            if pos is not None:
                self._draw_vehicle(vehicle, pos[0], pos[1], pos[2], pos[3])

    def _draw_vehicle(self, vehicle, px, py, ux, uy):
        surf = self.screen
        half_len = vehicle.length / 2.0
        half_wid = vehicle.width / 2.0
        if vehicle.is_emergency:
            halo = vehicle_corners(px, py, ux, uy, half_len + 2.0, half_wid + 2.0)
            pygame.draw.polygon(surf, PINK_C, halo)
        corners = vehicle_corners(px, py, ux, uy, half_len, half_wid)
        pygame.draw.polygon(surf, vehicle.color, corners)
        if vehicle.state == "Stranded":
            pygame.draw.polygon(surf, YELLOW_C, corners, 2)
        else:
            pygame.draw.polygon(surf, (8, 14, 28), corners, 1)

        if vehicle.state == "Waiting" and not vehicle.is_emergency:
            # brake light on the rear of stopped ordinary vehicles
            rx = px - ux * (half_len - 1.5)
            ry = py - uy * (half_len - 1.5)
            pygame.draw.circle(surf, (90, 20, 20), (int(rx), int(ry)), 3)
            pygame.draw.circle(surf, (255, 140, 140), (int(rx), int(ry)), 2)

        if vehicle.is_emergency:
            # flashing beacon on the roof / front of emergency vehicles
            blink_on = int(self.sim.sim_time * 8) % 2 == 0
            bx = px + ux * (half_len - 3.0)
            by = py + uy * (half_len - 3.0)
            pygame.draw.circle(surf, (255, 255, 255) if blink_on else RED_C, (int(bx), int(by)), 2)
            if vehicle.state == "Stranded":
                draw_pill(surf, f"{vehicle.id} NO ROUTE", self.font(10, True), YELLOW_C,
                          (px, py - 15), bg=(70, 50, 10), border=YELLOW_C)
            else:
                draw_pill(surf, vehicle.id, self.font(10, True), (253, 242, 248),
                          (px, py - 15), bg=PINK_BG_C, border=PINK_C)
        elif vehicle.state == "Stranded":
            draw_text(surf, "!", self.font(12, True), YELLOW_C, px, py - 14, "center")

    def _draw_nodes(self):
        surf = self.screen
        sim = self.sim
        f10b = self.font(10, True)
        f11b = self.font(11, True)

        # Signal badges above signal-controlled intersections
        for nid, inter in sim.intersections.items():
            loc = sim.locations[nid]
            x, y = loc.x, loc.y
            sig = inter.signal
            lights = sig.lights()
            priority = sig.emergency_vehicle is not None or not sig.requests.is_empty()
            selected = self.selected_signal == nid
            border = PINK_C if priority else (ACCENT_C if selected else (51, 65, 85))
            width = 2 if (priority or selected) else 1
            rect = pygame.Rect(x - 58, y - 46, 116, 22)
            pygame.draw.rect(surf, (8, 14, 28), rect, border_radius=6)
            pygame.draw.rect(surf, border, rect, width=width, border_radius=6)
            cy = y - 35
            pygame.draw.circle(surf, light_color(lights["NS"]), (x - 42, cy), 4)
            draw_text(surf, "NS", f10b, (203, 213, 225), x - 35, cy, "midleft")
            pygame.draw.circle(surf, light_color(lights["EW"]), (x + 2, cy), 4)
            draw_text(surf, "EW", f10b, (203, 213, 225), x + 9, cy, "midleft")
            yellow_phase = sig.phase in (NS_YELLOW, EW_YELLOW, EM_YELLOW, ALL_RED)
            draw_text(surf, f"{sig.countdown()}s", f11b, YELLOW_C if yellow_phase else (226, 232, 240),
                      x + 54, cy, "midright")

        # Node markers and name labels
        for loc in sim.locations.values():
            x, y = loc.x, loc.y
            if loc.kind == "signal":
                pygame.draw.circle(surf, (15, 25, 44), (x, y), 11)
                pygame.draw.circle(surf, (100, 116, 139), (x, y), 11, 2)
                inner = ACCENT_C if self.selected_signal == loc.id else (51, 65, 85)
                pygame.draw.circle(surf, inner, (x, y), 4)
                label_color, label_font, label = TEXT_C, f11b, loc.short
            elif loc.kind == "hospital":
                pygame.draw.circle(surf, (30, 41, 59), (x, y), 11)
                pygame.draw.circle(surf, RED_C, (x, y), 11, 2)
                pygame.draw.rect(surf, RED_C, (x - 5, y - 1.5, 10, 3))
                pygame.draw.rect(surf, RED_C, (x - 1.5, y - 5, 3, 10))
                label_color, label_font, label = (252, 165, 165), f11b, loc.short
            elif loc.kind == "landmark":
                diamond = [(x, y - 10), (x + 10, y), (x, y + 10), (x - 10, y)]
                pygame.draw.polygon(surf, (30, 41, 59), diamond)
                pygame.draw.polygon(surf, (148, 163, 184), diamond, 2)
                pygame.draw.circle(surf, (226, 232, 240), (x, y), 3)
                label_color, label_font, label = (203, 213, 225), self.font(11), loc.short
            else:
                pygame.draw.circle(surf, (15, 25, 44), (x, y), 9)
                pygame.draw.circle(surf, (100, 116, 139), (x, y), 9, 2)
                pygame.draw.circle(surf, (148, 163, 184), (x, y), 2)
                label_color, label_font, label = (148, 163, 184), self.font(11), loc.short
            draw_pill(surf, label, label_font, label_color, (x, y + 23), bg=(10, 18, 34), pad_x=5, pad_y=1)

    def _draw_map_overlays(self):
        surf = self.screen
        sim = self.sim

        # Title block (top-left)
        draw_text(surf, "Mianwali Smart Traffic", self.font(20, True), TEXT_C, 14, 8)
        draw_text(surf, "Traffic Management & Emergency Route System", self.font(12), MUTED_C, 14, 35)
        draw_pill(surf, "SAMPLE MAP DATA - approximate, not verified", self.font(10), YELLOW_C,
                  (14, 60), anchor="topleft", bg=(38, 32, 8), border=(120, 100, 20))

        self._draw_selected_road_card()
        self._draw_legend()
        self._draw_inspector()
        self._draw_alert_banner()

    def _draw_selected_road_card(self):
        surf = self.screen
        sim = self.sim
        road = sim.graph.get_road(sim.selected_road_id)
        rect = draw_card(surf, (700, 8, 268, 102))
        if road is None:
            return
        x, y = rect.x + 12, rect.y
        f11b = self.font(11, True)
        draw_text(surf, "SELECTED ROAD", self.font(10, True), ACCENT_C, x, y + 6)
        status = "OPEN" if road.is_open() else "CLOSED"
        draw_text(surf, status, f11b, GREEN_C if road.is_open() else GRAY_C, rect.right - 12, y + 21, "topright")
        draw_text(surf, fit_text(f"{road.road_id}  {road.name}", self.font(13, True), 194),
                  self.font(13, True), TEXT_C, x, y + 19)
        a = sim.locations[road.u]
        b = sim.locations[road.v]
        draw_text(surf, fit_text(f"{a.short} -> {b.short}", self.font(11), rect.w - 24),
                  self.font(11), MUTED_C, x, y + 40)
        level = road.congestion_level()
        draw_text(surf, f"Density {road.density():.2f} ({level})", self.font(12, True), level_color(level), x, y + 59)
        draw_text(surf, f"{road.vehicles_on + road.background_load}/{road.capacity} veh", self.font(11), MUTED_C,
                  rect.right - 12, y + 61, "topright")
        draw_text(surf, f"{road.distance_km:.1f} km | est {road.estimated_time_min():.1f} min | factor x{road.time_factor:.2f}",
                  self.font(11), MUTED_C, x, y + 80)

    def _draw_legend(self):
        surf = self.screen
        rect = draw_card(surf, (14, 630, 268, 140))
        x, y = rect.x + 10, rect.y
        f10 = self.font(10)
        draw_text(surf, "LEGEND - ROAD CONGESTION", self.font(10, True), ACCENT_C, x, y + 7)
        road_items = [("Low < 0.40", GREEN_C), ("Medium 0.40-0.74", YELLOW_C),
                      ("High >= 0.75", RED_C), ("Closed road", GRAY_C)]
        for i, (label, color) in enumerate(road_items):
            col, row = i % 2, i // 2
            ix, iy = x + col * 128, y + 24 + row * 18
            pygame.draw.rect(surf, color, (ix, iy + 3, 18, 8), border_radius=2)
            draw_text(surf, label, f10, (203, 213, 225), ix + 24, iy + 1)
        draw_text(surf, "VEHICLES", self.font(10, True), MUTED_C, x, y + 62)
        names = ["Car", "Motorcycle", "Bus", "Truck", "Ambulance", "Fire Brigade", "Rescue Vehicle"]
        for i, name in enumerate(names):
            col, row = i // 4, i % 4
            ix, iy = x + col * 128, y + 78 + row * 16
            pygame.draw.rect(surf, VEHICLE_SPECS[name]["color"], (ix, iy + 3, 12, 7), border_radius=2)
            if name in EMERGENCY_TYPES:
                pygame.draw.rect(surf, PINK_C, (ix, iy + 3, 12, 7), width=1, border_radius=2)
            draw_text(surf, name, f10, (203, 213, 225), ix + 17, iy)

    def _draw_inspector(self):
        nid = self.selected_signal
        if nid is None or nid not in self.sim.intersections:
            return
        surf = self.screen
        inter = self.sim.intersections[nid]
        sig = inter.signal
        rect = draw_card(surf, (698, 632, 270, 142), border=ACCENT_C)
        x, y = rect.x + 12, rect.y
        f11 = self.font(11)
        draw_text(surf, "SIGNAL INSPECTOR", self.font(10, True), ACCENT_C, x, y + 6)
        draw_text(surf, fit_text(inter.name, self.font(13, True), rect.w - 24), self.font(13, True), TEXT_C, x, y + 19)
        phase = sig.phase
        if "GREEN" in phase:
            pcol = GREEN_C
        elif "YELLOW" in phase:
            pcol = YELLOW_C
        else:
            pcol = RED_C
        phase_txt = f"{sig.phase_label()}  -  next change in {sig.countdown()} s"
        draw_text(surf, fit_text(phase_txt, self.font(12, True), rect.w - 24), self.font(12, True), pcol, x, y + 39)
        lights = sig.lights()
        for i, axis in enumerate(("NS", "EW")):
            lx = x + i * 104
            pygame.draw.circle(surf, light_color(lights[axis]), (lx + 6, y + 67), 5)
            draw_text(surf, f"{axis} {lights[axis]}", f11, light_color(lights[axis]), lx + 17, y + 60)
        snap = inter.queue_snapshot()
        draw_text(surf, f"Queues  N:{snap['N']}  S:{snap['S']}  E:{snap['E']}  W:{snap['W']}",
                  f11, TEXT_C, x, y + 81)
        pending = 0 if sig.requests.is_empty() else sig.requests.size()
        extra = f"  |  Priority requests: {pending}" if pending or sig.emergency_vehicle else ""
        reason = f"Timing reason: {sig.reason}{extra}"
        lines = wrap_fit(reason, self.font(10), rect.w - 24, 2)
        for i, line in enumerate(lines):
            draw_text(surf, line, self.font(10), MUTED_C, x, y + 99 + i * 13)

    def _draw_alert_banner(self):
        sim = self.sim
        if sim.alert_timer <= 0.0 or not sim.alert_text:
            return
        surf = self.screen
        font = self.font(12)
        width = 404
        lines = wrap_fit(sim.alert_text, font, width - 26, 3)
        height = len(lines) * 16 + 14
        rect = pygame.Rect(0, 0, width, height)
        rect.midbottom = (488, 772)
        warning = sim.alert_kind == "warning"
        border = RED_C if warning else ACCENT_C
        pygame.draw.rect(surf, (11, 19, 34), rect, border_radius=8)
        pygame.draw.rect(surf, border, rect, width=2, border_radius=8)
        pygame.draw.rect(surf, border, (rect.x + 2, rect.y + 6, 4, rect.h - 12), border_radius=2)
        color = (254, 202, 202) if warning else (224, 242, 254)
        for i, line in enumerate(lines):
            draw_text(surf, line, font, color, rect.x + 14, rect.y + 7 + i * 16)
        # small remaining-time bar
        frac = max(0.0, min(1.0, sim.alert_timer / 5.0))
        pygame.draw.rect(surf, (30, 41, 59), (rect.x + 14, rect.bottom - 6, rect.w - 28, 2))
        pygame.draw.rect(surf, border, (rect.x + 14, rect.bottom - 6, int((rect.w - 28) * frac), 2))

    # ------------------------------------------------------------------
    # RIGHT: monitoring panel
    # ------------------------------------------------------------------
    def draw_right_panel(self):
        surf = self.screen
        pygame.draw.rect(surf, PANEL_C, (PANEL_X, 0, WIDTH - PANEL_X, MAP_H))
        pygame.draw.line(surf, BORDER_C, (PANEL_X, 0), (PANEL_X, MAP_H))
        self._draw_dashboard()
        for i, name in enumerate(TABS):
            self._add_button((990 + i * 89, 224, 84, 30), name, "tab", name,
                             style="active" if name == self.tab else "default", font_size=12)
        if self.tab == "Monitor":
            self._draw_monitor_tab()
        elif self.tab == "Route":
            self._draw_route_tab()
        elif self.tab == "Emergency":
            self._draw_emergency_tab()
        elif self.tab == "Roads":
            self._draw_roads_tab()
        else:
            self._draw_events_tab()

    def _draw_dashboard(self):
        surf = self.screen
        sim = self.sim
        st = sim.stats()
        draw_text(surf, "TRAFFIC MONITORING PANEL", self.font(14, True), TEXT_C, 990, 9)

        state_colors = {READY: ACCENT_C, RUNNING: GREEN_C, PAUSED: YELLOW_C}
        scol = state_colors.get(sim.state, ACCENT_C)
        pill = pygame.Rect(1324, 8, 104, 22)
        pygame.draw.rect(surf, CARD_C, pill, border_radius=11)
        pygame.draw.rect(surf, scol, pill, width=1, border_radius=11)
        pygame.draw.circle(surf, scol, (pill.x + 14, pill.centery), 4)
        draw_text(surf, f"{sim.state} {sim.speed}x", self.font(11, True), scol, pill.x + 24, pill.centery, "midleft")

        cards = [
            ("TOTAL VEHICLES", str(st["total"]), TEXT_C),
            ("MOVING", str(st["moving"]), (134, 239, 172)),
            ("WAITING", str(st["waiting"]), YELLOW_C),
            ("ACTIVE EMERGENCIES", str(st["emergencies"]), PINK_C if st["emergencies"] else MUTED_C),
            ("CONGESTED ROADS", f"{st['congested']}  ({st['congested_high']} high)",
             YELLOW_C if st["congested"] else TEXT_C),
            ("CLOSED ROADS", str(st["closed"]), (252, 165, 165) if st["closed"] else MUTED_C),
            ("SIMULATION TIME", format_clock(st["sim_time"]), CYAN_C),
            ("AVG WAITING TIME", f"{st['avg_wait']:.1f} s", TEXT_C),
            ("EMERGENCY ETA", format_clock(st["emergency_eta"]),
             PINK_C if st["emergency_eta"] is not None else MUTED_C),
            ("ARRIVED VEHICLES", str(st["arrived"]), (134, 239, 172)),
        ]
        for i, (label, value, color) in enumerate(cards):
            col, row = i % 2, i // 2
            x = 990 + col * 224
            y = 36 + row * 37
            draw_card(surf, (x, y, 216, 34), radius=6)
            draw_text(surf, label, self.font(10), MUTED_C, x + 9, y + 3)
            draw_text(surf, value, self.font(13, True), color, x + 9, y + 15)

    # --- Monitor tab ---
    def _draw_monitor_tab(self):
        surf = self.screen
        sim = self.sim
        st = sim.stats()
        x0, w = 988, 444
        f10b, f11, f11b, f12, f13b, f14b = (self.font(10, True), self.font(11), self.font(11, True),
                                           self.font(12), self.font(13, True), self.font(14, True))
        for i, nid in enumerate(map_data.SIGNAL_IDS):
            inter = sim.intersections[nid]
            sig = inter.signal
            y = 264 + i * 62
            selected = self.selected_signal == nid
            priority = sig.emergency_vehicle is not None or not sig.requests.is_empty()
            border = PINK_C if priority else (ACCENT_C if selected else BORDER_C)
            bg = (24, 40, 66) if selected else CARD_C
            pygame.draw.rect(surf, bg, (x0, y, w, 58), border_radius=8)
            pygame.draw.rect(surf, border, (x0, y, w, 58), width=2 if border != BORDER_C else 1, border_radius=8)

            draw_text(surf, fit_text(inter.name, f13b, 205), f13b, TEXT_C, x0 + 12, y + 6)
            lights = sig.lights()
            cy = y + 15
            pygame.draw.circle(surf, light_color(lights["NS"]), (x0 + 252, cy), 5)
            draw_text(surf, "NS", f11b, (226, 232, 240), x0 + 261, cy, "midleft")
            pygame.draw.circle(surf, light_color(lights["EW"]), (x0 + 302, cy), 5)
            draw_text(surf, "EW", f11b, (226, 232, 240), x0 + 311, cy, "midleft")
            yellow_phase = sig.phase in (NS_YELLOW, EW_YELLOW, EM_YELLOW, ALL_RED)
            draw_text(surf, f"{sig.countdown()}s", f14b, YELLOW_C if yellow_phase else (241, 245, 249),
                      x0 + w - 12, y + 5, "topright")

            snap = inter.queue_snapshot()
            qtext = f"Queues N:{snap['N']} S:{snap['S']} E:{snap['E']} W:{snap['W']} ({sum(snap.values())} waiting)"
            draw_text(surf, qtext, f12, MUTED_C, x0 + 12, y + 25)
            if priority:
                who = sig.emergency_vehicle or sig.requests.peek()["vehicle_id"]
                label = f"EMERGENCY GREEN: {who}" if sig.emergency_vehicle else f"PRIORITY REQUESTED: {who}"
                draw_text(surf, label, f10b, PINK_C, x0 + w - 12, y + 28, "topright")
            reason_col = PINK_C if sig.phase in (EM_GREEN, EM_YELLOW) else SOFT_C
            draw_text(surf, fit_text(sig.reason, f11, w - 24), f11, reason_col, x0 + 12, y + 42)
            self._add_button((x0, y, w, 58), "", "select_signal", nid, style="invisible")

        # Most congested roads
        draw_text(surf, "MOST CONGESTED ROADS (live density)", f11b, ACCENT_C, 990, 580)
        for i, road in enumerate(sim.most_congested(3)):
            y = 598 + i * 24
            density = road.density()
            level = road.congestion_level()
            color = level_color(level)
            draw_text(surf, f"#{i + 1}", f11b, ACCENT_C, 992, y + 3)
            draw_text(surf, fit_text(f"{road.road_id} {road.name}", f11, 184), f11, TEXT_C, 1022, y + 3)
            bar = pygame.Rect(1212, y + 8, 90, 6)
            pygame.draw.rect(surf, (30, 41, 59), bar, border_radius=3)
            fill_w = int(90 * max(0.0, min(1.0, density)))
            if fill_w > 0:
                pygame.draw.rect(surf, color, (bar.x, bar.y, fill_w, 6), border_radius=3)
            draw_text(surf, f"{density:.2f} {level}", f11b, color, 1310, y + 3)

        # Footer information
        draw_text(surf, f"Vehicles arrived: {st['arrived']}   |   Avg wait {st['avg_wait']:.1f} s   |   Speed {sim.speed}x",
                  self.font(12, True), TEXT_C, 990, 678)
        draw_text(surf, "Adaptive green at green start: 0-3 waiting -> 15 s, 4-8 -> 25 s, 9+ -> 40 s.",
                  f11, MUTED_C, 990, 698)
        draw_text(surf, "Yellow 3 s and all-red 2 s are fixed; NS and EW strictly alternate.",
                  f11, MUTED_C, 990, 714)
        draw_text(surf, "Click a signal card or a map signal for the Signal Inspector.",
                  f11, SOFT_C, 990, 730)

    def _selector(self, y, label, value, prev_action, next_action):
        surf = self.screen
        draw_text(surf, label, self.font(11, True), ACCENT_C, 990, y + 18, "midleft")
        self._add_button((1048, y, 34, 36), "<", prev_action, None, style="default", font_size=15)
        rect = draw_card(surf, (1088, y, 300, 36))
        draw_text(surf, fit_text(value, self.font(13, True), 284), self.font(13, True), TEXT_C,
                  rect.centerx, rect.centery, "center")
        self._add_button((1394, y, 34, 36), ">", next_action, None, style="default", font_size=15)

    # --- Route tab ---
    def _draw_route_tab(self):
        surf = self.screen
        sim = self.sim
        f10b, f10, f11, f11b, f12, f13b = (self.font(10, True), self.font(10), self.font(11), self.font(11, True),
                                           self.font(12), self.font(13, True))
        draw_text(surf, "ROUTE PLANNER", self.font(14, True), ACCENT_C, 990, 262)
        draw_text(surf, "Dijkstra + binary min-heap", f11, MUTED_C, 1432, 266, "topright")

        self._selector(288, "FROM", sim.names[self.route_from], "route_from_prev", "route_from_next")
        self._selector(330, "TO", sim.names[self.route_to], "route_to_prev", "route_to_next")
        self._add_button((988, 382, 219, 36), "Shortest Distance", "route_mode", None,
                         style="active" if self.route_mode == DISTANCE_MODE else "default", font_size=12)
        self._add_button((1213, 382, 219, 36), "Fastest Time", "route_mode", None,
                         style="active" if self.route_mode == TIME_MODE else "default", font_size=12)
        self._add_button((988, 426, 444, 42), "CALCULATE ROUTE", "calc_route", None, style="primary", font_size=14)

        rect = draw_card(surf, (988, 478, 444, 290))
        res = sim.planned
        x = rect.x + 14
        inner = rect.w - 28
        if res is None:
            draw_text(surf, "No route calculated yet", f13b, TEXT_C, x, rect.y + 14)
            y = rect.y + 40
            for line in wrap_text("Choose FROM and TO locations, pick a routing mode, then press CALCULATE ROUTE. "
                                  "The selected route is highlighted in cyan on the map.", f12, inner):
                draw_text(surf, line, f12, MUTED_C, x, y)
                y += 17
            y += 8
            notes = [
                "Shortest Distance minimises total road distance (km).",
                "Fastest Time minimises estimated travel time (minutes) using live density and road-work factors.",
                "Closed roads are never used. The route refreshes automatically when road conditions change.",
            ]
            for note in notes:
                for line in wrap_text(note, f11, inner):
                    draw_text(surf, line, f11, SOFT_C, x, y)
                    y += 15
                y += 6
            return

        mode_label = "Fastest Time" if res.mode == TIME_MODE else "Shortest Distance"
        if res.found:
            draw_text(surf, "ROUTE FOUND", f13b, GREEN_C, x, rect.y + 12)
        else:
            draw_text(surf, "NO ROUTE", f13b, RED_C, x, rect.y + 12)
        draw_text(surf, f"Mode: {mode_label}", f11, MUTED_C, rect.right - 14, rect.y + 15, "topright")
        y = rect.y + 38
        if not res.found:
            for line in wrap_text(res.message, f12, inner):
                draw_text(surf, line, f12, (253, 186, 186), x, y)
                y += 17
        else:
            draw_text(surf, f"{res.total_distance_km:.1f} km   |   ~{res.total_time_min:.1f} min   |   "
                            f"{len(res.roads)} road(s)", f13b, TEXT_C, x, y)
            y += 24
            draw_text(surf, "PATH", f10b, ACCENT_C, x, y)
            y += 15
            path_text = " -> ".join(sim.names.get(n, n) for n in res.path)
            for line in wrap_text(path_text, f12, inner):
                draw_text(surf, line, f12, (224, 242, 254), x, y)
                y += 16
            y += 4
            draw_text(surf, "ROADS ON THIS ROUTE", f10b, ACCENT_C, x, y)
            y += 15
            footer_y = rect.bottom - 24
            rows_left = max(0, (footer_y - y - 4) // 17)
            roads = res.roads
            if len(roads) <= rows_left:
                shown = roads
            else:
                shown = roads[:max(0, rows_left - 1)]
            for road in shown:
                line = (f"{road.road_id}  {road.name} - {road.distance_km:.1f} km, "
                        f"~{road.estimated_time_min():.1f} min, density {road.density():.2f} ({road.congestion_level()})")
                draw_text(surf, fit_text(line, f11, inner), f11, (203, 213, 225), x, y)
                y += 17
            if len(shown) < len(roads):
                draw_text(surf, f"+{len(roads) - len(shown)} more road(s) not shown", f11, MUTED_C, x, y)
        draw_text(surf, "Auto-refreshes when roads close, reopen or change density / travel time.",
                  f10, MUTED_C, x, rect.bottom - 22)

    # --- Emergency tab ---
    def _draw_emergency_tab(self):
        surf = self.screen
        sim = self.sim
        f10b, f10, f11, f11b, f12, f13b = (self.font(10, True), self.font(10), self.font(11), self.font(11, True),
                                           self.font(12), self.font(13, True))
        draw_text(surf, "EMERGENCY DISPATCH", self.font(14, True), ACCENT_C, 990, 262)
        draw_text(surf, "Fastest route + signal priority", f11, MUTED_C, 1432, 266, "topright")
        draw_text(surf, "VEHICLE TYPE", f10b, MUTED_C, 990, 286)
        for i, vtype in enumerate(EMERGENCY_TYPES):
            self._add_button((988 + i * 150, 302, 144, 36), vtype, "em_type", vtype,
                             style="active" if self.em_type == vtype else "default",
                             font_size=12, dot=VEHICLE_SPECS[vtype]["color"])

        self._selector(348, "FROM", sim.names[self.em_from], "em_from_prev", "em_from_next")
        self._selector(390, "TO", sim.names[self.em_to], "em_to_prev", "em_to_next")
        self._add_button((988, 436, 444, 42), "DISPATCH EMERGENCY VEHICLE", "dispatch_emergency", None,
                         style="pink", font_size=14)

        msg_rect = draw_card(surf, (988, 486, 444, 62))
        if self.em_message:
            msg = self.em_message
            color = MESSAGE_COLORS.get(self.em_message_kind, TEXT_C)
        else:
            msg = ("Pick a vehicle type, start and destination, then press DISPATCH. Priority order at signals: "
                   "Ambulance > Fire Brigade > Rescue Vehicle > Ordinary traffic.")
            color = MUTED_C
        for i, line in enumerate(wrap_fit(msg, f11, 416, 3)):
            draw_text(surf, line, f11, color, msg_rect.x + 12, msg_rect.y + 7 + i * 15)

        ems = sim.active_emergencies()
        draw_text(surf, "ACTIVE EMERGENCIES", f10b, MUTED_C, 990, 558)
        if ems:
            draw_text(surf, f"{len(ems)} active", f11b, PINK_C, 1432, 557, "topright")
        if not ems:
            draw_text(surf, "No active emergency vehicles.", f12, MUTED_C, 990, 580)
            hint = ("Dispatch an ambulance, fire brigade or rescue vehicle to see live ETA, "
                    "priority at signals and automatic rerouting when a road closes.")
            y = 602
            for line in wrap_text(hint, f11, 440):
                draw_text(surf, line, f11, SOFT_C, 990, y)
                y += 15
            return

        ems.sort(key=lambda e: (e["eta"] is None, e["eta"] if e["eta"] is not None else 0.0))
        for i, item in enumerate(ems[:3]):
            vehicle = item["vehicle"]
            x, y, w, h = 988, 576 + i * 66, 444, 62
            stranded = item["state"] == "Stranded"
            pygame.draw.rect(surf, CARD_C, (x, y, w, h), border_radius=8)
            pygame.draw.rect(surf, (120, 60, 100) if stranded else BORDER_C, (x, y, w, h), width=1, border_radius=8)
            pygame.draw.rect(surf, vehicle.color, (x, y + 8, 4, h - 16), border_radius=2)
            pygame.draw.circle(surf, vehicle.color, (x + 20, y + 15), 5)
            draw_text(surf, f"{item['id']}  {item['type']}", f13b, TEXT_C, x + 31, y + 6)
            eta_col = MUTED_C if item["eta"] is None else PINK_C
            draw_text(surf, f"ETA {format_clock(item['eta'])}", f13b, eta_col, x + w - 12, y + 6, "topright")
            route_txt = f"{item['origin']} -> {item['destination']}"
            draw_text(surf, fit_text(route_txt, f11, w - 28), f11, MUTED_C, x + 14, y + 26)

            inter = sim.intersections.get(vehicle.emergency_requested_for) if vehicle.emergency_requested_for else None
            if stranded:
                status, scol = "NO ROUTE - stopped, waiting for a road to reopen", RED_C
            elif inter is not None and inter.signal.emergency_vehicle == vehicle.id:
                status, scol = f"EMERGENCY GREEN at {inter.name}", PINK_C
            elif inter is not None:
                status, scol = f"Priority requested at {inter.name}", YELLOW_C
            else:
                status, scol = f"On {item['road']} - {item['roads_left']} road(s) left", (134, 239, 172)
            draw_text(surf, fit_text(status, f11, 340), f11, scol, x + 14, y + 42)
            draw_text(surf, f"{item['distance_km']:.1f} km", f11, MUTED_C, x + w - 12, y + 42, "topright")
        if len(ems) > 3:
            draw_text(surf, f"+{len(ems) - 3} more emergency vehicle(s) active", f10, MUTED_C, 990, 760)

    # --- Roads tab ---
    def _draw_roads_tab(self):
        surf = self.screen
        sim = self.sim
        f10b, f10, f11, f11b, f12, f13b = (self.font(10, True), self.font(10), self.font(11), self.font(11, True),
                                           self.font(12), self.font(13, True))
        draw_text(surf, "ROAD MANAGEMENT", self.font(14, True), ACCENT_C, 990, 262)
        roads = sim.graph.all_roads()
        total = len(roads)
        if total:
            start = self.road_scroll + 1
            end = min(total, self.road_scroll + ROAD_ROWS)
            draw_text(surf, f"{start}-{end} of {total}", f11, MUTED_C, 1352, 266, "topright")
        self._add_button((1360, 258, 26, 24), "^", "roads_up", None, style="default", font_size=11)
        self._add_button((1392, 258, 26, 24), "v", "roads_down", None, style="default", font_size=11)

        road = sim.graph.get_road(sim.selected_road_id)
        rect = draw_card(surf, (988, 284, 444, 94), border=ACCENT_C if sim.selected_road_id else BORDER_C)
        if road is not None:
            x, y = rect.x + 12, rect.y
            draw_text(surf, fit_text(f"{road.road_id}  {road.name}", f13b, 330), f13b, TEXT_C, x, y + 7)
            draw_text(surf, "OPEN" if road.is_open() else "CLOSED", f11b,
                      GREEN_C if road.is_open() else GRAY_C, rect.right - 12, y + 10, "topright")
            a = sim.locations[road.u]
            b = sim.locations[road.v]
            draw_text(surf, fit_text(f"{a.short} <-> {b.short}", f11, 420), f11, MUTED_C, x, y + 28)
            level = road.congestion_level()
            draw_text(surf, f"Density {road.density():.2f} ({level})", f12, level_color(level), x, y + 47)
            draw_text(surf, f"{road.vehicles_on} live + {road.background_load} load / {road.capacity} cap", f11,
                      MUTED_C, rect.right - 12, y + 50, "topright")
            draw_text(surf, f"{road.distance_km:.1f} km  |  est {road.estimated_time_min():.1f} min  |  "
                            f"time factor x{road.time_factor:.2f}", f11, MUTED_C, x, y + 69)

        buttons = [
            ("SELECT ROAD", "select_next_road", "ghost"),
            ("CLOSE ROAD", "close_road", "warn"),
            ("REOPEN ROAD", "reopen_road", "primary"),
            ("UPDATE DENSITY", "update_density", "amber"),
            ("UPDATE TRAVEL TIME", "update_time", "accent"),
            ("RESET ROAD", "reset_road", "default"),
        ]
        for i, (label, action, style) in enumerate(buttons):
            col, row = i % 2, i // 2
            self._add_button((988 + col * 224, 386 + row * 40, 220, 34), label, action, None,
                             style=style, font_size=12)

        msg_rect = draw_card(surf, (988, 508, 444, 46), radius=6)
        if self.road_message:
            msg = self.road_message
            color = MESSAGE_COLORS.get(self.road_message_kind, (224, 242, 254))
        else:
            msg = "Pick a road: click it on the map, in the table below, or press SELECT ROAD to cycle through roads."
            color = MUTED_C
        for i, line in enumerate(wrap_fit(msg, f11, 420, 2)):
            draw_text(surf, line, f11, color, msg_rect.x + 10, msg_rect.y + 7 + i * 15)

        # Road table
        draw_text(surf, "ID", f10b, MUTED_C, 996, 561)
        draw_text(surf, "ROAD", f10b, MUTED_C, 1030, 561)
        draw_text(surf, "DENSITY", f10b, MUTED_C, 1212, 561)
        draw_text(surf, "TIME", f10b, MUTED_C, 1304, 561)
        draw_text(surf, "STATUS", f10b, MUTED_C, 1370, 561)
        for j in range(ROAD_ROWS):
            index = self.road_scroll + j
            if index >= total:
                break
            item = roads[index]
            y = 578 + j * 24
            selected = item.road_id == sim.selected_road_id
            if selected:
                pygame.draw.rect(surf, (16, 48, 72), (988, y, 444, 24), border_radius=4)
                pygame.draw.rect(surf, ACCENT_C, (988, y, 444, 24), width=1, border_radius=4)
            level = item.congestion_level()
            color = level_color(level)
            draw_text(surf, item.road_id, f11b, ACCENT_C if selected else MUTED_C, 996, y + 5)
            draw_text(surf, fit_text(item.name, f11, 174), f11, TEXT_C if item.is_open() else MUTED_C, 1030, y + 5)
            bar = pygame.Rect(1212, y + 9, 42, 6)
            pygame.draw.rect(surf, (30, 41, 59), bar, border_radius=3)
            fill_w = int(42 * max(0.0, min(1.0, item.density())))
            if fill_w > 0:
                pygame.draw.rect(surf, color, (bar.x, bar.y, fill_w, 6), border_radius=3)
            draw_text(surf, f"{item.density():.2f}", f11, color, 1258, y + 5)
            draw_text(surf, f"{item.estimated_time_min():.1f} min", f11,
                      TEXT_C if item.is_open() else MUTED_C, 1304, y + 5)
            draw_text(surf, "OPEN" if item.is_open() else "CLOSED", f10b,
                      GREEN_C if item.is_open() else GRAY_C, 1370, y + 6)
            self._add_button((988, y, 444, 24), "", "select_road", item.road_id, style="invisible")

    # --- Events tab ---
    def _draw_events_tab(self):
        surf = self.screen
        sim = self.sim
        f11, f11b, f12 = self.font(11), self.font(11, True), self.font(12)
        events = sim.events.recent(sim.events.size())
        count = len(events)
        self.events_scroll = max(0, min(self.events_scroll, max(0, count - 1)))
        draw_text(surf, "TRAFFIC EVENTS", self.font(14, True), ACCENT_C, 990, 262)
        draw_text(surf, f"Stack size: {count} / {EVENT_HISTORY_LIMIT}", f11, MUTED_C, 1432, 266, "topright")
        self._add_button((988, 286, 80, 26), "< Newer", "events_newer", None, style="default",
                         enabled=self.events_scroll > 0, font_size=11)
        self._add_button((1074, 286, 80, 26), "Older >", "events_older", None, style="default",
                         enabled=self.events_scroll < count - 1, font_size=11)

        x0, bottom = 990, 770
        y = 324
        entries = []
        for event in events[self.events_scroll:]:
            lines = wrap_text(event["text"], f12, 388)
            height = len(lines) * 15 + 6
            if y + height > bottom and entries:
                break
            entries.append((event, lines, y))
            y += height
        if count == 0:
            info = "No events yet"
        elif not entries:
            info = f"0 of {count}"
        else:
            info = f"Showing {self.events_scroll + 1}-{self.events_scroll + len(entries)} of {count} (newest first)"
        draw_text(surf, info, f11, MUTED_C, 1168, 291)
        pygame.draw.line(surf, BORDER_C, (990, 318), (1424, 318))
        if count == 0:
            draw_text(surf, "Traffic events (signal priority, road closures, dispatches, arrivals) appear here.",
                      f12, MUTED_C, 990, 332)
            return
        for event, lines, ey in entries:
            time_col, text_col = EVENT_COLORS.get(event.get("kind", "info"), EVENT_COLORS["info"])
            draw_text(surf, format_clock(event["time"]), f11b, time_col, x0, ey)
            for k, line in enumerate(lines):
                draw_text(surf, line, f12, text_col, x0 + 40, ey + k * 15)

    # ------------------------------------------------------------------
    # BOTTOM: simulation controls
    # ------------------------------------------------------------------
    def draw_bottom_bar(self):
        surf = self.screen
        sim = self.sim
        st = sim.stats()
        pygame.draw.rect(surf, BAR_C, (0, BAR_Y, WIDTH, HEIGHT - BAR_Y))
        pygame.draw.line(surf, BORDER_C, (0, BAR_Y), (WIDTH, BAR_Y))

        state = sim.state
        self._add_button((20, 796, 94, 44), "START", "start", None,
                         style="primary" if state == READY else "default", font_size=14)
        self._add_button((120, 796, 94, 44), "PAUSE", "pause", None,
                         style="amber" if state == RUNNING else "default", font_size=14)
        self._add_button((220, 796, 94, 44), "RESUME", "resume", None,
                         style="accent" if state == PAUSED else "default", font_size=14)
        self._add_button((320, 796, 94, 44), "RESET", "reset", None, style="default", font_size=14)

        draw_text(surf, "SPEED", self.font(10, True), MUTED_C, 434, 818, "midleft")
        for i, value in enumerate(SPEEDS):
            self._add_button((470 + i * 56, 798, 52, 40), f"{value}x", "speed", value,
                             style="active" if sim.speed == value else "default", font_size=14)

        state_text, state_color = {
            READY: ("READY - press START to begin", ACCENT_C),
            RUNNING: ("RUNNING - simulation in progress", GREEN_C),
            PAUSED: ("PAUSED - simulation frozen", YELLOW_C),
        }.get(state, (str(state), TEXT_C))
        f13b = self.font(13, True)
        draw_text(surf, state_text, f13b, state_color, 654, 807, "midleft")
        info_x = 654 + f13b.size(state_text)[0] + 14
        info = (f"Sim clock {format_clock(st['sim_time'])}  |  Speed {sim.speed}x  |  "
                f"Active {st['total']}  |  Arrived {st['arrived']}")
        draw_text(surf, info, self.font(11), MUTED_C, info_x, 807, "midleft")
        draw_text(surf, fit_text(self.message, self.font(12), 580), self.font(12),
                  MESSAGE_COLORS.get(self.message_kind, (186, 230, 253)), 654, 831, "midleft")

        self._add_button((1250, 796, 174, 44), "VIEW TRAFFIC HISTORY", "view_history", None,
                         style="active" if self.tab == "Events" else "ghost", font_size=12)
        draw_text(surf, "SPACE: Start / Pause / Resume    R: Reset    1 / 2 / 3: Speed 1x / 2x / 5x    "
                        "TAB: Next panel    Click a road or signal on the map to inspect it",
                  self.font(11), SOFT_C, 20, 864, "midleft")
        draw_text(surf, "Signal cycle: green adaptive 15 / 25 / 40 s  |  yellow 3 s  |  all-red 2 s",
                  self.font(11), MUTED_C, 1424, 864, "midright")
