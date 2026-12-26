"""Deterministic math, FBM noise, 100-acre rolling topography, creek channel, forest road, and building pads."""

import math


def clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def smoothstep(e0: float, e1: float, x: float) -> float:
    t = clamp((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _hash2(ix: int, iy: int) -> float:
    n = (ix * 374761393 + iy * 668265263) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((n ^ (n >> 16)) & 0xFFFFFFFF) / 4294967296.0


def noise2(x: float, y: float) -> float:
    ix = math.floor(x)
    iy = math.floor(y)
    fx = x - ix
    fy = y - iy
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)
    a = _hash2(ix, iy)
    b = _hash2(ix + 1, iy)
    c = _hash2(ix, iy + 1)
    d = _hash2(ix + 1, iy + 1)
    return lerp(lerp(a, b, ux), lerp(c, d, ux), uy)


def fbm2(x: float, y: float, octaves: int = 4) -> float:
    val = 0.0
    amp = 0.5
    freq = 1.0
    for _ in range(octaves):
        val += amp * noise2(x * freq, y * freq)
        freq *= 2.03
        amp *= 0.5
    return val


# ---- Winding Forest Trail & Gravel Access Road ----
def trail_center_x(y: float) -> float:
    """Winding forest trail running from south (-120m) across creek bridge (-24m) to Lodge clearing (0, 12m)."""
    # Smoothly guides right through (0, -24) bridge and (0, 12) lodge entrance
    base = math.sin((y + 24.0) * 0.042) * 3.8
    pin_bridge = smoothstep(4.0, 26.0, abs(y + 24.0))
    pin_lodge = smoothstep(8.0, 32.0, abs(y - 12.0))
    return base * pin_bridge * pin_lodge


def trail_tangent(y: float) -> tuple[float, float]:
    e = 0.5
    dx = trail_center_x(y + e) - trail_center_x(y - e)
    length = math.hypot(dx, 2.0 * e)
    return (dx / length, (2.0 * e) / length)


def trail_distance(x: float, y: float) -> float:
    """Distance to main forest trail OR gravel branch road connecting Lodge (0,12) to Barn (-24,26)."""
    d_main = abs(x - trail_center_x(y))
    # Branch gravel lane segment from (-2, 8) to (-24, 24)
    ax, ay = -2.0, 8.0
    bx, by = -24.0, 24.0
    abx, aby = bx - ax, by - ay
    l2 = abx * abx + aby * aby
    t = clamp(((x - ax) * abx + (y - ay) * aby) / l2, 0.0, 1.0)
    d_branch = math.hypot(x - (ax + abx * t), y - (ay + aby * t))
    return min(d_main, d_branch)


# ---- Winding Valley Creek Running East-West Through Lower Valley (y ≈ -24m) ----
def creek_center_y(x: float) -> float:
    """Meandering redwood valley creek crossing under the footbridge at (0, -24)."""
    return -24.0 + math.sin(x * 0.028) * 9.5 * smoothstep(4.0, 24.0, abs(x)) + math.cos(x * 0.011 + 0.6) * 6.0 * smoothstep(2.0, 30.0, abs(x))


def creek_distance(x: float, y: float) -> float:
    return abs(y - creek_center_y(x))


WATER_LEVEL_Z = -1.35


# ---- Landmark Clearing & Building Pad Masks ----
def lodge_clearing_factor(x: float, y: float) -> float:
    """1.0 inside the sunlit main Lodge meadow clearing around (0, 12), 0.0 outside."""
    d = math.hypot((x - 0.0) * 0.78, (y - 10.0) * 0.90)
    return 1.0 - smoothstep(18.0, 29.0, d)


def barn_clearing_factor(x: float, y: float) -> float:
    """1.0 inside the Barn workshop clearing around (-24, 26), 0.0 outside."""
    d = math.hypot(x + 24.0, y - 26.0)
    return 1.0 - smoothstep(13.0, 21.0, d)


def tower_ridge_factor(x: float, y: float) -> float:
    """Prominent scenic forested ridge peak at (52, 78) for the fire-lookout watchtower."""
    d = math.hypot(x - 52.0, y - 78.0)
    return 1.0 - smoothstep(6.0, 48.0, d)


def is_in_building_clearing(x: float, y: float) -> bool:
    """True where trees should stay clear for the Lodge meadow, Barn, Watchtower, Creek, or Trail."""
    # Sunlit central Lodge meadow & southwest view lawn
    if math.hypot((x - 0.0) * 0.80, (y - 9.0) * 0.92) < 23.5:
        return True
    # Barn workshop yard & connecting gravel drive
    if math.hypot(x + 24.0, y - 26.0) < 16.5:
        return True
    # Ridge Fire-Lookout Tower hilltop clearing so the tower stands proud above the canopy
    if math.hypot(x - 52.0, y - 78.0) < 14.0:
        return True
    # Open creek corridor (wider near the arched footbridge for clear aerial & water reflection views)
    creek_clear = 11.5 if abs(x) < 28.0 else 6.8
    if creek_distance(x, y) < creek_clear:
        return True
    # Scenic trail corridor & gravel branch road
    if -85.0 < y < 40.0 and trail_distance(x, y) < 5.2:
        return True
    return False


# ---- 100-Acre (636m x 636m) Pacific-Northwest Valley & Ridge Elevation ----
def terrain_height(x: float, y: float) -> float:
    """Rolling 100-acre Pacific-Northwest redwood terrain with valley creek, lodge plateau, and lookout ridge."""
    # Broad mountain-valley macro hills across the 636m x 636m estate
    macro = (fbm2(x * 0.0045 + 3.1, y * 0.0045 - 2.4, 4) - 0.45) * 34.0
    mid = (fbm2(x * 0.022 + 11.3, y * 0.022 - 5.7, 3) - 0.48) * 6.5
    micro = (fbm2(x * 0.11 - 2.1, y * 0.11 + 7.4, 2) - 0.5) * 0.65

    # Natural valley bowl gently rising toward perimeter ridges so horizon looks vast and enclosed
    edge_rise = smoothstep(95.0, 310.0, math.hypot(x, y)) * 22.0

    # Gentle north-upward slope from creek valley up toward the lodge plateau & lookout ridge
    valley_slope = clamp((y + 24.0) * 0.055, -2.5, 10.0)

    raw_z = macro * 0.65 + mid + micro + edge_rise + valley_slope

    # Prominent lookout ridge knoll at (52, 78) rising to +22m above clearing
    ridge = tower_ridge_factor(x, y)
    raw_z = lerp(raw_z, 21.5 + micro * 0.35, ridge * 0.85)
    # Flatten exact tower pad at top of ridge
    tower_pad = 1.0 - smoothstep(3.5, 8.5, math.hypot(x - 52.0, y - 78.0))
    raw_z = lerp(raw_z, 21.8, tower_pad)

    # Smoothly grade central clearing plateau around Lodge (z = 2.2m) and Barn (z = 2.6m)
    lodge_pad = 1.0 - smoothstep(10.0, 26.0, math.hypot((x - 0.0) * 0.9, y - 12.0))
    raw_z = lerp(raw_z, 2.2, lodge_pad)

    barn_pad = 1.0 - smoothstep(8.0, 20.0, math.hypot(x + 24.0, y - 26.0))
    raw_z = lerp(raw_z, 2.6, barn_pad)

    # Carve meandering creek channel below WATER_LEVEL_Z (-1.35m)
    cd = creek_distance(x, y)
    creek_carve = 1.0 - smoothstep(2.8, 12.0, cd)
    bed_z = WATER_LEVEL_Z - 0.95 * (1.0 - smoothstep(0.0, 3.8, cd))
    raw_z = lerp(raw_z, bed_z, creek_carve)

    # Smooth trail corridor gently so dirt path & bridge approaches feel natural
    td = trail_distance(x, y)
    if -75.0 < y < 35.0 and cd > 6.5:
        trail_smooth = 1.0 - smoothstep(1.4, 4.5, td)
        # Keep trail smooth without erasing gentle hills
        raw_z -= micro * 0.65 * trail_smooth

    return raw_z
