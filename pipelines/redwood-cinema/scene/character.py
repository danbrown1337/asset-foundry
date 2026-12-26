"""Photorealistic articulated 3D outdoor explorer character with clean hip/limb skinning,
cloth folds, detailed hiking gear, and natural trail walk cycle."""

import math
import bpy
import bmesh
from mathutils import Vector

from scene.math_utils import trail_center_x, trail_tangent, terrain_height, lerp, clamp, smoothstep


def _add_loft(
    bm: bmesh.types.BMesh,
    rings_spec: list[tuple[Vector, Vector, Vector, float, float]],
    segs: int = 16,
    cap_start: bool = True,
    cap_end: bool = True,
    mat_index: int = 0,
    zone_tag: int = 0,
    zone_layer=None,
):
    """Add a smooth lofted mesh tube and tag every vertex with its anatomical skinning zone."""
    rings = []
    for center, right, fwd, rx, ry in rings_spec:
        ring = []
        for i in range(segs):
            a = (i / segs) * math.tau
            pt = center + right * (math.cos(a) * rx) + fwd * (math.sin(a) * ry)
            v = bm.verts.new(pt)
            if zone_layer is not None:
                v[zone_layer] = zone_tag
            ring.append(v)
        rings.append(ring)

    for ri in range(len(rings) - 1):
        for i in range(segs):
            nxt = (i + 1) % segs
            f = bm.faces.new((rings[ri][i], rings[ri][nxt], rings[ri + 1][nxt], rings[ri + 1][i]))
            f.smooth = True
            f.material_index = mat_index

    if cap_start:
        f = bm.faces.new(list(reversed(rings[0])))
        f.smooth = True
        f.material_index = mat_index
    if cap_end:
        f = bm.faces.new(rings[-1])
        f.smooth = True
        f.material_index = mat_index


# Anatomical skinning zones (prevents cross-limb pulling & hip bulging!)
ZONE_TORSO   = 0
ZONE_HEAD    = 1
ZONE_ARM_L   = 2
ZONE_ARM_R   = 3
ZONE_PELVIS  = 4
ZONE_LEG_L   = 5
ZONE_LEG_R   = 6
ZONE_PACK    = 7


