"""100-acre (636m x 636m) displaced forest terrain, meandering reflective creek water, boulders, and nurse logs."""

import math
import random
import bpy
import bmesh
from mathutils import Vector

import config
from scene.math_utils import (
    terrain_height,
    trail_center_x,
    trail_distance,
    creek_center_y,
    creek_distance,
    lodge_clearing_factor,
    barn_clearing_factor,
    smoothstep,
    fbm2,
    WATER_LEVEL_Z,
)


def build_terrain(
    collection: bpy.types.Collection,
    floor_mat: bpy.types.Material,
    rock_mat: bpy.types.Material,
    bark_mat: bpy.types.Material,
    water_mat: bpy.types.Material,
    seed: int = 20261223,
    rock_count: int = 160,
) -> bpy.types.Object:
    """Create a true 100-acre (636m x 636m) displaced forest terrain with non-uniform high center density,
    meandering reflective valley creek, mossy boulders, and fallen nurse logs."""
    rng = random.Random(seed + 101)

    # 210x210 non-uniform grid: high vertex resolution (~1.1m) across the central 140m lodge/trail/creek zone,
    # stretching smoothly out to the full 636m x 636m (100.00-acre!) perimeter ridges!
    grid_n = 210
    half = config.HALF_PLOT

    def warp_coord(u: float) -> float:
        # u in [-1, 1]: denser near 0 (central estate), smoothly expands to +/- 318m
        s = 1.0 if u >= 0.0 else -1.0
        a = abs(u)
        return s * half * (0.42 * a + 0.58 * (a ** 1.85))

    mesh = bpy.data.meshes.new("ForestEstate100Acre_Mesh")
    bm = bmesh.new()

    verts_grid = []
    for iy in range(grid_n + 1):
        row = []
        v = (iy / grid_n) * 2.0 - 1.0
        y = warp_coord(v)
        for ix in range(grid_n + 1):
            u = (ix / grid_n) * 2.0 - 1.0
            x = warp_coord(u)
            z = terrain_height(x, y)
            row.append(bm.verts.new((x, y, z)))
        verts_grid.append(row)

    bm.verts.ensure_lookup_table()
    for iy in range(grid_n):
        for ix in range(grid_n):
            f = bm.faces.new((
                verts_grid[iy][ix],
                verts_grid[iy][ix + 1],
                verts_grid[iy + 1][ix + 1],
                verts_grid[iy + 1][ix],
            ))
            f.smooth = True

    bm.to_mesh(mesh)
    bm.free()

    # Paint TrailMask attribute (worn dirt trail, gravel clearing yard, and sandy/pebbled creek banks)
    color_attr = mesh.color_attributes.new(name="TrailMask", type="FLOAT_COLOR", domain="POINT")
    for idx, v in enumerate(mesh.vertices):
        x, y = v.co.x, v.co.y
        td = trail_distance(x, y)
        cd = creek_distance(x, y)
        road_m = 1.0 - smoothstep(1.2, 3.0, td) if (-105.0 < y < 40.0) else 0.0
        yard_m = max(lodge_clearing_factor(x, y) * 0.55, barn_clearing_factor(x, y) * 0.65)
        bank_m = 1.0 - smoothstep(2.5, 5.8, cd)
        mask = min(1.0, max(road_m, yard_m, bank_m))
        color_attr.data[idx].color = (mask, mask, mask, 1.0)

    floor_obj = bpy.data.objects.new("ForestEstate_100Acres", mesh)
    floor_obj.data.materials.append(floor_mat)
    collection.objects.link(floor_obj)

    # --- Reflective Valley Creek Water Ribbon following creek_center_y(x) across all 636m ---
    wmesh = bpy.data.meshes.new("ValleyCreek_WaterMesh")
    wbm = bmesh.new()
    w_segs = 140
    w_half_width = 7.8
    prev_l = prev_r = None
    for i in range(w_segs + 1):
        x = -half + (i / w_segs) * config.PLOT_SIZE_M
        cy = creek_center_y(x)
        vl = wbm.verts.new((x, cy - w_half_width, WATER_LEVEL_Z))
        vr = wbm.verts.new((x, cy + w_half_width, WATER_LEVEL_Z))
        if prev_l is not None:
            f = wbm.faces.new((prev_l, vl, vr, prev_r))
            f.smooth = True
        prev_l, prev_r = vl, vr
    wbm.to_mesh(wmesh)
    wbm.free()
    wmesh.materials.append(water_mat)
    water_obj = bpy.data.objects.new("ValleyCreek_Water", wmesh)
    collection.objects.link(water_obj)

    # --- Procedural Mossy Granite Boulders along creek banks, trail & clearings ---
    rock_meshes = []
    for proto_idx in range(4):
        rm = bpy.data.meshes.new(f"RockProto_{proto_idx}")
        rbm = bmesh.new()
        bmesh.ops.create_icosphere(rbm, subdivisions=3, radius=1.0)
        sx = rng.uniform(0.75, 1.35)
        sy = rng.uniform(0.75, 1.35)
        sz = rng.uniform(0.45, 0.85)
        ox = rng.uniform(-20.0, 20.0)
        oy = rng.uniform(-20.0, 20.0)
        for v in rbm.verts:
            p = v.co
            n = fbm2(p.x * 1.8 + ox, p.y * 1.8 + oy + p.z * 1.3, 3)
            disp = 0.78 + n * 0.44
            v.co = Vector((p.x * sx * disp, p.y * sy * disp, p.z * sz * disp))
        for f in rbm.faces:
            f.smooth = True
        rbm.to_mesh(rm)
        rbm.free()
        rm.materials.append(rock_mat)
        rock_meshes.append(rm)

    for i in range(rock_count):
        if i < int(rock_count * 0.45):
            # Line the meandering creek banks with smooth river boulders!
            rx = rng.uniform(-90.0, 90.0)
            side = -1.0 if (i % 2 == 0) else 1.0
            ry = creek_center_y(rx) + side * rng.uniform(3.0, 7.2)
            if abs(rx) < 3.0:
                rx += 4.5
        elif i < int(rock_count * 0.80):
            # Cluster along trailside banks approaching the lodge
            ry = rng.uniform(-62.0, 28.0)
            side = -1.0 if (i % 2 == 0) else 1.0
            rx = trail_center_x(ry) + side * rng.uniform(2.1, 10.5)
        else:
            # Perimeter around lodge clearing & barn
            ang = rng.uniform(0.0, math.tau)
            rad = rng.uniform(13.5, 24.0)
            rx = math.cos(ang) * rad
            ry = 12.0 + math.sin(ang) * rad

        rz = terrain_height(rx, ry) - rng.uniform(0.08, 0.22)
        rm = rock_meshes[i % len(rock_meshes)]
        robj = bpy.data.objects.new(f"MossyRock_{i:03d}", rm)
        robj.location = (rx, ry, rz)
        sc = rng.uniform(0.24, 0.92)
        robj.scale = (sc, sc * rng.uniform(0.8, 1.25), sc * rng.uniform(0.65, 1.15))
        robj.rotation_euler = (rng.uniform(-0.2, 0.2), rng.uniform(-0.2, 0.2), rng.uniform(0, math.tau))
        collection.objects.link(robj)

    # --- Fallen Mossy Redwood Nurse Logs ---
    log_specs = [
        (-5.2, -38.0, 7.5, 0.48, 0.35),
        ( 6.4, -10.5, 8.2, 0.54, -0.42),
        (-9.5,  -4.0, 7.0, 0.46, 0.22),
        (14.0,   4.5, 8.5, 0.52, -0.58),
    ]
    for li, (lx, ly, length, rad, yaw) in enumerate(log_specs):
        lz = terrain_height(lx, ly) + rad * 0.42
        lm = bpy.data.meshes.new(f"NurseLog_{li}")
        lbm = bmesh.new()
        rings, segs = 12, 12
        ring_verts = []
        for ir in range(rings + 1):
            t = ir / rings
            pos_x = (t - 0.5) * length
            r_cur = rad * (1.0 - 0.18 * t)
            ring = []
            for iseg in range(segs):
                a = (iseg / segs) * math.tau
                flute = 1.0 + 0.08 * math.cos(a * 6.0 + t * 3.0)
                ring.append(lbm.verts.new((pos_x, math.cos(a) * r_cur * flute, math.sin(a) * r_cur * flute)))
            ring_verts.append(ring)
        for ir in range(rings):
            for iseg in range(segs):
                nxt = (iseg + 1) % segs
                f = lbm.faces.new((ring_verts[ir][iseg], ring_verts[ir][nxt], ring_verts[ir + 1][nxt], ring_verts[ir + 1][iseg]))
                f.smooth = True
        lbm.to_mesh(lm)
        lbm.free()
        lm.materials.append(bark_mat)
        lobj = bpy.data.objects.new(f"NurseLog_{li}", lm)
        lobj.location = (lx, ly, lz)
        lobj.rotation_euler = (0.04, 0.05, yaw)
        collection.objects.link(lobj)

    return floor_obj
