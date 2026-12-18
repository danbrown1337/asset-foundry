"""Cinematic 1928 Stylized-Realistic A-Pose Character Sculptor with separated garments & detached rigid props.

Implements the Echoes of 1928 Pre-Flight 3D Topology & Rigging rules:
- Neutral A-pose: arms angled precisely 35 deg from torso centerline, separated hands/fingers, shoulder-width stance.
- Layered Garment Separation: distinct sub-meshes for skin, hair, inner garment, trousers/skirt, and outer overcoat/jacket
  so hip flexion and rigging never suffer weight-paint bleed.
- Detached Hard-Surface Accessories: spectacles, pocket-watch chain, wristwatch, and locket emitted as separate rigid
  sub-meshes with explicit bone-parent metadata.
- Twin Facial Parity: Victor Hale shares Thomas Hale's exact head sculpt geometry with fatigue/stubble variation.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import trimesh
from PIL import Image
from trimesh.visual import TextureVisuals
from trimesh.visual.material import PBRMaterial

from packages.core.schema import AssetManifest


def _hex_rgba(hex_color: str, alpha: int = 255) -> list[int]:
    h = hex_color.lstrip("#")
    if len(h) != 6:
        return [160, 155, 150, alpha]
    return [int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha]


def _xform(
    mesh: trimesh.Trimesh,
    translate: tuple[float, float, float] = (0.0, 0.0, 0.0),
    rotate_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
    scale: tuple[float, float, float] = (1.0, 1.0, 1.0),
) -> trimesh.Trimesh:
    m = mesh.copy()
    if scale != (1.0, 1.0, 1.0):
        s = np.eye(4)
        s[0, 0], s[1, 1], s[2, 2] = scale
        m.apply_transform(s)
    rx, ry, rz = (math.radians(a) for a in rotate_deg)
    if rx:
        m.apply_transform(trimesh.transformations.rotation_matrix(rx, [1, 0, 0]))
    if ry:
        m.apply_transform(trimesh.transformations.rotation_matrix(ry, [0, 1, 0]))
    if rz:
        m.apply_transform(trimesh.transformations.rotation_matrix(rz, [0, 0, 1]))
    if translate != (0.0, 0.0, 0.0):
        m.apply_translation(translate)
    return m


def _box_uvs(mesh: trimesh.Trimesh) -> np.ndarray:
    v = mesh.vertices
    n = np.abs(mesh.vertex_normals)
    bmin = v.min(axis=0)
    span = np.maximum(v.max(axis=0) - bmin, 1e-4)
    nv = (v - bmin) / span
    uv = np.zeros((len(v), 2), dtype=np.float32)
    dx = (n[:, 0] >= n[:, 1]) & (n[:, 0] >= n[:, 2])
    dy = (n[:, 1] > n[:, 0]) & (n[:, 1] >= n[:, 2])
    dz = ~(dx | dy)
    uv[dx, 0], uv[dx, 1] = nv[dx, 2], nv[dx, 1]
    uv[dy, 0], uv[dy, 1] = nv[dy, 0], nv[dy, 2]
    uv[dz, 0], uv[dz, 1] = nv[dz, 0], nv[dz, 1]
    return np.clip(uv, 0.0, 1.0)


def _sculpt_head_and_face(is_female: bool = False, fatigued: bool = False) -> list[trimesh.Trimesh]:
    """Builds a plane-broken stylized-realistic head with brow ridge, nose bridge, jaw, and ears facing -Z."""
    parts: list[trimesh.Trimesh] = []
    # Cranium
    cran = _xform(
        trimesh.creation.icosphere(subdivisions=3, radius=0.098),
        translate=(0.0, 1.665, -0.005),
        scale=(0.86 if is_female else 0.90, 1.08, 0.98),
    )
    # Plane-broken cheekbones & jaw
    v = cran.vertices.copy()
    # Slight hollowing on lower cheeks for fatigued/prestige stylized plane breaks
    cheek_mask = (v[:, 1] < 1.66) & (v[:, 1] > 1.59) & (np.abs(v[:, 0]) > 0.04) & (v[:, 2] < 0.01)
    indent = 0.009 if fatigued else 0.004
    v[cheek_mask, 0] *= 1.0 - indent * 8.0
    cran.vertices = v
    parts.append(cran)

    # Jaw & chin
    jaw = _xform(
        trimesh.creation.icosphere(subdivisions=2, radius=0.068),
        translate=(0.0, 1.595, -0.025),
        scale=(0.82 if is_female else 0.94, 0.78, 0.95),
    )
    parts.append(jaw)

    # Nose bridge facing -Z
    nose = _xform(
        trimesh.creation.cone(radius=0.015, height=0.046, sections=6),
        translate=(0.0, 1.648, -0.098),
        rotate_deg=(-72.0, 0.0, 0.0),
    )
    parts.append(nose)

    # Neck
    neck = _xform(
        trimesh.creation.cylinder(radius=0.048 if is_female else 0.056, height=0.11, sections=14),
        translate=(0.0, 1.525, 0.002),
    )
    parts.append(neck)

    # Ears
    for s in (-1.0, 1.0):
        ear = _xform(
            trimesh.creation.icosphere(subdivisions=1, radius=0.022),
            translate=(s * 0.086, 1.655, 0.005),
            scale=(0.45, 1.25, 0.75),
        )
        parts.append(ear)
    return parts


def _build_hand_a_pose(side: float, wrist_pos: tuple[float, float, float], gloved: bool = False) -> list[trimesh.Trimesh]:
    """Constructs a palm + 5 separated digits in relaxed A-pose so fingers never fuse during skinning."""
    wx, wy, wz = wrist_pos
    parts: list[trimesh.Trimesh] = []
    palm = _xform(
        trimesh.creation.box(extents=(0.030, 0.072, 0.064)),
        translate=(wx + side * 0.02, wy - 0.036, wz - 0.006),
        rotate_deg=(0.0, 0.0, side * 16.0),
    )
    parts.append(palm)
    # 4 separated fingers + thumb with explicit interdigital spacing
    for idx, z_off in enumerate((-0.024, -0.008, 0.008, 0.024)):
        f_len = 0.064 if idx in (1, 2) else 0.054
        finger = _xform(
            trimesh.creation.capsule(height=f_len, radius=0.0072 if not gloved else 0.0082, count=[6, 6]),
            translate=(wx + side * 0.032, wy - 0.088, wz + z_off),
            rotate_deg=(0.0, 0.0, side * 12.0),
        )
        parts.append(finger)
    thumb = _xform(
        trimesh.creation.capsule(height=0.044, radius=0.0082, count=[6, 6]),
        translate=(wx + side * 0.012, wy - 0.056, wz - 0.044),
        rotate_deg=(38.0, 0.0, side * -18.0),
    )
    parts.append(thumb)
    return parts


# Ground-truth wardrobe profiles directly matching the 5 Google Drive turnaround sheets
CHARACTER_PROFILES: dict[str, dict[str, Any]] = {
    "dr_arthur_crane": {
        "is_female": False,
        "fatigued": False,
        "skin": "#dcb69c",
        "hair": "#5a5856",
        "beard": True,
        "hair_style": "swept_short",
        "inner_color": "#e8e2d7",  # white/cream dress shirt
        "accent_color": "#1c5c44",  # emerald silk tie
        "outer_color": "#343537",  # tailored charcoal three-piece suit & vest
        "trouser_color": "#323336",
        "shoe_color": "#4c2824",  # oxblood polished Oxfords
        "coat_length": "suit_jacket",
        "gloves": False,
        "props": [
            {"id": "prop_spectacles", "parent_bone": "head", "color": "#c9a66b"},
            {"id": "prop_watch_chain", "parent_bone": "chest", "color": "#cfa95e"},
        ],
    },
    "julian_vance": {
        "is_female": False,
        "fatigued": True,
        "skin": "#dab39a",
        "hair": "#3e2c21",
        "beard": False,
        "hair_style": "wavy_parted",
        "inner_color": "#3c3e42",  # charcoal ribbed turtleneck
        "accent_color": "#34363a",
        "outer_color": "#222938",  # midnight navy mid-thigh wool overcoat
        "trouser_color": "#45474c",  # charcoal wool trousers
        "shoe_color": "#4d362b",  # dark brown lace-up leather boots
        "coat_length": "mid_overcoat",
        "gloves": False,
        "props": [
            {"id": "prop_wristwatch", "parent_bone": "hand_L", "color": "#b8c0cc"},
        ],
    },
    "clara_voss": {
        "is_female": True,
        "fatigued": False,
        "skin": "#e6c7b7",
        "hair": "#2d1d17",
        "beard": False,
        "hair_style": "finger_wave_bob",
        "inner_color": "#55131c",  # deep crimson/oxblood velvet evening gown
        "accent_color": "#bfa05e",  # gold Art-Deco geometric trim
        "outer_color": "#55131c",
        "trouser_color": "#4c1018",  # structured drop-waist midi skirt
        "shoe_color": "#28282c",  # charcoal/black T-strap heels
        "coat_length": "evening_gown",
        "gloves": False,
        "props": [
            {"id": "prop_locket", "parent_bone": "chest", "color": "#d4af5a"},
        ],
    },
    "thomas_hale": {
        "is_female": False,
        "fatigued": False,
        "twin_source": "hale_twin_head_v1",
        "skin": "#dfb99f",
        "hair": "#3b2a1f",
        "beard": False,
        "hair_style": "slicked_undercut",
        "inner_color": "#ede8dd",  # ivory dress shirt
        "accent_color": "#9b6d37",  # ochre-gold silk tie
        "outer_color": "#6c5540",  # warm tobacco brown tweed three-piece suit
        "trouser_color": "#68523d",
        "shoe_color": "#6d422b",  # cognac brown brogues
        "coat_length": "suit_jacket",
        "gloves": False,
        "props": [],
    },
    "victor_hale": {
        "is_female": False,
        "fatigued": True,
        "twin_source": "hale_twin_head_v1",
        "skin": "#d7b29b",
        "hair": "#2d211a",
        "beard": False,
        "hair_style": "slicked_undercut",
        "inner_color": "#eceae4",  # starched white collar shirt
        "accent_color": "#7b8088",  # silver-grey silk tie
        "outer_color": "#262729",  # charcoal double-breasted wool overcoat (split panels)
        "trouser_color": "#2e2f33",  # dark pinstripe trousers
        "shoe_color": "#1e1e21",  # polished black leather boots
        "coat_length": "long_overcoat_split",
        "gloves": True,
        "props": [],
    },
}


def generate_cinematic_1928_scene(
    manifest: AssetManifest,
    pbr_maps: dict[str, str] | None = None,
) -> tuple[trimesh.Scene, dict[str, Any]]:
    """Generates a multi-layer A-pose 1928 cinematic character with separated garments & detached props."""
    cfg = CHARACTER_PROFILES.get(manifest.id, CHARACTER_PROFILES["dr_arthur_crane"])
    is_female = bool(cfg["is_female"])
    coat_type = cfg["coat_length"]
    gloves = bool(cfg["gloves"])

    groups: dict[str, list[trimesh.Trimesh]] = {
        "body_skin": [],
        "hair_sculpt": [],
        "garment_inner": [],
        "garment_accent": [],
        "garment_trousers_or_skirt": [],
        "garment_outer_coat": [],
        "footwear": [],
    }
    detached_props_meta: list[dict[str, str]] = []

    # 1. Sculpted Head & Face (identical twin base for Thomas & Victor Hale)
    groups["body_skin"].extend(_sculpt_head_and_face(is_female=is_female, fatigued=bool(cfg["fatigued"])))

    # Hair sculpt
    if cfg["hair_style"] == "finger_wave_bob":
        bob_top = _xform(
            trimesh.creation.icosphere(subdivisions=3, radius=0.108),
            translate=(0.0, 1.69, 0.012),
            scale=(1.02, 0.96, 1.02),
        )
        bob_sides = [
            _xform(
                trimesh.creation.icosphere(subdivisions=2, radius=0.058),
                translate=(s * 0.088, 1.625, 0.015),
                scale=(0.82, 1.15, 1.05),
            )
            for s in (-1.0, 1.0)
        ]
        bob_back = _xform(
            trimesh.creation.icosphere(subdivisions=2, radius=0.082),
            translate=(0.0, 1.625, 0.068),
            scale=(1.25, 1.0, 0.72),
        )
        groups["hair_sculpt"].extend([bob_top, bob_back, *bob_sides])
    else:
        hair_cap = _xform(
            trimesh.creation.icosphere(subdivisions=3, radius=0.104),
            translate=(0.0, 1.70, 0.010),
            scale=(0.94, 0.84, 1.04),
        )
        groups["hair_sculpt"].append(hair_cap)
        if cfg["beard"]:
            beard = _xform(
                trimesh.creation.icosphere(subdivisions=2, radius=0.064),
                translate=(0.0, 1.586, -0.044),
                scale=(0.98, 0.72, 0.85),
            )
            groups["hair_sculpt"].append(beard)

    # 2. Neutral A-Pose Arms (precisely 35 degrees from vertical torso centerline!)
    arm_angle = 35.0
    arm_rad = math.radians(arm_angle)
    sh_x = 0.165 if is_female else 0.205
    sh_y = 1.435

    for s in (-1.0, 1.0):
        # Upper arm & forearm centerlines along 35-deg A-pose ray
        u_len = 0.27
        f_len = 0.25
        u_mid = (sh_x * s + s * math.sin(arm_rad) * (u_len * 0.5), sh_y - math.cos(arm_rad) * (u_len * 0.5), 0.0)
        elbow = (sh_x * s + s * math.sin(arm_rad) * u_len, sh_y - math.cos(arm_rad) * u_len, 0.0)
        f_mid = (elbow[0] + s * math.sin(arm_rad) * (f_len * 0.5), elbow[1] - math.cos(arm_rad) * (f_len * 0.5), -0.01)
        wrist = (elbow[0] + s * math.sin(arm_rad) * f_len, elbow[1] - math.cos(arm_rad) * f_len, -0.018)

        u_rad = 0.046 if is_female else 0.058
        f_rad = 0.038 if is_female else 0.048

        upper_arm = _xform(
            trimesh.creation.capsule(height=u_len, radius=u_rad, count=[10, 10]),
            translate=u_mid,
            rotate_deg=(0.0, 0.0, s * arm_angle),
        )
        forearm = _xform(
            trimesh.creation.capsule(height=f_len, radius=f_rad, count=[10, 10]),
            translate=f_mid,
            rotate_deg=(4.0, 0.0, s * arm_angle),
        )

        if is_female:
            # Clara Voss wears short cap sleeves -> bare arms + hands
            cap_sleeve = _xform(
                trimesh.creation.cylinder(radius=0.056, height=0.11, sections=12),
                translate=(sh_x * s + s * 0.03, sh_y - 0.03, 0.0),
                rotate_deg=(0.0, 0.0, s * arm_angle),
            )
            groups["garment_inner"].append(cap_sleeve)
            groups["body_skin"].extend([upper_arm, forearm])
        else:
            # Tailored suit / coat sleeves separated cleanly in outer garment layer
            groups["garment_outer_coat"].extend([upper_arm, forearm])
            cuff = _xform(
                trimesh.creation.cylinder(radius=f_rad * 0.96, height=0.035, sections=10),
                translate=wrist,
                rotate_deg=(4.0, 0.0, s * arm_angle),
            )
            groups["garment_inner"].append(cuff)

        hand_parts = _build_hand_a_pose(s, wrist, gloved=gloves)
        if gloves:
            groups["footwear"].extend(hand_parts)  # Black leather material matches gloves
        else:
            groups["body_skin"].extend(hand_parts)

        # Wristwatch prop on Julian's left wrist (s == +1.0 in -Z forward = viewer's right / character left)
        if s > 0 and any(p["id"] == "prop_wristwatch" for p in cfg["props"]):
            watch_band = _xform(
                trimesh.creation.cylinder(radius=f_rad * 1.05, height=0.022, sections=14),
                translate=(wrist[0] - 0.01, wrist[1] + 0.015, wrist[2]),
                rotate_deg=(4.0, 0.0, s * arm_angle),
            )
            watch_dial = _xform(
                trimesh.creation.cylinder(radius=0.018, height=0.010, sections=12),
                translate=(wrist[0] + 0.01, wrist[1] + 0.018, wrist[2] - 0.032),
                rotate_deg=(90.0, 0.0, 0.0),
            )
            groups["prop_wristwatch"] = [watch_band, watch_dial]
            detached_props_meta.append({"mesh": "prop_wristwatch", "parent_bone": "hand_L"})

    # 3. Torso, Inner Garment, Outer Coat/Jacket, Trousers/Skirt
    if coat_type == "evening_gown":
        # Clara Voss: structured velvet bodice + Art-Deco gold trim panels + drop-waist midi skirt
        bodice = _xform(
            trimesh.creation.cylinder(radius=0.145, height=0.42, sections=16),
            translate=(0.0, 1.24, 0.0),
            scale=(1.12, 1.0, 0.74),
        )
        waist = _xform(
            trimesh.creation.cylinder(radius=0.122, height=0.18, sections=16),
            translate=(0.0, 1.02, 0.0),
            scale=(1.14, 1.0, 0.76),
        )
        groups["garment_inner"].extend([bodice, waist])

        # Structured flared midi skirt (clean closed manifold with knee clearance)
        skirt_top = _xform(
            trimesh.creation.cylinder(radius=0.165, height=0.28, sections=18),
            translate=(0.0, 0.84, 0.0),
            scale=(1.15, 1.0, 0.82),
        )
        skirt_mid = _xform(
            trimesh.creation.cylinder(radius=0.195, height=0.44, sections=18),
            translate=(0.0, 0.50, 0.0),
            scale=(1.14, 1.0, 0.86),
        )
        groups["garment_trousers_or_skirt"].extend([skirt_top, skirt_mid])

        # Gold Art-Deco geometric trim along bodice & drop waist
        for s in (-1.0, 1.0):
            trim_v = _xform(
                trimesh.creation.box(extents=(0.016, 0.34, 0.012)),
                translate=(s * 0.072, 1.21, -0.108),
                rotate_deg=(0.0, 0.0, s * -10.0),
            )
            trim_hip = _xform(
                trimesh.creation.box(extents=(0.14, 0.018, 0.014)),
                translate=(s * 0.11, 0.96, -0.112),
                rotate_deg=(0.0, 0.0, s * 22.0),
            )
            groups["garment_accent"].extend([trim_v, trim_hip])

        # Lower calves & T-strap heels
        for s in (-1.0, 1.0):
            lx = s * 0.082
            calf = _xform(
                trimesh.creation.capsule(height=0.26, radius=0.042, count=[10, 10]),
                translate=(lx, 0.18, 0.0),
            )
            groups["body_skin"].append(calf)
            shoe = _xform(
                trimesh.creation.box(extents=(0.072, 0.055, 0.195)),
                translate=(lx, 0.032, -0.032),
            )
            heel = _xform(
                trimesh.creation.box(extents=(0.034, 0.055, 0.035)),
                translate=(lx, 0.028, 0.052),
            )
            groups["footwear"].extend([shoe, heel])
    else:
        # Male tailored inner shirt / turtleneck / vest
        inner_chest = _xform(
            trimesh.creation.box(extents=(0.30, 0.44, 0.20)),
            translate=(0.0, 1.24, -0.01),
        )
        collar = _xform(
            trimesh.creation.cylinder(radius=0.068, height=0.075, sections=14),
            translate=(0.0, 1.485, 0.0),
        )
        groups["garment_inner"].extend([inner_chest, collar])

        # Silk tie / cravat accent on chest
        if coat_type != "mid_overcoat":
            tie = _xform(
                trimesh.creation.box(extents=(0.044, 0.28, 0.018)),
                translate=(0.0, 1.32, -0.122),
            )
            groups["garment_accent"].append(tie)

        # Separated Outer Jacket / Mid-Overcoat / Split Double-Breasted Long Overcoat
        torso_outer = _xform(
            trimesh.creation.box(extents=(0.39, 0.48, 0.24)),
            translate=(0.0, 1.24, 0.008),
        )
        groups["garment_outer_coat"].append(torso_outer)

        # Notched lapels
        for s in (-1.0, 1.0):
            lapel = _xform(
                trimesh.creation.box(extents=(0.068, 0.24, 0.024)),
                translate=(s * 0.095, 1.33, -0.118),
                rotate_deg=(0.0, 0.0, s * -14.0),
            )
            groups["garment_outer_coat"].append(lapel)

        # Coat skirt separated into L/R/Back panels (prevents leg clamping during auto-skinning per Section 4!)
        if coat_type == "suit_jacket":
            skirt_h, skirt_y = 0.24, 0.90
        elif coat_type == "mid_overcoat":
            skirt_h, skirt_y = 0.46, 0.79
        else:  # long_overcoat_split (Victor Hale)
            skirt_h, skirt_y = 0.56, 0.74

        for s in (-1.0, 1.0):
            front_flap = _xform(
                trimesh.creation.box(extents=(0.17, skirt_h, 0.045)),
                translate=(s * 0.105, skirt_y, -0.118),
                rotate_deg=(0.0, s * 6.0, s * -2.0),
            )
            side_panel = _xform(
                trimesh.creation.box(extents=(0.042, skirt_h, 0.22)),
                translate=(s * 0.195, skirt_y, 0.005),
                rotate_deg=(0.0, 0.0, s * -3.0),
            )
            groups["garment_outer_coat"].extend([front_flap, side_panel])
        back_panel = _xform(
            trimesh.creation.box(extents=(0.36, skirt_h, 0.042)),
            translate=(0.0, skirt_y, 0.124),
        )
        groups["garment_outer_coat"].append(back_panel)

        # Pelvis & shoulder-width tailored trousers + leather Oxfords/boots
        pelvis = _xform(
            trimesh.creation.box(extents=(0.33, 0.18, 0.20)),
            translate=(0.0, 0.92, 0.0),
        )
        groups["garment_trousers_or_skirt"].append(pelvis)

        for s in (-1.0, 1.0):
            lx = s * 0.102
            thigh = _xform(
                trimesh.creation.cylinder(radius=0.078, height=0.42, sections=14),
                translate=(lx, 0.68, 0.0),
            )
            shin = _xform(
                trimesh.creation.cylinder(radius=0.064, height=0.44, sections=14),
                translate=(lx, 0.27, 0.005),
            )
            groups["garment_trousers_or_skirt"].extend([thigh, shin])

            shoe = _xform(
                trimesh.creation.box(extents=(0.095, 0.068, 0.245)),
                translate=(lx, 0.036, -0.045),
            )
            groups["footwear"].append(shoe)

    # 4. Detached Hard-Surface Rigid Props (Section 4 Risk Matrix Compliance)
    for prop in cfg["props"]:
        pid = prop["id"]
        if pid == "prop_spectacles":
            frames = []
            for s in (-1.0, 1.0):
                rim = _xform(
                    trimesh.creation.annulus(r_min=0.015, r_max=0.019, height=0.006, sections=16),
                    translate=(s * 0.028, 1.662, -0.092),
                    rotate_deg=(90.0, 0.0, 0.0),
                )
                frames.append(rim)
            bridge = _xform(
                trimesh.creation.box(extents=(0.018, 0.005, 0.005)),
                translate=(0.0, 1.665, -0.094),
            )
            frames.append(bridge)
            groups[pid] = frames
            detached_props_meta.append({"mesh": pid, "parent_bone": prop["parent_bone"]})

        elif pid == "prop_watch_chain":
            links = []
            for i in range(7):
                t = i / 6.0
                x = 0.015 + t * 0.088
                y = 1.12 - math.sin(t * math.pi) * 0.045
                links.append(
                    _xform(
                        trimesh.creation.icosphere(subdivisions=1, radius=0.006),
                        translate=(x, y, -0.132),
                    )
                )
            groups[pid] = links
            detached_props_meta.append({"mesh": pid, "parent_bone": prop["parent_bone"]})

        elif pid == "prop_locket":
            locket = _xform(
                trimesh.creation.cylinder(radius=0.018, height=0.007, sections=14),
                translate=(0.0, 1.395, -0.102),
                rotate_deg=(90.0, 0.0, 0.0),
            )
            groups[pid] = [locket]
            detached_props_meta.append({"mesh": pid, "parent_bone": prop["parent_bone"]})

    # Combine each semantic group and normalize to exact metric target_height_m with grounded feet (minY = 0)
    combined: dict[str, trimesh.Trimesh] = {}
    for gname, meshes in groups.items():
        if not meshes:
            continue
        merged = trimesh.util.concatenate(meshes)
        merged.process(validate=True)
        combined[gname] = merged

    all_v = np.vstack([m.vertices for m in combined.values()])
    bmin, bmax = all_v.min(axis=0), all_v.max(axis=0)
    cur_h = float(max(bmax[1] - bmin[1], 1e-4))
    scale = manifest.mesh_3d.target_height_m / cur_h
    cx, cz, min_y = float((bmin[0] + bmax[0]) * 0.5), float((bmin[2] + bmax[2]) * 0.5), float(bmin[1])

    normal_img = Image.open(pbr_maps["normal"]).convert("RGB") if pbr_maps and "normal" in pbr_maps else None

    mat_palette: dict[str, tuple[str, float, float, bool]] = {
        "body_skin": (cfg["skin"], 0.02, 0.58, False),
        "hair_sculpt": (cfg["hair"], 0.04, 0.62, False),
        "garment_inner": (cfg["inner_color"], 0.02, 0.78, True),
        "garment_accent": (cfg["accent_color"], 0.35 if is_female else 0.08, 0.42, True),
        "garment_trousers_or_skirt": (cfg["trouser_color"], 0.03, 0.82, True),
        "garment_outer_coat": (cfg["outer_color"], 0.03, 0.84, True),
        "footwear": (cfg["shoe_color"], 0.12, 0.32, True),
        "prop_spectacles": ("#c9a66b", 0.88, 0.22, False),
        "prop_watch_chain": ("#d4af5a", 0.92, 0.20, False),
        "prop_wristwatch": ("#cbd5e1", 0.90, 0.22, False),
        "prop_locket": ("#d4af5a", 0.92, 0.20, False),
    }

    scene = trimesh.Scene()
    total_verts, total_faces = 0, 0
    for gname, mesh in combined.items():
        mesh.apply_translation((-cx, -min_y, -cz))
        mesh.apply_scale(scale)
        uv = _box_uvs(mesh)
        hex_c, metallic, rough, use_normal = mat_palette.get(gname, ("#808080", 0.05, 0.75, True))
        mat = PBRMaterial(
            name=f"M_{gname}",
            baseColorFactor=_hex_rgba(hex_c),
            normalTexture=normal_img if use_normal else None,
            metallicFactor=metallic,
            roughnessFactor=rough,
        )
        mesh.visual = TextureVisuals(uv=uv, material=mat)
        scene.add_geometry(mesh, node_name=gname, geom_name=gname)
        total_verts += len(mesh.vertices)
        total_faces += len(mesh.faces)

    bounds = scene.bounds
    dims = bounds[1] - bounds[0]
    stats = {
        "archetype": "cinematic_1928",
        "parts": list(combined.keys()),
        "detached_props": detached_props_meta,
        "twin_source": cfg.get("twin_source"),
        "a_pose_arm_angle_deg": arm_angle,
        "vertices": total_verts,
        "triangles": total_faces,
        "bounds_min": [round(float(x), 4) for x in bounds[0]],
        "bounds_max": [round(float(x), 4) for x in bounds[1]],
        "dimensions_m": [round(float(x), 4) for x in dims],
    }
    return scene, stats