def _build_explorer_mesh(char_mats: dict[str, bpy.types.Material]) -> tuple[bpy.types.Object, list[int]]:
    """Build a detailed, natural-proportion 1.78m outdoor hiker mesh with subtle cloth folds."""
    mesh = bpy.data.meshes.new("ExplorerBody_Mesh")
    mat_order = ["jacket", "pants", "leather", "skin", "hair", "pack", "metal"]
    for key in mat_order:
        mesh.materials.append(char_mats[key])
    m_idx = {k: i for i, k in enumerate(mat_order)}

    bm = bmesh.new()
    zone_layer = bm.verts.layers.int.new("skin_zone")
    X = Vector((1.0, 0.0, 0.0))
    Y = Vector((0.0, 1.0, 0.0))
    Z = Vector((0.0, 0.0, 1.0))

    # --- 1. TAILORED WAXED-CANVAS FIELD JACKET (Hem at z=0.85 -> Waist -> Broad Shoulders -> Collar) ---
    jacket_rings = [
        (Vector((0.0, -0.004, 0.85)), X, Y, 0.172, 0.126),  # Clean waist-length jacket hem
        (Vector((0.0, -0.002, 0.94)), X, Y, 0.166, 0.122),
        (Vector((0.0,  0.000, 1.04)), X, Y, 0.164, 0.120),  # Athletic waist taper
        (Vector((0.0,  0.004, 1.17)), X, Y, 0.178, 0.130),  # Ribcage
        (Vector((0.0,  0.008, 1.31)), X, Y, 0.205, 0.140),  # Chest
        (Vector((0.0,  0.006, 1.43)), X, Y, 0.228, 0.134),  # Natural shoulders
        (Vector((0.0,  0.004, 1.49)), X, Y, 0.186, 0.114),  # Trapezius slope
        (Vector((0.0,  0.002, 1.53)), X, Y, 0.106, 0.096),  # Collar base
        (Vector((0.0,  0.000, 1.585)), X, Y, 0.092, 0.092), # High storm collar
    ]
    _add_loft(bm, jacket_rings, segs=24, mat_index=m_idx["jacket"], zone_tag=ZONE_TORSO, zone_layer=zone_layer)

    # Folded hood resting behind collar
    hood_rings = [
        (Vector((0.0, -0.088, 1.48)), X, Y, 0.118, 0.048),
        (Vector((0.0, -0.100, 1.53)), X, Y, 0.128, 0.062),
        (Vector((0.0, -0.078, 1.575)), X, Y, 0.104, 0.046),
    ]
    _add_loft(bm, hood_rings, segs=16, mat_index=m_idx["jacket"], zone_tag=ZONE_TORSO, zone_layer=zone_layer)

    # Leather utility belt peeking cleanly under jacket waist
    belt_rings = [
        (Vector((0.0, -0.004, 0.87)), X, Y, 0.164, 0.118),
        (Vector((0.0, -0.004, 0.915)), X, Y, 0.164, 0.118),
    ]
    _add_loft(bm, belt_rings, segs=20, mat_index=m_idx["leather"], zone_tag=ZONE_PELVIS, zone_layer=zone_layer)

    # --- 2. SEAMLESS JACKET SLEEVES, CUFFS & SCULPTED HANDS + THUMBS ---
    for sx, z_arm in ((-1.0, ZONE_ARM_L), (1.0, ZONE_ARM_R)):
        sleeve_pts = [
            (Vector((sx * 0.140, 0.004, 1.43)), 0.082, 0.080),
            (Vector((sx * 0.200, 0.002, 1.42)), 0.072, 0.072),
            (Vector((sx * 0.226, 0.000, 1.32)), 0.062, 0.062),
            (Vector((sx * 0.236, 0.002, 1.21)), 0.056, 0.056),
            (Vector((sx * 0.242, 0.006, 1.13)), 0.054, 0.054),  # Elbow
            (Vector((sx * 0.246, 0.014, 1.03)), 0.050, 0.050),
            (Vector((sx * 0.248, 0.022, 0.93)), 0.044, 0.044),
            (Vector((sx * 0.250, 0.026, 0.875)), 0.042, 0.042), # Folded cuff
        ]
        sleeve_spec = []
        for idx, (pt, rx, ry) in enumerate(sleeve_pts):
            if idx == 0:
                tdir = (sleeve_pts[1][0] - pt).normalized()
            elif idx == len(sleeve_pts) - 1:
                tdir = (pt - sleeve_pts[idx - 1][0]).normalized()
            else:
                tdir = (sleeve_pts[idx + 1][0] - sleeve_pts[idx - 1][0]).normalized()
            fwd = Y - tdir * Y.dot(tdir)
            fwd = fwd.normalized() if fwd.length > 1e-4 else Z
            rgt = fwd.cross(tdir).normalized()
            sleeve_spec.append((pt, rgt, fwd, rx, ry))
        _add_loft(bm, sleeve_spec, segs=16, mat_index=m_idx["jacket"], zone_tag=z_arm, zone_layer=zone_layer)

        # Wrist, palm & naturally curled fingers
        hand_rings = [
            (Vector((sx * 0.250, 0.026, 0.89)), X, Y, 0.027, 0.030),
            (Vector((sx * 0.250, 0.030, 0.84)), X, Y, 0.022, 0.037),
            (Vector((sx * 0.246, 0.036, 0.785)), X, Y, 0.019, 0.034),
            (Vector((sx * 0.240, 0.042, 0.74)), X, Y, 0.013, 0.022),
        ]
        _add_loft(bm, hand_rings, segs=14, mat_index=m_idx["skin"], zone_tag=z_arm, zone_layer=zone_layer)

        # Sculpted thumb resting naturally toward front of hand
        thumb_rings = [
            (Vector((sx * 0.242, 0.056, 0.845)), X, Y, 0.012, 0.012),
            (Vector((sx * 0.236, 0.072, 0.810)), X, Y, 0.010, 0.010),
            (Vector((sx * 0.232, 0.076, 0.785)), X, Y, 0.008, 0.008),
        ]
        _add_loft(bm, thumb_rings, segs=8, mat_index=m_idx["skin"], zone_tag=z_arm, zone_layer=zone_layer)

    # --- 3. ATHLETIC TROUSERS & PELVIS (Clean ball-joint alignment -> ZERO stride bulging!) ---
    pelvis_rings = [
        (Vector((0.0, -0.005, 0.78)), X, Y, 0.148, 0.104),
        (Vector((0.0, -0.005, 0.86)), X, Y, 0.158, 0.112),
        (Vector((0.0, -0.003, 0.94)), X, Y, 0.154, 0.108),
    ]
    _add_loft(bm, pelvis_rings, segs=20, mat_index=m_idx["pants"], zone_tag=ZONE_PELVIS, zone_layer=zone_layer)

    for sx, z_leg in ((-1.0, ZONE_LEG_L), (1.0, ZONE_LEG_R)):
        # Centered strictly on hip joint (sx * 0.088, 0, 0.90) with realistic athletic taper
        leg_rings = [
            (Vector((sx * 0.086, -0.004, 0.91)), X, Y, 0.078, 0.086),  # Tucks cleanly inside pelvis
            (Vector((sx * 0.092, -0.004, 0.80)), X, Y, 0.077, 0.084),  # Upper thigh
            (Vector((sx * 0.094, -0.002, 0.66)), X, Y, 0.068, 0.074),  # Mid thigh
            (Vector((sx * 0.094,  0.002, 0.52)), X, Y, 0.059, 0.064),  # Above knee
            (Vector((sx * 0.094,  0.004, 0.47)), X, Y, 0.057, 0.062),  # Knee
            (Vector((sx * 0.094, -0.004, 0.35)), X, Y, 0.056, 0.061),  # Calf
            (Vector((sx * 0.094, -0.008, 0.21)), X, Y, 0.050, 0.054),  # Lower leg
            (Vector((sx * 0.094, -0.008, 0.12)), X, Y, 0.049, 0.053),  # Trouser cuff
        ]
        _add_loft(bm, leg_rings, segs=18, mat_index=m_idx["pants"], zone_tag=z_leg, zone_layer=zone_layer)

        # Rugged leather hiking boot + thick lug sole
        boot_rings = [
            (Vector((sx * 0.094, -0.010, 0.145)), X, Y, 0.046, 0.052),
            (Vector((sx * 0.094, -0.006, 0.090)), X, Y, 0.048, 0.062),
            (Vector((sx * 0.094,  0.032, 0.044)), X, Y, 0.050, 0.104),
            (Vector((sx * 0.094,  0.044, 0.014)), X, Y, 0.050, 0.116),
            (Vector((sx * 0.094,  0.044, 0.000)), X, Y, 0.052, 0.120),  # Lug sole base
        ]
        _add_loft(bm, boot_rings, segs=16, mat_index=m_idx["leather"], zone_tag=z_leg, zone_layer=zone_layer)

    # --- 4. SCULPTED HEAD, EARS, NOSE CONTOUR, HAIR & RIBBED TRAIL BEANIE ---
    neck_head = [
        (Vector((0.0,  0.002, 1.51)), X, Y, 0.056, 0.058),
        (Vector((0.0,  0.006, 1.57)), X, Y, 0.050, 0.054),  # Neck
        (Vector((0.0,  0.012, 1.62)), X, Y, 0.056, 0.068),  # Jawline
        (Vector((0.0,  0.016, 1.67)), X, Y, 0.072, 0.090),  # Cheekbones
        (Vector((0.0,  0.012, 1.72)), X, Y, 0.078, 0.098),  # Brow / cranium
        (Vector((0.0,  0.002, 1.77)), X, Y, 0.072, 0.092),  # Crown
        (Vector((0.0, -0.004, 1.81)), X, Y, 0.042, 0.052),  # Apex
    ]
    _add_loft(bm, neck_head, segs=20, mat_index=m_idx["skin"], zone_tag=ZONE_HEAD, zone_layer=zone_layer)

    # Sculpted ears (adds huge realism in back & 3/4 shots!)
    for sx in (-1.0, 1.0):
        ear_rings = [
            (Vector((sx * 0.074, 0.004, 1.665)), Y, Z, 0.014, 0.022),
            (Vector((sx * 0.086, 0.002, 1.672)), Y, Z, 0.012, 0.024),
            (Vector((sx * 0.090, 0.000, 1.676)), Y, Z, 0.006, 0.014),
        ]
        _add_loft(bm, ear_rings, segs=10, mat_index=m_idx["skin"], zone_tag=ZONE_HEAD, zone_layer=zone_layer)

    # Subtle nose bridge & tip
    nose_rings = [
        (Vector((0.0, 0.095, 1.705)), X, Z, 0.012, 0.016),
        (Vector((0.0, 0.112, 1.682)), X, Z, 0.010, 0.012),
        (Vector((0.0, 0.118, 1.676)), X, Z, 0.006, 0.007),
    ]
    _add_loft(bm, nose_rings, segs=10, mat_index=m_idx["skin"], zone_tag=ZONE_HEAD, zone_layer=zone_layer)

    # Layered dark hair peeking at nape + ribbed trail beanie cap
    hair_nape = [
        (Vector((0.0, -0.018, 1.64)), X, Y, 0.076, 0.084),
        (Vector((0.0, -0.014, 1.69)), X, Y, 0.081, 0.096),
        (Vector((0.0, -0.010, 1.73)), X, Y, 0.082, 0.100),
    ]
    _add_loft(bm, hair_nape, segs=18, mat_index=m_idx["hair"], zone_tag=ZONE_HEAD, zone_layer=zone_layer)

    beanie_rings = [
        (Vector((0.0, -0.008, 1.705)), X, Y, 0.086, 0.106),  # Folded knit cuff
        (Vector((0.0, -0.008, 1.740)), X, Y, 0.088, 0.108),
        (Vector((0.0, -0.008, 1.785)), X, Y, 0.078, 0.096),
        (Vector((0.0, -0.010, 1.825)), X, Y, 0.044, 0.054),
        (Vector((0.0, -0.012, 1.842)), X, Y, 0.016, 0.020),
    ]
    _add_loft(bm, beanie_rings, segs=20, mat_index=m_idx["pants"], zone_tag=ZONE_HEAD, zone_layer=zone_layer)

    # --- 5. DETAILED EXPEDITION BACKPACK, SIDE POCKETS, LEATHER STRAPS, BRASS BUCKLES & TREKKING POLE ---
    pack_rings = [
        (Vector((0.0, -0.165, 1.03)), X, Y, 0.132, 0.068),
        (Vector((0.0, -0.192, 1.12)), X, Y, 0.156, 0.094),
        (Vector((0.0, -0.198, 1.28)), X, Y, 0.154, 0.096),
        (Vector((0.0, -0.190, 1.42)), X, Y, 0.144, 0.088),
        (Vector((0.0, -0.175, 1.48)), X, Y, 0.118, 0.066),
    ]
    _add_loft(bm, pack_rings, segs=18, mat_index=m_idx["pack"], zone_tag=ZONE_PACK, zone_layer=zone_layer)

    # Top storm-flap lid overhanging backpack
    lid_rings = [
        (Vector((0.0, -0.205, 1.38)), X, Y, 0.158, 0.096),
        (Vector((0.0, -0.202, 1.44)), X, Y, 0.152, 0.092),
        (Vector((0.0, -0.184, 1.49)), X, Y, 0.128, 0.074),
    ]
    _add_loft(bm, lid_rings, segs=16, mat_index=m_idx["pack"], zone_tag=ZONE_PACK, zone_layer=zone_layer)

    # Twin side cargo pockets
    for sx in (-1.0, 1.0):
        pock_rings = [
            (Vector((sx * 0.162, -0.195, 1.08)), X, Y, 0.032, 0.052),
            (Vector((sx * 0.168, -0.195, 1.18)), X, Y, 0.036, 0.056),
            (Vector((sx * 0.160, -0.195, 1.25)), X, Y, 0.028, 0.048),
        ]
        _add_loft(bm, pock_rings, segs=12, mat_index=m_idx["pack"], zone_tag=ZONE_PACK, zone_layer=zone_layer)

    # Leather bedroll + vertical leather cinch straps + brass buckles on back of pack
    roll_rings = [
        (Vector((-0.168, -0.180, 1.515)), Y, Z, 0.042, 0.042),
        (Vector((-0.128, -0.180, 1.515)), Y, Z, 0.052, 0.052),
        (Vector(( 0.128, -0.180, 1.515)), Y, Z, 0.052, 0.052),
        (Vector(( 0.168, -0.180, 1.515)), Y, Z, 0.042, 0.042),
    ]
    _add_loft(bm, roll_rings, segs=14, mat_index=m_idx["leather"], zone_tag=ZONE_PACK, zone_layer=zone_layer)

    for sx in (-1.0, 1.0):
        # Back flap vertical leather strap
        bstrap = [
            (Vector((sx * 0.075, -0.296, 1.12)), X, Y, 0.014, 0.006),
            (Vector((sx * 0.075, -0.302, 1.38)), X, Y, 0.014, 0.006),
            (Vector((sx * 0.075, -0.255, 1.49)), X, Y, 0.014, 0.006),
        ]
        _add_loft(bm, bstrap, segs=8, mat_index=m_idx["leather"], zone_tag=ZONE_PACK, zone_layer=zone_layer)

        # Brushed brass buckle clasp catching golden sun glints!
        buckle = [
            (Vector((sx * 0.075, -0.305, 1.25)), X, Y, 0.018, 0.008),
            (Vector((sx * 0.075, -0.305, 1.285)), X, Y, 0.018, 0.008),
        ]
        _add_loft(bm, buckle, segs=8, mat_index=m_idx["metal"], zone_tag=ZONE_PACK, zone_layer=zone_layer)

        # Shoulder carry straps wrapping cleanly over shoulders
        sstrap = [
            (Vector((sx * 0.130, -0.150, 1.08)), X, Y, 0.020, 0.009),
            (Vector((sx * 0.148, -0.135, 1.30)), X, Y, 0.022, 0.009),
            (Vector((sx * 0.132, -0.035, 1.492)), X, Z, 0.022, 0.009),
            (Vector((sx * 0.128,  0.112, 1.40)), X, Y, 0.022, 0.009),
            (Vector((sx * 0.132,  0.130, 1.16)), X, Y, 0.020, 0.009),
        ]
        _add_loft(bm, sstrap, segs=8, mat_index=m_idx["leather"], zone_tag=ZONE_TORSO, zone_layer=zone_layer)

    # Telescoping metallic trekking pole strapped along right side of backpack
    pole_rings = [
        (Vector((0.175, -0.225, 0.96)), X, Y, 0.009, 0.009),
        (Vector((0.185, -0.220, 1.62)), X, Y, 0.009, 0.009),
    ]
    _add_loft(bm, pole_rings, segs=8, mat_index=m_idx["metal"], zone_tag=ZONE_PACK, zone_layer=zone_layer)
    grip_rings = [
        (Vector((0.185, -0.220, 1.56)), X, Y, 0.015, 0.015),
        (Vector((0.186, -0.219, 1.67)), X, Y, 0.016, 0.016),
    ]
    _add_loft(bm, grip_rings, segs=8, mat_index=m_idx["leather"], zone_tag=ZONE_PACK, zone_layer=zone_layer)

    # Extract per-vertex zone tags before freeing bmesh
    bm.verts.ensure_lookup_table()
    zones = [v[zone_layer] for v in bm.verts]
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new("Explorer_Body", mesh)

    # Subtle cloth-wrinkle micro-displacement (adds organic fabric folds to jacket/trousers!)
    tex = bpy.data.textures.new("ClothFolds_Tex", type="CLOUDS")
    tex.noise_scale = 0.22
    tex.noise_depth = 3
    disp = obj.modifiers.new("ClothFolds", "DISPLACE")
    disp.texture = tex
    disp.texture_coords = "LOCAL"
    disp.strength = 0.011
    disp.mid_level = 0.5

    sub = obj.modifiers.new("Subsurf", "SUBSURF")
    sub.levels = 2
    sub.render_levels = 2
    return obj, zones


