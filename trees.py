"""Shared real-scale geometry for forest, solid boulders, and flight simulator (metres)."""
from functools import lru_cache
import math
import random
from typing import NamedTuple

from catalog import MAPS

PINE_LAYERS = ((.19, 1.), (.36, .84), (.54, .61))
# Real-ratio scale: Quad-450 ~ 1.2m envelope vs towering 9–16m pine trees & 2.2–5.5m solid rocks
UAV_SCALE = 0.62
ARM_LENGTHS = {4: 1.05, 6: 1.38, 8: 1.68}


class Tree(NamedTuple):
    x: float
    y: float
    h: float
    r: float
    pine: bool

    def contact(self, x, y, z, radius):
        # Horizontal rotor envelope, skids and antenna. Test widest slice in the band.
        low, high = z - .53, z + .57
        if low > self.h * 1.05 or high < 0:
            return None
        dx, dy = x - self.x, y - self.y
        d = math.hypot(dx, dy)
        if d > radius + self.r * 1.25:
            return None
        if low <= .48 * self.h and d <= radius + .11 * self.r:
            return "THÂN CÂY"
        if self.pine:
            for base, size in PINE_LAYERS:
                if high < base * self.h:
                    continue
                t = max(0., (low / self.h - base) / .49)
                if t <= 1 and d <= radius + self.r * size * (1 - t):
                    return "TÁN THÔNG"
        else:
            t = max(low - .66 * self.h, .66 * self.h - high, 0.) / (.39 * self.h)
            if t <= 1:
                width = self.r * math.sqrt(1 - t * t)
                if (dx / (1.25 * width + radius)) ** 2 + (dy / (1.15 * width + radius)) ** 2 <= 1:
                    return "TÁN CÂY"
        return None


class Rock(NamedTuple):
    x: float
    y: float
    r: float
    h: float

    def contact(self, x, y, z, radius):
        if z - 0.35 > self.h:
            return None
        d = math.hypot(x - self.x, y - self.y)
        # Tapered boulder envelope matching rendered sphere/rock silhouette
        z_frac = max(0.0, min(1.0, z / max(self.h, 0.2)))
        eff_r = self.r * math.sqrt(max(0.05, 1.0 - (z_frac * 0.85) ** 2))
        if d <= eff_r + radius * 0.72:
            return "ĐÁ TẢNG"
        return None


class Forest:
    CELL = 16

    def __init__(self, trees):
        self.trees = tuple(trees)
        self.cells = {}
        for tree in self.trees:
            key = math.floor(tree.x / self.CELL), math.floor(tree.y / self.CELL)
            self.cells.setdefault(key, []).append(tree)

    def sweep(self, start, end, radius):
        """Return the first tree impact along a timestep, even for motion across a trunk."""
        x, y, z = start
        if min(z, end[2]) > 18.0:
            return None
        dx, dy, dz = (b - a for a, b in zip(start, end))
        samples = max(1, math.ceil(math.hypot(dx, dy, dz) / .14))
        last_cell = None
        nearby = ()
        for n in range(samples + 1):
            t = n / samples
            px, py, pz = x + t * dx, y + t * dy, z + t * dz
            i, j = math.floor(px / self.CELL), math.floor(py / self.CELL)
            if last_cell != (i, j):
                last_cell = (i, j)
                nearby = [tree for a in range(i - 1, i + 2) for b in range(j - 1, j + 2)
                          for tree in self.cells.get((a, b), ())]
            for tree in nearby:
                part = tree.contact(px, py, pz, radius)
                if part:
                    return part, (px, py, pz), tree
        return None


class RockField:
    CELL = 18

    def __init__(self, rocks):
        self.rocks = tuple(rocks)
        self.cells = {}
        for rock in self.rocks:
            key = math.floor(rock.x / self.CELL), math.floor(rock.y / self.CELL)
            self.cells.setdefault(key, []).append(rock)

    def sweep(self, start, end, radius):
        x, y, z = start
        if min(z, end[2]) > 9.0:
            return None
        dx, dy, dz = (b - a for a, b in zip(start, end))
        samples = max(1, math.ceil(math.hypot(dx, dy, dz) / .20))
        last_cell = None
        nearby = ()
        for n in range(samples + 1):
            t = n / samples
            px, py, pz = x + t * dx, y + t * dy, z + t * dz
            i, j = math.floor(px / self.CELL), math.floor(py / self.CELL)
            if last_cell != (i, j):
                last_cell = (i, j)
                nearby = [rock for a in range(i - 1, i + 2) for b in range(j - 1, j + 2)
                          for rock in self.cells.get((a, b), ())]
            for rock in nearby:
                part = rock.contact(px, py, pz, radius)
                if part:
                    return part, (px, py, pz), rock
        return None


