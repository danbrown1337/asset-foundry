"""Procedural 3D Pacific-Northwest sword ferns lining the creek banks, approach trail, and lodge clearing."""

import math
import random
import bpy
import bmesh
from mathutils import Vector, Euler

from scene.math_utils import (
    terrain_height,
    trail_center_x,
    trail_distance,
    creek_center_y,
    creek_distance,
)


def _build_fern_clump_prototype(name: str, fern_mat: bpy.types.Material, seed: int) -> bpy.types.Mesh:
    """Create a 3D arching sword-fern rosette with 9 curved fronds and tapered 3D leaflets."""
    rng = random.Random(seed)
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()

    num_fronds = 9
    for fi in range(num_fronds):
        yaw = (fi / num_fronds) * math.tau + rng.uniform(-0.22, 0.22)
        frond_len = rng.uniform(0.88, 1.48)
        arch_lift = rng.uniform(0.45, 0.78)
        rot_z = Euler((0.0, 0.0, yaw), "XYZ").to_matrix()

        pinna_pairs = 15
        for p in range(1, pinna_pairs):
            t = p / pinna_pairs
            reach = t * frond_len
            z = (math.sin(t * 2.15) * arch_lift - 0.24 * t * t) * frond_len
            env = math.sin(pow(t, 0.68) * math.pi)
            pin_len = 0.21 * frond_len * env
            pin_w = 0.026 * frond_len * (0.65 + 0.45 * env)

            for side in (-1.0, 1.0):
                base_a = rot_z @ Vector((0.0, reach - pin_w, z))
                base_b = rot_z @ Vector((0.0, reach + pin_w, z))
                mid_a = rot_z @ Vector((side * pin_len * 0.55, reach - pin_w * 0.65 + pin_len * 0.14, z + pin_len * 0.10))
                mid_b = rot_z @ Vector((side * pin_len * 0.55, reach + pin_w * 0.65 + pin_len * 0.14, z + pin_len * 0.10))
                tip = rot_z @ Vector((side * pin_len, reach + pin_len * 0.25, z + pin_len * 0.04))

                va = bm.verts.new(base_a)
                vb = bm.verts.new(base_b)
                ma = bm.verts.new(mid_a)
                mb = bm.verts.new(mid_b)
                vt = bm.verts.new(tip)

                f1 = bm.faces.new((va, vb, mb, ma) if side > 0 else (vb, va, ma, mb))
                f2 = bm.faces.new((ma, mb, vt) if side > 0 else (mb, ma, vt))
                f1.smooth = True
                f2.smooth = True

    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(fern_mat)
    return mesh


def build_undergrowth(
    collection: bpy.types.Collection,
    fern_mat: bpy.types.Material,
    seed: int = 20261223,
    fern_clusters: int = 340,
    total_frames: int = 720,
    fps: int = 24,
) -> None:
    """Populate 340 wind-animated sword-fern clumps along the creek, approach trail, and lodge perimeter."""
    rng = random.Random(seed + 505)
    prototypes = [
        _build_fern_clump_prototype(f"SwordFernProto_{i}", fern_mat, seed + 600 + i * 31)
        for i in range(4)
    ]

    wind_frames = list(range(1, total_frames + 1, 24))
    if wind_frames[-1] != total_frames:
        wind_frames.append(total_frames)

    for i in range(fern_clusters):
        animate_wind = False
        if i < int(fern_clusters * 0.50):
            # Lush fern beds framing both sides of the approach trail (-65m..+4m)
            fy = rng.uniform(-64.0, 4.0)
            side = -1.0 if (i % 2 == 0) else 1.0
            offset = 1.9 + pow(rng.random(), 0.72) * 7.5
            fx = trail_center_x(fy) + side * offset
            if creek_distance(fx, fy) < 4.5:
                fy += 6.0 if fy > -24.0 else -6.0
            animate_wind = True
        elif i < int(fern_clusters * 0.78):
            # Lush riverside ferns lining the meandering creek banks!
            fx = rng.uniform(-65.0, 65.0)
            side = -1.0 if (i % 2 == 0) else 1.0
            fy = creek_center_y(fx) + side * rng.uniform(4.2, 8.8)
            if abs(fx) < 3.2:
                fx += 5.0
            animate_wind = abs(fx) < 28.0
        else:
            # Framing the sunlit perimeter of the Timber Lodge & Barn clearings
            ang = rng.uniform(0.0, math.tau)
            rad = rng.uniform(11.5, 22.0)
            fx = math.cos(ang) * rad
            fy = 12.0 + math.sin(ang) * rad
            if trail_distance(fx, fy) < 2.2:
                fx += 3.2

        fz = terrain_height(fx, fy) - 0.04
        proto = prototypes[i % len(prototypes)]
        fobj = bpy.data.objects.new(f"SwordFern_{i:03d}", proto)
        fobj.location = (fx, fy, fz)
        sc = rng.uniform(0.72, 1.38)
        fobj.scale = (sc, sc, sc * rng.uniform(0.85, 1.18))
        base_rx = rng.uniform(-0.1, 0.1)
        base_ry = rng.uniform(-0.1, 0.1)
        base_rz = rng.uniform(0.0, math.tau)
        fobj.rotation_euler = (base_rx, base_ry, base_rz)
        collection.objects.link(fobj)

        if animate_wind:
            phase = fx * 0.32 + fy * 0.21 + rng.uniform(0.0, math.tau)
            amp = rng.uniform(0.025, 0.052)
            for fr in wind_frames:
                t_s = (fr - 1) / float(fps)
                gust = math.sin(t_s * 1.1 + phase) + 0.35 * math.sin(t_s * 2.2 + phase * 1.6)
                fobj.rotation_euler = (base_rx + gust * amp, base_ry + gust * amp * 0.6, base_rz)
                fobj.keyframe_insert(data_path="rotation_euler", frame=fr)