def _assign_zoned_weights(body_obj: bpy.types.Object, arm_obj: bpy.types.Object, zones: list[int]) -> None:
    """Assign exact anatomical zone-isolated smooth vertex weights (ZERO hip bulging or limb cross-pull)."""
    bones = arm_obj.data.bones
    vgroups = {b.name: body_obj.vertex_groups.new(name=b.name) for b in bones}

    for v in body_obj.data.vertices:
        idx = v.index
        z = v.co.z
        zone = zones[idx]

        if zone == ZONE_PACK:
            vgroups["Chest"].add([idx], 0.88, "REPLACE")
            vgroups["Spine"].add([idx], 0.12, "REPLACE")
        elif zone == ZONE_PELVIS:
            vgroups["Pelvis"].add([idx], 1.0, "REPLACE")
        elif zone == ZONE_HEAD:
            w_head = smoothstep(1.55, 1.62, z)
            w_neck = (1.0 - w_head) * smoothstep(1.50, 1.56, z)
            w_chest = max(0.0, 1.0 - w_head - w_neck)
            if w_head > 0.01:  vgroups["Head"].add([idx], w_head, "REPLACE")
            if w_neck > 0.01:  vgroups["Neck"].add([idx], w_neck, "REPLACE")
            if w_chest > 0.01: vgroups["Chest"].add([idx], w_chest, "REPLACE")
        elif zone == ZONE_TORSO:
            # Smooth vertical spine bend from Pelvis (0.85) -> Spine (1.12) -> Chest (1.36+)
            w_chest = smoothstep(1.16, 1.36, z)
            w_pelvis = 1.0 - smoothstep(0.86, 1.08, z)
            w_spine = max(0.0, 1.0 - w_chest - w_pelvis)
            if w_pelvis > 0.01: vgroups["Pelvis"].add([idx], w_pelvis, "REPLACE")
            if w_spine > 0.01:  vgroups["Spine"].add([idx], w_spine, "REPLACE")
            if w_chest > 0.01:  vgroups["Chest"].add([idx], w_chest, "REPLACE")
        elif zone in (ZONE_ARM_L, ZONE_ARM_R):
            side = "L" if zone == ZONE_ARM_L else "R"
            ax = abs(v.co.x)
            # Smooth shoulder cap blend from Chest (ax <= 0.17) into UpperArm (ax >= 0.215)
            w_chest = (1.0 - smoothstep(0.16, 0.215, ax)) * smoothstep(1.32, 1.43, z)
            rem = 1.0 - w_chest
            w_hand = smoothstep(0.90, 0.85, z)
            w_fore = (1.0 - w_hand) * smoothstep(1.17, 1.09, z)
            w_up = max(0.0, 1.0 - w_hand - w_fore)
            if w_chest > 0.01:          vgroups["Chest"].add([idx], w_chest, "REPLACE")
            if rem * w_up > 0.01:       vgroups[f"UpperArm_{side}"].add([idx], rem * w_up, "REPLACE")
            if rem * w_fore > 0.01:     vgroups[f"Forearm_{side}"].add([idx], rem * w_fore, "REPLACE")
            if rem * w_hand > 0.01:     vgroups[f"Hand_{side}"].add([idx], rem * w_hand, "REPLACE")
        elif zone in (ZONE_LEG_L, ZONE_LEG_R):
            side = "L" if zone == ZONE_LEG_L else "R"
            # Clean ball-joint blend: Pelvis (z >= 0.90) -> Thigh -> Shin (knee 0.51..0.44) -> Foot (ankle 0.13..0.08)
            w_pelvis = smoothstep(0.83, 0.92, z)
            rem = 1.0 - w_pelvis
            w_foot = smoothstep(0.135, 0.085, z)
            w_shin = (1.0 - w_foot) * smoothstep(0.515, 0.445, z)
            w_thigh = max(0.0, 1.0 - w_foot - w_shin)
            if w_pelvis > 0.01:         vgroups["Pelvis"].add([idx], w_pelvis, "REPLACE")
            if rem * w_thigh > 0.01:    vgroups[f"Thigh_{side}"].add([idx], rem * w_thigh, "REPLACE")
            if rem * w_shin > 0.01:     vgroups[f"Shin_{side}"].add([idx], rem * w_shin, "REPLACE")
            if rem * w_foot > 0.01:     vgroups[f"Foot_{side}"].add([idx], rem * w_foot, "REPLACE")


