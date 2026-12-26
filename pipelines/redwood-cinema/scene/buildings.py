"""100% Procedural Pacific-Northwest forest architecture (Redwood Lodge, Timber Barn,
Ridge Fire-Lookout Watchtower, Creek Footbridge, and animated warm lantern lighting)."""

import math
import bpy
import bmesh
from mathutils import Vector, Matrix, Euler

import config
from scene.math_utils import terrain_height, WATER_LEVEL_Z


def _add_box(bm: bmesh.types.BMesh, center: tuple, size: tuple, mat_idx: int, rot_euler=(0.0, 0.0, 0.0)):
    """Create a positioned, scaled, optionally rotated box inside bmesh with flat architectural shading."""
    sx, sy, sz = size
    mat = (
        Matrix.Translation(Vector(center))
        @ Euler(rot_euler, "XYZ").to_matrix().to_4x4()
        @ Matrix.Diagonal((sx, sy, sz, 1.0))
    )
    res = bmesh.ops.create_cube(bm, size=1.0, matrix=mat)
    for v in res["verts"]:
        for f in v.link_faces:
            f.material_index = mat_idx
            f.smooth = False


def _add_gable_roof(
    bm: bmesh.types.BMesh,
    cx: float,
    cy: float,
    eave_z: float,
    width_x: float,
    length_y: float,
    ridge_h: float,
    overhang: float,
    thickness: float,
    roof_mat: int,
    gable_mat: int,
    beam_mat: int,
):
    """Build a crisp pitched gable roof with overhangs, triangular gable walls, and exposed ridge beam."""
    hw = width_x * 0.5 + overhang
    hl = length_y * 0.5 + overhang
    slope_len = math.hypot(hw, ridge_h)
    slope_ang = math.atan2(ridge_h, hw)

    # Left & right roof planes
    for side in (-1.0, 1.0):
        px = cx + side * (hw * 0.5)
        pz = eave_z + ridge_h * 0.5
        _add_box(
            bm,
            (px, cy, pz),
            (slope_len + 0.18, hl * 2.0, thickness),
            roof_mat,
            rot_euler=(0.0, side * slope_ang, 0.0),
        )

    # Exposed central ridge beam extending cleanly out under the gables
    _add_box(bm, (cx, cy, eave_z + ridge_h - 0.18), (0.28, hl * 2.0 + 0.35, 0.36), beam_mat)

    # Exposed timber roof rafters along the length
    num_rafters = max(5, int(length_y / 1.8) + 1)
    for ri in range(num_rafters):
        ry = cy - hl + 0.35 + (ri / max(1, num_rafters - 1)) * (2.0 * hl - 0.7)
        for side in (-1.0, 1.0):
            px = cx + side * (hw * 0.48)
            pz = eave_z + ridge_h * 0.5 - 0.16
            _add_box(bm, (px, ry, pz), (slope_len, 0.14, 0.22), beam_mat, rot_euler=(0.0, side * slope_ang, 0.0))

    # Front & back triangular gable timber end walls
    wall_hw = width_x * 0.5
    wall_hl = length_y * 0.5
    for sy in (-1.0, 1.0):
        gy = cy + sy * (wall_hl - 0.12)
        v1 = bm.verts.new((cx - wall_hw, gy, eave_z))
        v2 = bm.verts.new((cx + wall_hw, gy, eave_z))
        v3 = bm.verts.new((cx, gy, eave_z + ridge_h - 0.05))
        f = bm.faces.new((v1, v2, v3) if sy < 0 else (v2, v1, v3))
        f.material_index = gable_mat
        f.smooth = False


def _add_animated_warm_light(
    collection: bpy.types.Collection,
    name: str,
    loc: tuple,
    day_energy: float,
    sunset_energy: float,
    twilight_energy: float,
    radius: float,
    total_frames: int,
    color=(1.0, 0.65, 0.28),
) -> bpy.types.Object:
    """Create a warm practical cabin/lantern point light that brightens smoothly into sunset & twilight."""
    ldata = bpy.data.lights.new(f"{name}_Data", type="POINT")
    ldata.color = color
    ldata.shadow_soft_size = radius
    ldata.energy = day_energy
    if hasattr(ldata, "volume_factor"):
        ldata.volume_factor = 0.0
    lobj = bpy.data.objects.new(name, ldata)
    lobj.location = loc
    if hasattr(lobj, "visible_volume_scatter"):
        lobj.visible_volume_scatter = False
    collection.objects.link(lobj)

    ldata.energy = day_energy
    ldata.keyframe_insert(data_path="energy", frame=1)
    ldata.energy = sunset_energy
    ldata.keyframe_insert(data_path="energy", frame=int(total_frames * 0.72))
    ldata.energy = twilight_energy
    ldata.keyframe_insert(data_path="energy", frame=total_frames)
    return lobj