# Shared landmark & obstacle coordinates used identically by physics and OpenGL renderer
TURBINE_PTS = ((195.0, 148.0), (242.0, 82.0), (295.0, 88.0), (145.0, 42.0), (495.0, 90.0))
LIGHTHOUSE_POS = (455.0, 98.0)
VOLCANO_SPECS = ((165.0, 92.0, 30.0, 24.0), (475.0, 88.0, 36.0, 24.0), (435.0, 360.0, 26.0, 24.0))
RADIO_TOWER_POS = (545.0, 395.0)
# Urban inspection buildings: (x, y, half_w, half_d, height, has_helipad)
URBAN_BUILDINGS = (
    (138.0, 185.0, 13.0, 11.0, 32.0, True),
    (255.0, 155.0, 14.0, 12.0, 24.0, False),
    (360.0, 185.0, 12.0, 14.0, 42.0, True),
    (430.0, 150.0, 15.0, 11.0, 18.0, False),
    (245.0, 300.0, 13.0, 13.0, 28.0, False),
    (395.0, 290.0, 12.0, 12.0, 36.0, True),
    (520.0, 260.0, 14.0, 14.0, 26.0, False),
    (155.0, 345.0, 11.0, 10.0, 15.0, False),
)
# Solar PV farm panel rows: (x, y, w, d)
SOLAR_ARRAYS = tuple(
    (145.0 + col * 68.0, 145.0 + row * 48.0, 46.0, 14.0)
    for row in range(3)
    for col in range(5)
    if not (row == 1 and col == 2)  # Central inverter corridor
)


def hill_height_at(hill, x, y, hill_style="mountain"):
    """Return solid collision elevation (m) matching visual mesa or mountain silhouette."""
    d_hill = math.hypot(x - hill["x"], y - hill["y"])
    r = max(float(hill["r"]), 1.0)
    h = float(hill["h"])
    if hill_style == "mesa":
        # 3-tier Monument Valley mesa matching _make_mesa_verts profile
        nr = r * 0.92
        if d_hill > nr:
            return None
        frac = d_hill / max(nr, 1.0)
        if frac <= 0.58:
            return h
        if frac <= 0.78:
            return h * 0.68
        return h * 0.36
    if d_hill >= r * 0.90:
        return None
    return h * max(0.25, 1.0 - 0.55 * (d_hill / r) ** 2)


class Landmark(NamedTuple):
    x: float
    y: float
    r: float
    h: float
    label: str
    tapered: bool = False

    def contact(self, x, y, z, radius):
        if z - 0.35 > self.h:
            return None
        d = math.hypot(x - self.x, y - self.y)
        if self.tapered:
            z_frac = max(0.0, min(1.0, z / max(self.h, 0.2)))
            eff_r = max(5.0, self.r * (1.0 - 0.72 * z_frac))
        else:
            eff_r = self.r
        if d <= eff_r + radius * 0.75:
            return self.label
        return None


class BoxObstacle(NamedTuple):
    """Exact AABB rectangular obstacle for urban skyscrapers and 46x14m solar arrays."""
    x: float
    y: float
    hw: float
    hd: float
    h: float
    label: str

    @property
    def r(self) -> float:
        return math.hypot(self.hw, self.hd)

    def contact(self, x, y, z, radius):
        if z - 0.35 > self.h:
            return None
        pad = radius * 0.72
        if abs(x - self.x) <= self.hw + pad and abs(y - self.y) <= self.hd + pad:
            return self.label
        return None


def surface_height_at(world, x, y):
    """Return highest solid surface elevation (ground, hill, or rooftop) under (x, y) for shadow projection."""
    h_max = 0.12
    map_id = world.get("map_id", "pine_valley")
    mp = MAPS.get(map_id, MAPS["pine_valley"])
    if mp.get("urban"):
        for bx, bz, hw, hd, bh, _ in URBAN_BUILDINGS:
            if abs(x - bx) <= hw and abs(y - bz) <= hd:
                h_max = max(h_max, bh + 0.72)
    hill_style = mp.get("hill_style", "mountain")
    for hill in world.get("hills", []):
        hh = hill_height_at(hill, x, y, hill_style=hill_style)
        if hh is not None:
            h_max = max(h_max, hh + 0.12)
    return h_max