def build_explorer_character(
    collection: bpy.types.Collection,
    char_mats: dict[str, bpy.types.Material],
    total_frames: int = 720,
    fps: int = 24,
    start_y: float = 6.5,
    end_y: float = 25.5,
) -> bpy.types.Object:
    """Build the rigged 1.78m outdoor hiker and animate a natural walk along the redwood trail."""
    arm_data = bpy.data.armatures.new("Explorer_Armature")
    arm_obj = bpy.data.objects.new("Explorer_Rig", arm_data)
    collection.objects.link(arm_obj)

    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm_data.edit_bones

    def add_bone(name, head, tail, parent=None, connected=False):
        b = eb.new(name)
        b.head = Vector(head)
        b.tail = Vector(tail)
        if parent is not None:
            b.parent = eb[parent]
            b.use_connect = connected
        return b

    add_bone("Pelvis", (0.0, 0.0, 0.90), (0.0, 0.0, 1.05))
    add_bone("Spine",  (0.0, 0.0, 1.05), (0.0, 0.0, 1.28), "Pelvis", True)
    add_bone("Chest",  (0.0, 0.0, 1.28), (0.0, 0.0, 1.50), "Spine", True)
    add_bone("Neck",   (0.0, 0.0, 1.50), (0.0, 0.01, 1.60), "Chest", True)
    add_bone("Head",   (0.0, 0.01, 1.60), (0.0, 0.01, 1.81), "Neck", True)

    for side, sx in (("L", -1.0), ("R", 1.0)):
        add_bone(f"UpperArm_{side}", (sx * 0.20, 0.0, 1.42), (sx * 0.242, 0.006, 1.13), "Chest", False)
        add_bone(f"Forearm_{side}",  (sx * 0.242, 0.006, 1.13), (sx * 0.250, 0.026, 0.875), f"UpperArm_{side}", True)
        add_bone(f"Hand_{side}",     (sx * 0.250, 0.026, 0.875), (sx * 0.240, 0.042, 0.74), f"Forearm_{side}", True)

        add_bone(f"Thigh_{side}", (sx * 0.092, 0.0, 0.90), (sx * 0.094, 0.004, 0.48), "Pelvis", False)
        add_bone(f"Shin_{side}",  (sx * 0.094, 0.004, 0.48), (sx * 0.094, -0.008, 0.11), f"Thigh_{side}", True)
        add_bone(f"Foot_{side}",  (sx * 0.094, -0.008, 0.11), (sx * 0.094, 0.16, 0.025), f"Shin_{side}", True)

    bpy.ops.object.mode_set(mode="OBJECT")

    body_obj, zones = _build_explorer_mesh(char_mats)
    collection.objects.link(body_obj)
    body_obj.parent = arm_obj

    _assign_zoned_weights(body_obj, arm_obj, zones)

    arm_mod = body_obj.modifiers.new("Armature", "ARMATURE")
    arm_mod.object = arm_obj
    arm_mod.use_deform_preserve_volume = True
    bpy.context.view_layer.objects.active = body_obj
    bpy.ops.object.modifier_move_to_index(modifier="Armature", index=0)

    # --- Procedural Grounded Trail Walk Cycle ---
    pb = arm_obj.pose.bones
    for b in pb:
        b.rotation_mode = "XYZ"

    stride_freq_hz = 0.82
    key_frames = list(range(1, total_frames + 1, 3))
    if key_frames[-1] != total_frames:
        key_frames.append(total_frames)

    for fr in key_frames:
        t_sec = (fr - 1) / float(fps)
        u = (fr - 1) / float(max(1, total_frames - 1))

        wy = lerp(start_y, end_y, u)
        wx = trail_center_x(wy)
        wz = terrain_height(wx, wy)
        tx, ty = trail_tangent(wy)
        heading = math.atan2(-tx, ty)

        phase = t_sec * stride_freq_hz * math.tau
        bob = abs(math.sin(phase)) * 0.032
        sway_x = math.sin(phase) * 0.018

        arm_obj.location = (wx + sway_x * ty, wy - sway_x * tx, wz + bob)
        arm_obj.rotation_euler = (0.0, 0.0, heading)
        arm_obj.keyframe_insert(data_path="location", frame=fr)
        arm_obj.keyframe_insert(data_path="rotation_euler", frame=fr)

        pb["Pelvis"].rotation_euler = (0.025, 0.0, math.sin(phase) * 0.065)
        pb["Spine"].rotation_euler = (0.035, 0.0, -math.sin(phase) * 0.04)
        pb["Chest"].rotation_euler = (0.02 + math.sin(t_sec * 1.4) * 0.008, 0.0, -math.sin(phase) * 0.055)

        head_yaw = math.sin(t_sec * 0.42) * 0.24
        head_pitch = -0.09 - 0.13 * (0.5 + 0.5 * math.sin(t_sec * 0.31 - 0.6))
        pb["Head"].rotation_euler = (head_pitch, 0.0, head_yaw)

        for side, p_off in (("L", 0.0), ("R", math.pi)):
            ph = phase + p_off
            hip_swing = math.sin(ph) * 0.34
            knee_bend = max(0.0, -math.cos(ph - 0.35)) * 0.56 + 0.04
            ankle_flex = math.sin(ph + 0.4) * 0.12

            pb[f"Thigh_{side}"].rotation_euler = (hip_swing, 0.0, 0.0)
            pb[f"Shin_{side}"].rotation_euler = (-knee_bend, 0.0, 0.0)
            pb[f"Foot_{side}"].rotation_euler = (ankle_flex, 0.0, 0.0)

            arm_swing = -math.sin(ph) * 0.26
            elbow_bend = 0.18 + max(0.0, -math.sin(ph)) * 0.22
            pb[f"UpperArm_{side}"].rotation_euler = (arm_swing, 0.0, 0.04 if side == "L" else -0.04)
            pb[f"Forearm_{side}"].rotation_euler = (elbow_bend, 0.0, 0.0)

        for bname in ("Pelvis", "Spine", "Chest", "Head",
                      "Thigh_L", "Shin_L", "Foot_L", "UpperArm_L", "Forearm_L",
                      "Thigh_R", "Shin_R", "Foot_R", "UpperArm_R", "Forearm_R"):
            pb[bname].keyframe_insert(data_path="rotation_euler", frame=fr)

    return arm_obj