def _build_redwood_lodge(
    collection: bpy.types.Collection,
    arch_mats: dict[str, bpy.types.Material],
    pos_xy: tuple[float, float],
    total_frames: int,
) -> bpy.types.Object:
    """Build the hero Timber-Frame Redwood Lodge with stone chimney, wrap-around porch & glowing panoramic windows."""
    lx, ly = pos_xy
    lz = terrain_height(lx, ly)

    mesh = bpy.data.meshes.new("RedwoodLodge_Mesh")
    mat_keys = ["cedar", "weathered_wood", "shingles", "stone", "window", "iron"]
    for k in mat_keys:
        mesh.materials.append(arch_mats[k])
    M = {k: i for i, k in enumerate(mat_keys)}

    bm = bmesh.new()

    # 1. Stacked river-stone foundation plinth (15m wide x 12m deep, sinks 1.5m into ground so no floating!)
    _add_box(bm, (0.0, 0.0, -0.35), (14.4, 12.6, 2.3), M["stone"])

    # 2. Main Timber-Frame Lodge Body (13.6m wide x 8.6m deep, walls from z=0.80 -> 4.80)
    body_y = 1.4
    _add_box(bm, (0.0, body_y, 2.85), (13.6, 8.4, 4.1), M["cedar"])

    # Heavy vertical timber corner & bay posts
    for px in (-6.85, -3.4, 0.0, 3.4, 6.85):
        for py in (body_y - 4.25, body_y + 4.25):
            _add_box(bm, (px, py, 2.85), (0.32, 0.32, 4.25), M["weathered_wood"])

    # 3. Massive Panoramic Mullioned Windows (front facing trail -Y, sides & upper gable loft!)
    # Front great-room windows (left & right of timber entry door)
    for wx in (-4.4, 4.4):
        _add_box(bm, (wx, body_y - 4.24, 2.75), (3.6, 0.14, 2.45), M["window"])
        # Dark iron mullions framing the glass
        _add_box(bm, (wx, body_y - 4.28, 2.75), (0.10, 0.16, 2.55), M["iron"])
        _add_box(bm, (wx, body_y - 4.28, 2.75), (3.70, 0.16, 0.10), M["iron"])
        _add_box(bm, (wx, body_y - 4.28, 4.00), (3.76, 0.20, 0.14), M["iron"])
        _add_box(bm, (wx, body_y - 4.28, 1.50), (3.76, 0.20, 0.14), M["iron"])

    # Center front entry door + sidelight glass
    _add_box(bm, (0.0, body_y - 4.23, 2.05), (1.35, 0.16, 2.45), M["weathered_wood"])
    _add_box(bm, (-1.10, body_y - 4.24, 2.25), (0.62, 0.14, 2.15), M["window"])
    _add_box(bm, ( 1.10, body_y - 4.24, 2.25), (0.62, 0.14, 2.15), M["window"])

    # Upper vaulted A-frame gable glass wall facing the forest trail!
    _add_box(bm, (0.0, body_y - 4.24, 5.85), (5.4, 0.14, 2.1), M["window"])
    for mx in (-2.7, -0.9, 0.9, 2.7):
        _add_box(bm, (mx, body_y - 4.28, 5.85), (0.12, 0.18, 2.2), M["iron"])

    # Side panoramic windows (+X and -X walls)
    for sx in (-1.0, 1.0):
        for wy in (body_y - 1.5, body_y + 1.8):
            _add_box(bm, (sx * 6.84, wy, 2.85), (0.14, 2.4, 2.2), M["window"])
            _add_box(bm, (sx * 6.88, wy, 2.85), (0.16, 0.10, 2.3), M["iron"])

    # 4. Wrap-Around Front Timber Porch Deck, Steps, Posts & Balustrade Railings
    _add_box(bm, (0.0, -4.45, 0.82), (14.4, 3.6, 0.26), M["weathered_wood"])
    # Entry stone steps leading down to trail
    for si in range(3):
        _add_box(bm, (0.0, -6.45 - si * 0.42, 0.62 - si * 0.26), (3.0, 0.46, 0.26), M["stone"])

    # Porch timber support columns + overhead lintel beam + sloped porch roof
    for px in (-6.8, -3.6, -1.6, 1.6, 3.6, 6.8):
        _add_box(bm, (px, -6.05, 2.55), (0.26, 0.26, 3.4), M["cedar"])
    _add_box(bm, (0.0, -6.05, 4.22), (14.2, 0.30, 0.30), M["cedar"])
    # Porch shed roof overhanging deck
    _add_box(bm, (0.0, -4.65, 4.72), (14.8, 4.2, 0.22), M["shingles"], rot_euler=(0.24, 0.0, 0.0))

    # Porch railings (left & right of entry stairs)
    for rx_c, r_len in ((-4.2, 5.2), (4.2, 5.2)):
        _add_box(bm, (rx_c, -6.05, 1.82), (r_len, 0.12, 0.10), M["cedar"])
        _add_box(bm, (rx_c, -6.05, 1.15), (r_len, 0.10, 0.08), M["cedar"])
        for bi in range(9):
            bx = rx_c - r_len * 0.46 + (bi / 8.0) * r_len * 0.92
            _add_box(bm, (bx, -6.05, 1.48), (0.06, 0.06, 0.68), M["weathered_wood"])

    # 5. Grand Pitched Cedar-Shingle Gable Roof over Main Lodge
    _add_gable_roof(
        bm, cx=0.0, cy=body_y, eave_z=4.85,
        width_x=13.8, length_y=8.6, ridge_h=3.8,
        overhang=1.15, thickness=0.26,
        roof_mat=M["shingles"], gable_mat=M["cedar"], beam_mat=M["weathered_wood"],
    )

    # 6. Towering River-Stone Fireplace Chimney on Right Side (+X = 7.1m)
    _add_box(bm, (7.15, body_y + 0.6, 2.6), (1.75, 2.35, 5.6), M["stone"])
    _add_box(bm, (7.15, body_y + 0.6, 7.2), (1.25, 1.65, 4.4), M["stone"])
    _add_box(bm, (7.15, body_y + 0.6, 9.55), (1.45, 1.85, 0.24), M["iron"])  # Chimney cap

    bm.to_mesh(mesh)
    bm.free()

    lodge_obj = bpy.data.objects.new("RedwoodLodge", mesh)
    lodge_obj.location = (lx, ly, lz)
    collection.objects.link(lodge_obj)

    # Warm glowing practical porch & interior hearth lights (rich warm glow without blowing out cedar wood!)
    _add_animated_warm_light(collection, "LodgePorchLight_L", (lx - 3.6, ly - 5.2, lz + 3.85), 110.0, 520.0, 1500.0, 0.35, total_frames)
    _add_animated_warm_light(collection, "LodgePorchLight_R", (lx + 3.6, ly - 5.2, lz + 3.85), 110.0, 520.0, 1500.0, 0.35, total_frames)
    _add_animated_warm_light(collection, "LodgeEntryGlow",    (lx,       ly - 4.4, lz + 2.8),   80.0, 380.0, 1200.0, 0.55, total_frames)

    return lodge_obj