class ObstacleField:
    """Solid colliders for volcanoes, turbines, lighthouse, command base & radio tower."""

    def __init__(self, items):
        self.items = tuple(items)
        bounds = []
        for obs in self.items:
            rx = float(obs.hw) if hasattr(obs, "hw") else float(obs.r)
            ry = float(obs.hd) if hasattr(obs, "hd") else float(obs.r)
            bounds.append((obs, float(obs.x) - rx, float(obs.x) + rx, float(obs.y) - ry, float(obs.y) + ry, float(obs.h)))
        self._bounds = tuple(bounds)

    def sweep(self, start, end, radius):
        x, y, z = start
        ex, ey, ez = end
        min_z = min(z, ez) - 0.35
        pad = radius * 0.8 + 0.1
        min_x = min(x, ex) - pad
        max_x = max(x, ex) + pad
        min_y = min(y, ey) - pad
        max_y = max(y, ey) + pad
        # Segment AABB early-out filters irrelevant buildings/arrays in O(1) comparisons
        candidates = [
            obs for obs, ox0, ox1, oy0, oy1, oh in self._bounds
            if min_z <= oh and max_x >= ox0 and min_x <= ox1 and max_y >= oy0 and min_y <= oy1
        ]
        if not candidates:
            return None
        dx, dy, dz = ex - x, ey - y, ez - z
        samples = max(1, math.ceil(math.hypot(dx, dy, dz) / 0.35))
        for n in range(samples + 1):
            t = n / samples
            px, py, pz = x + t * dx, y + t * dy, z + t * dz
            for obs in candidates:
                lbl = obs.contact(px, py, pz, radius)
                if lbl:
                    return lbl, (px, py, pz), obs
        return None


@lru_cache(maxsize=24)
def _generate_obstacles(home, map_id):
    mp = MAPS.get(map_id, MAPS["pine_valley"])
    hx, hz = home
    bx, bz = hx - 26.0, hz + 16.0
    items = [
        Landmark(bx, bz, 5.8, 4.0, "TRẠM CHỈ HUY", False),
        Landmark(bx + 7.2, bz - 1.5, 2.2, 11.2, "THÁP RADAR", False),
        Landmark(RADIO_TOWER_POS[0], RADIO_TOWER_POS[1], 1.5, 24.8, "CỘT SÓNG", False),
    ]
    for wx, wz in TURBINE_PTS[:int(mp.get("turbine_count", 0))]:
        items.append(Landmark(wx, wz, 1.8, 35.5, "TUABIN GIÓ", False))
    if mp.get("lighthouse"):
        items.append(Landmark(LIGHTHOUSE_POS[0], LIGHTHOUSE_POS[1], 4.2, 43.2, "HẢI ĐĂNG", False))
    if mp.get("lava"):
        for vx, vz, vh, vr in VOLCANO_SPECS:
            items.append(Landmark(vx, vz, vr, vh * 0.96, "NÚI LỬA", True))
    if mp.get("urban"):
        for bx, bz, hw, hd, bh, _ in URBAN_BUILDINGS:
            if math.hypot(bx - hx, bz - hz) > 34.0:
                items.append(BoxObstacle(bx, bz, hw, hd, bh, "TÒA NHÀ"))
    if mp.get("solar"):
        for sx, sz, sw, sd in SOLAR_ARRAYS:
            if math.hypot(sx - hx, sz - hz) > 28.0:
                items.append(BoxObstacle(sx, sz, sw * 0.5, sd * 0.5, 3.6, "PIN MẶT TRỜI"))
    return ObstacleField(items)


def obstacles_for(world):
    map_id = world.get("map_id", "pine_valley")
    if map_id not in MAPS:
        map_id = "pine_valley"
    return _generate_obstacles(tuple(world["home"]), map_id)


def _clearings_for(world):
    base = [
        (o["x"], o["y"], o.get("r", 24) + (8.0 if "r" not in o else 4.0))
        for o in world["hills"] + world["targets"]
    ]
    mp = MAPS.get(world.get("map_id", "pine_valley"), MAPS["pine_valley"])
    if mp.get("lake"):
        lx, ly, lr = mp["lake"]
        base.append((lx, ly, lr + 8.0))
    if mp.get("lighthouse"):
        base.append((LIGHTHOUSE_POS[0], LIGHTHOUSE_POS[1], 14.0))
    if mp.get("lava"):
        for vx, vz, _, vr in VOLCANO_SPECS:
            base.append((vx, vz, vr + 6.0))
    for wx, wz in TURBINE_PTS[:int(mp.get("turbine_count", 0))]:
        base.append((wx, wz, 8.0))
    if mp.get("urban"):
        for bx, bz, hw, hd, _, _ in URBAN_BUILDINGS:
            base.append((bx, bz, max(hw, hd) + 8.0))
    if mp.get("solar"):
        for sx, sz, sw, sd in SOLAR_ARRAYS:
            base.append((sx, sz, max(sw, sd) * 0.6))
    return tuple(base)