def _build_timber_barn(
    collection: bpy.types.Collection,
    arch_mats: dict[str, bpy.types.Material],
    pos_xy: tuple[float, float],
    total_frames: int,
) -> bpy.types.Object:
    """Build a weathered Pacific-Northwest timber workshop/barn with standing-seam metal roof & loft glow."""
    bx, by = pos_xy
    bz = terrain_height(bx, by)

    mesh = bpy.data.meshes.new("TimberWorkshopBarn_Mesh")
    mat_keys = ["weathered_wood", "cedar", "metal_roof", "stone", "window", "iron"]
    for k in mat_keys:
        mesh.materials.append(arch_mats[k])
    M = {k: i for i, k in enumerate(mat_keys)}

    bm = bmesh.new()

    # Stone foundation & weathered timber barn walls (10.5m x 8.0m)
    _add_box(bm, (0.0, 0.0, -0.35), (10.8, 8.4, 1.9), M["stone"])
    _add_box(bm, (0.0, 0.0, 2.55), (10.2, 7.8, 3.9), M["weathered_wood"])

    # Vertical board-and-batten timber trim ribs
    for x in (-5.12, -2.55, 0.0, 2.55, 5.12):
        _add_box(bm, (x, -3.92, 2.55), (0.18, 0.14, 3.95), M["cedar"])
        _add_box(bm, (x,  3.92, 2.55), (0.18, 0.14, 3.95), M["cedar"])

    # Double sliding cross-braced barn doors facing clearing
    for dx in (-1.35, 1.35):
        _add_box(bm, (dx, -3.98, 1.95), (2.55, 0.16, 3.1), M["cedar"])
        _add_box(bm, (dx, -4.08, 1.95), (2.4, 0.08, 0.14), M["iron"], rot_euler=(0.0, 0.72, 0.0))
        _add_box(bm, (dx, -4.08, 1.95), (2.4, 0.08, 0.14), M["iron"], rot_euler=(0.0, -0.72, 0.0))

    # Glowing warm hayloft window + side workshop windows
    _add_box(bm, (0.0, -3.94, 5.45), (2.1, 0.14, 1.45), M["window"])
    _add_box(bm, (0.0, -3.98, 5.45), (0.10, 0.16, 1.55), M["iron"])
    for wy in (-1.6, 1.6):
        _add_box(bm, (5.14, wy, 2.4), (0.14, 1.7, 1.4), M["window"])

    # Standing-seam metal gable roof + classic ventilation cupola
    _add_gable_roof(
        bm, cx=0.0, cy=0.0, eave_z=4.5,
        width_x=10.4, length_y=8.0, ridge_h=3.2,
        overhang=0.85, thickness=0.20,
        roof_mat=M["metal_roof"], gable_mat=M["weathered_wood"], beam_mat=M["cedar"],
    )
    # Roof cupola
    _add_box(bm, (0.0, 0.0, 8.05), (1.7, 1.7, 1.15), M["weathered_wood"])
    _add_box(bm, (0.0, 0.0, 8.75), (2.1, 2.1, 0.22), M["metal_roof"])

    bm.to_mesh(mesh)
    bm.free()

    barn_obj = bpy.data.objects.new("TimberWorkshopBarn", mesh)
    barn_obj.location = (bx, by, bz)
    barn_obj.rotation_euler = (0.0, 0.0, -0.52)  # Angled naturally toward the lodge clearing
    collection.objects.link(barn_obj)

    _add_animated_warm_light(collection, "BarnSconceLight", (bx + 2.4, by - 3.6, bz + 3.6), 350.0, 2200.0, 4800.0, 0.35, total_frames)
    return barn_obj


def _build_fire_lookout_tower(
    collection: bpy.types.Collection,
    arch_mats: dict[str, bpy.types.Material],
    pos_xy: tuple[float, float],
    total_frames: int,
) -> bpy.types.Object:
    """Build an iconic 15m Pacific-Northwest ridge fire-lookout watchtower overlooking the 100-acre canopy."""
    tx, ty = pos_xy
    tz = terrain_height(tx, ty)

    mesh = bpy.data.meshes.new("FireLookoutTower_Mesh")
    mat_keys = ["weathered_wood", "cedar", "metal_roof", "stone", "window", "iron"]
    for k in mat_keys:
        mesh.materials.append(arch_mats[k])
    M = {k: i for i, k in enumerate(mat_keys)}

    bm = bmesh.new()

    tower_h = 11.5
    base_hw = 2.65
    top_hw = 1.95

    # 4 concrete/stone footing piers + 4 battered timber stilt legs tapering up to observation platform
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            _add_box(bm, (sx * base_hw, sy * base_hw, -0.2), (0.85, 0.85, 1.8), M["stone"])
            p0 = Vector((sx * base_hw, sy * base_hw, 0.2))
            p1 = Vector((sx * top_hw, sy * top_hw, tower_h))
            mid = (p0 + p1) * 0.5
            vec = p1 - p0
            q = vec.normalized().to_track_quat("Z", "Y").to_euler("XYZ")
            _add_box(bm, tuple(mid), (0.32, 0.32, vec.length), M["weathered_wood"], rot_euler=tuple(q))

    # 3 tiers of horizontal girts & diagonal X-bracing across all 4 tower faces
    tiers = 3
    for ti in range(tiers):
        z0 = 0.5 + (ti / tiers) * (tower_h - 0.8)
        z1 = 0.5 + ((ti + 1) / tiers) * (tower_h - 0.8)
        w0 = base_hw + (top_hw - base_hw) * (z0 / tower_h)
        w1 = base_hw + (top_hw - base_hw) * (z1 / tower_h)

        # Horizontal perimeter beams at z1
        _add_box(bm, (0.0, -w1, z1), (w1 * 2.0, 0.20, 0.22), M["weathered_wood"])
        _add_box(bm, (0.0,  w1, z1), (w1 * 2.0, 0.20, 0.22), M["weathered_wood"])
        _add_box(bm, (-w1, 0.0, z1), (0.20, w1 * 2.0, 0.22), M["weathered_wood"])
        _add_box(bm, ( w1, 0.0, z1), (0.20, w1 * 2.0, 0.22), M["weathered_wood"])

        # X-bracing diagonals on front/back & left/right bays
        for side in (-1.0, 1.0):
            for diag in (-1.0, 1.0):
                a = Vector((diag * w0, side * w0, z0))
                b = Vector((-diag * w1, side * w1, z1))
                v = b - a
                q = v.normalized().to_track_quat("Z", "Y").to_euler("XYZ")
                _add_box(bm, tuple((a + b) * 0.5), (0.14, 0.14, v.length), M["weathered_wood"], rot_euler=tuple(q))

                a2 = Vector((side * w0, diag * w0, z0))
                b2 = Vector((side * w1, -diag * w1, z1))
                v2 = b2 - a2
                q2 = v2.normalized().to_track_quat("Z", "Y").to_euler("XYZ")
                _add_box(bm, tuple((a2 + b2) * 0.5), (0.14, 0.14, v2.length), M["weathered_wood"], rot_euler=tuple(q2))

    # Wrap-around wooden observation catwalk deck & safety railing at z = tower_h
    cat_w = 6.2
    _add_box(bm, (0.0, 0.0, tower_h + 0.15), (cat_w, cat_w, 0.30), M["cedar"])
    for side in (-1.0, 1.0):
        _add_box(bm, (0.0, side * (cat_w * 0.49), tower_h + 1.25), (cat_w, 0.10, 0.10), M["cedar"])
        _add_box(bm, (side * (cat_w * 0.49), 0.0, tower_h + 1.25), (0.10, cat_w, 0.10), M["cedar"])
        for k in (-2.9, -1.5, 0.0, 1.5, 2.9):
            _add_box(bm, (k, side * (cat_w * 0.49), tower_h + 0.72), (0.10, 0.10, 1.05), M["weathered_wood"])
            _add_box(bm, (side * (cat_w * 0.49), k, tower_h + 0.72), (0.10, 0.10, 1.05), M["weathered_wood"])

    # 360-degree glass-walled Lookout Cab (4.2m x 4.2m) sitting on the catwalk
    cab_z0 = tower_h + 0.30
    _add_box(bm, (0.0, 0.0, cab_z0 + 0.55), (4.2, 4.2, 1.1), M["cedar"])     # Lower wainscoting wall
    _add_box(bm, (0.0, 0.0, cab_z0 + 1.85), (4.05, 4.05, 1.55), M["window"]) # 360° glowing lookout windows!
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            _add_box(bm, (sx * 2.08, sy * 2.08, cab_z0 + 1.55), (0.20, 0.20, 3.1), M["iron"])

    # Wide overhanging pyramidal metal lookout roof
    roof_z = cab_z0 + 2.75
    _add_box(bm, (0.0, 0.0, roof_z), (6.4, 6.4, 0.24), M["metal_roof"])
    _add_box(bm, (0.0, 0.0, roof_z + 0.55), (4.5, 4.5, 0.85), M["metal_roof"])
    _add_box(bm, (0.0, 0.0, roof_z + 1.15), (2.4, 2.4, 0.55), M["metal_roof"])
    _add_box(bm, (0.0, 0.0, roof_z + 1.55), (0.8, 0.8, 0.35), M["iron"])

    bm.to_mesh(mesh)
    bm.free()

    tower_obj = bpy.data.objects.new("FireLookoutTower", mesh)
    tower_obj.location = (tx, ty, tz)
    tower_obj.rotation_euler = (0.0, 0.0, -0.35)
    collection.objects.link(tower_obj)

    # Warm glowing interior lookout beacon visible across the entire 100-acre estate at sunset/twilight!
    _add_animated_warm_light(
        collection, "LookoutTowerBeacon",
        (tx, ty, tz + cab_z0 + 2.0),
        1200.0, 9500.0, 24000.0, 0.8, total_frames,
    )
    return tower_obj