def forest_for(world):
    map_id = world.get("map_id", "pine_valley")
    if map_id not in MAPS:
        map_id = "pine_valley"
    return _generate_forest(tuple(world["home"]), _clearings_for(world), map_id)


def boulders_for(world):
    map_id = world.get("map_id", "pine_valley")
    if map_id not in MAPS:
        map_id = "pine_valley"
    return _generate_rocks(tuple(world["home"]), _clearings_for(world), map_id)


@lru_cache(maxsize=24)
def _generate_forest(home, clearings, map_id):
    mp = MAPS[map_id]
    density = float(mp["tree_density"])
    seed = {"canyon": 111, "pine_valley": 270, "burn_forest": 333, "coast_wind": 444, "urban_grid": 555, "solar_farm": 666}.get(map_id, 270)
    rng = random.Random(seed)
    trees = []

    if density >= 0.45:
        n_clusters = int(95 * density)
        per_cluster = 12 if map_id == "pine_valley" else 8
        centres = [(rng.uniform(-80, 680), rng.uniform(-80, 530)) for _ in range(n_clusters)]
        for cx, cy in centres:
            for _ in range(per_cluster):
                x, y = cx + rng.gauss(0, 20), cy + rng.gauss(0, 20)
                if math.dist((x, y), home) <= 22.0:
                    continue
                if mp.get("river") and abs(x - (250.0 + 62.0 * math.sin(y * 0.014))) <= 18.0:
                    continue
                if all(math.hypot(x - a, y - b) > r for a, b, r in clearings):
                    h = rng.uniform(9.5, 16.5) if map_id == "pine_valley" else rng.uniform(7.5, 13.5)
                    rad = h * rng.uniform(.20, .29)
                    pine_prob = 0.88 if map_id == "pine_valley" else 0.78
                    trees.append(Tree(x, y, h, rad, rng.random() < pine_prob))
    else:
        n_trees = 52 if map_id == "canyon" else 68
        for _ in range(n_trees):
            x = rng.uniform(-60, 660)
            y = rng.uniform(-60, 510)
            if math.dist((x, y), home) <= 24.0:
                continue
            if all(math.hypot(x - a, y - b) > r for a, b, r in clearings):
                h = rng.uniform(7.5, 13.5)
                trees.append(Tree(x, y, h, h * rng.uniform(.22, .31), rng.random() < 0.70))

    # Ensure a realistic natural pine cluster ~45–68m north of takeoff pad on all maps
    # so low-altitude navigation always tests tree clearance fairly.
    hx, hy = home
    for ox, oy, hh in ((0.0, -48.0, 12.0), (-5.5, -52.0, 13.5), (5.5, -54.0, 11.5), (0.0, -60.0, 14.0)):
        tx, ty = hx + ox, hy + oy
        if all(math.hypot(tx - a, ty - b) > r for a, b, r in clearings):
            trees.append(Tree(tx, ty, hh, hh * 0.25, True))

    return Forest(trees)


@lru_cache(maxsize=24)
def _generate_rocks(home, clearings, map_id):
    mp = MAPS[map_id]
    count = int(mp.get("boulder_count", 24))
    seed = {"canyon": 511, "pine_valley": 622, "burn_forest": 733, "coast_wind": 844, "urban_grid": 955, "solar_farm": 966}.get(map_id, 622)
    rng = random.Random(seed)
    rocks = []
    attempts = 0
    while len(rocks) < count and attempts < count * 8:
        attempts += 1
        x = rng.uniform(25.0, 575.0)
        y = rng.uniform(25.0, 425.0)
        if math.dist((x, y), home) <= 28.0:
            continue
        if mp.get("river") and abs(x - (250.0 + 62.0 * math.sin(y * 0.014))) <= 18.0:
            continue
        rad = rng.uniform(2.6, 6.2) if map_id in ("canyon", "burn_forest") else rng.uniform(2.2, 4.8)
        h = rad * rng.uniform(0.75, 1.35)
        if all(math.hypot(x - a, y - b) > r + rad for a, b, r in clearings):
            rocks.append(Rock(x, y, rad, h))
    return RockField(rocks)