def _build_creek_footbridge(
    collection: bpy.types.Collection,
    arch_mats: dict[str, bpy.types.Material],
    pos_xy: tuple[float, float],
    total_frames: int,
) -> bpy.types.Object:
    """Build an arched timber footbridge spanning the meandering valley creek along the trail."""
    bx, by = pos_xy
    bz = WATER_LEVEL_Z + 1.25

    mesh = bpy.data.meshes.new("CreekFootbridge_Mesh")
    mat_keys = ["weathered_wood", "cedar", "stone", "iron", "window"]
    for k in mat_keys:
        mesh.materials.append(arch_mats[k])
    M = {k: i for i, k in enumerate(mat_keys)}

    bm = bmesh.new()

    span = 14.4
    width = 3.2
    arch_h = 0.85
    planks = 28

    # Stone abutments at both ends of the creek crossing
    for sy in (-1.0, 1.0):
        _add_box(bm, (0.0, sy * (span * 0.5 + 0.6), -0.9), (width + 0.8, 1.8, 2.4), M["stone"])

    # Arched timber deck planks + twin structural timber stringers
    for i in range(planks):
        u = (i + 0.5) / planks
        py = (u - 0.5) * span
        pz = math.sin(u * math.pi) * arch_h
        slope = math.cos(u * math.pi) * arch_h * (math.pi / span)
        _add_box(bm, (0.0, py, pz), (width, (span / planks) * 0.88, 0.14), M["weathered_wood"], rot_euler=(slope, 0.0, 0.0))

    # Timber railing posts & curved handrails along left and right sides
    posts = 8
    for sx in (-1.0, 1.0):
        rx = sx * (width * 0.46)
        for pi in range(posts):
            u = pi / (posts - 1)
            py = (u - 0.5) * (span - 0.6)
            pz = math.sin(u * math.pi) * arch_h
            _add_box(bm, (rx, py, pz + 0.55), (0.14, 0.14, 1.15), M["cedar"])
            if pi < posts - 1:
                u2 = (pi + 1) / (posts - 1)
                py2 = (u2 - 0.5) * (span - 0.6)
                pz2 = math.sin(u2 * math.pi) * arch_h
                seg_l = math.hypot(py2 - py, pz2 - pz)
                ang = math.atan2(pz2 - pz, py2 - py)
                _add_box(bm, (rx, (py + py2) * 0.5, (pz + pz2) * 0.5 + 1.08), (0.12, seg_l + 0.08, 0.10), M["cedar"], rot_euler=(ang, 0.0, 0.0))
                _add_box(bm, (rx, (py + py2) * 0.5, (pz + pz2) * 0.5 + 0.55), (0.08, seg_l + 0.08, 0.08), M["weathered_wood"], rot_euler=(ang, 0.0, 0.0))

        # Bridge entrance lantern caps on north & south corner posts
        for sy in (-1.0, 1.0):
            ly_p = sy * (span * 0.5 - 0.3)
            _add_box(bm, (rx, ly_p, 1.26), (0.20, 0.20, 0.26), M["window"])
            _add_box(bm, (rx, ly_p, 1.42), (0.28, 0.28, 0.08), M["iron"])

    bm.to_mesh(mesh)
    bm.free()

    bridge_obj = bpy.data.objects.new("CreekFootbridge", mesh)
    bridge_obj.location = (bx, by, bz)
    collection.objects.link(bridge_obj)

    # Warm bridge entrance lanterns glowing over the reflective creek water
    _add_animated_warm_light(collection, "BridgeLantern_N", (bx + 1.4, by + 6.8, bz + 1.45), 180.0, 1100.0, 2800.0, 0.25, total_frames)
    _add_animated_warm_light(collection, "BridgeLantern_S", (bx - 1.4, by - 6.8, bz + 1.45), 180.0, 1100.0, 2800.0, 0.25, total_frames)
    return bridge_obj


def build_estate_buildings(
    collection: bpy.types.Collection,
    arch_mats: dict[str, bpy.types.Material],
    total_frames: int = 720,
) -> dict[str, bpy.types.Object]:
    """Generate all procedural Pacific-Northwest timber structures across the 100-acre estate."""
    lodge = _build_redwood_lodge(collection, arch_mats, config.LODGE_POS, total_frames)
    barn = _build_timber_barn(collection, arch_mats, config.BARN_POS, total_frames)
    tower = _build_fire_lookout_tower(collection, arch_mats, config.TOWER_POS, total_frames)
    bridge = _build_creek_footbridge(collection, arch_mats, config.BRIDGE_POS, total_frames)
    return {"lodge": lodge, "barn": barn, "tower": tower, "bridge": bridge}
