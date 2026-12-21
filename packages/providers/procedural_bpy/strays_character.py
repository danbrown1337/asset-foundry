"""Procedural separated-mesh 2.5D comic character generator for THE STRAYS cast.

Enforces all non-negotiable Episode 1 anatomy & wardrobe contracts:
- Smooth human face/skin (zero furry muzzles, zero human side-ears: human_ears = false)
- Exactly one pair of crown-mounted animal ears (tufted lynx, wolf, calico, panther, snow leopard)
- Exactly one sacrum-attached tail (base of spine, never floating)
- Separate wardrobe meshes from body_skin (coat/jacket/vest/overlay/gloves)
- Exact target metric height, grounded at ymin = 0.0, facing +Z (Y-up)
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import trimesh
from trimesh.visual import TextureVisuals
from trimesh.visual.material import PBRMaterial

from packages.core.schema import AssetManifest


def _hex_rgba(hex_color: str, alpha: int = 255) -> list[int]:
    h = hex_color.lstrip("#")
    if len(h) != 6:
        return [180, 175, 168, alpha]
    return [int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha]


def _xform(
    mesh: trimesh.Trimesh,
    t: tuple[float, float, float] = (0.0, 0.0, 0.0),
    r_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
    s: tuple[float, float, float] = (1.0, 1.0, 1.0),
) -> trimesh.Trimesh:
    m = mesh.copy()
    if s != (1.0, 1.0, 1.0):
        sm = np.eye(4)
        sm[0, 0], sm[1, 1], sm[2, 2] = s
        m.apply_transform(sm)
    for axis, deg in zip(([1, 0, 0], [0, 1, 0], [0, 0, 1]), r_deg):
        if deg:
            m.apply_transform(trimesh.transformations.rotation_matrix(math.radians(deg), axis))
    if t != (0.0, 0.0, 0.0):
        m.apply_translation(t)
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


CAST_PROFILES: dict[str, dict[str, Any]] = {
    "strays_sable": {
        "gender": "female",
        "skin": "#ebd1c2",
        "hair": "#cfd6de",
        "ear_color": "#b8c1cc",
        "ear_tip": "#1d222b",
        "tail_color": "#c3cbd4",
        "eye_color": "#22c55e",
        "slit_pupils": True,
        "bust_scale": 1.02,
        "waist_scale": 0.78,
        "hip_scale": 1.06,
        "shoulder_scale": 0.96,
        "ear_style": "tufted_lynx",
        "tail_radius": 0.036,
        "wardrobe": [
            ("wardrobe_rogue_bodice", "#1b5e63", 0.15, 0.45),
            ("wardrobe_gala_overlay", "#14161c", 0.05, 0.35),
            ("wardrobe_gloves_teal_stitch", "#181b22", 0.12, 0.38),
        ],
        "states": ["dry", "soaked"],
    },
    "strays_ronan_cole": {
        "gender": "male",
        "skin": "#ddb69c",  # Explicit fair-medium skin tone lock (no dark drift)
        "hair": "#2f333a",
        "ear_color": "#343942",
        "ear_tip": "#1b1e24",
        "tail_color": "#2e323a",
        "eye_color": "#f59e0b",
        "slit_pupils": False,
        "bust_scale": 1.18,
        "waist_scale": 1.04,
        "hip_scale": 1.04,
        "shoulder_scale": 1.24,
        "ear_style": "wolf",
        "tail_radius": 0.058,
        "wardrobe": [
            ("wardrobe_dress_shirt", "#e2dfd7", 0.05, 0.72),
            ("wardrobe_field_jacket", "#1f2228", 0.14, 0.42),
            ("wardrobe_charcoal_gloves", "#282c34", 0.12, 0.45),
        ],
        "states": ["dry", "soaked", "drying"],
    },
    "strays_callie": {
        "gender": "female",
        "skin": "#efd2bf",
        "hair": "#b8522a",
        "ear_color": "#c95b2b",
        "ear_tip": "#3b2316",
        "tail_color": "#d6773d",
        "eye_color": "#eab308",
        "slit_pupils": True,
        "bust_scale": 1.26,  # Locked fuller, larger-chested voluptuous hourglass
        "waist_scale": 0.72,  # Very narrow waist
        "hip_scale": 1.24,    # Wide hips
        "shoulder_scale": 0.94,
        "ear_style": "calico",
        "tail_radius": 0.052,
        "wardrobe": [
            ("wardrobe_adventurer_vest", "#6b3e26", 0.10, 0.50),
            ("wardrobe_waiter_vest", "#22242c", 0.08, 0.55),
        ],
        "states": ["clean", "cream_splattered"],
    },
    "strays_fen_alder": {
        "gender": "male",
        "skin": "#e1bca3",
        "hair": "#75462b",
        "ear_color": "#94643f",
        "ear_tip": "#4a301d",
        "tail_color": "#8c623d",
        "eye_color": "#60a5fa",
        "slit_pupils": False,
        "bust_scale": 1.24,
        "waist_scale": 1.08,
        "hip_scale": 1.08,
        "shoulder_scale": 1.30,
        "ear_style": "wolf",
        "tail_radius": 0.062,
        "wardrobe": [
            ("wardrobe_olive_vest_bracers", "#4a5d3b", 0.12, 0.48),
            ("wardrobe_rented_tux_jacket", "#1b1d24", 0.08, 0.44),
        ],
        "states": ["clean", "tail_smoke", "cream_blotched"],
    },
    "strays_nyx": {
        "gender": "female",
        "skin": "#6e4733",  # Warm deep-brown smooth human skin
        "hair": "#14151a",
        "ear_color": "#181920",
        "ear_tip": "#0e0f14",
        "tail_color": "#16171d",
        "eye_color": "#f59e0b",
        "slit_pupils": True,
        "bust_scale": 1.04,
        "waist_scale": 0.79,
        "hip_scale": 1.08,
        "shoulder_scale": 0.98,
        "ear_style": "panther",
        "tail_radius": 0.032,
        "wardrobe": [
            ("wardrobe_burgundy_corset", "#5b1a2a", 0.16, 0.36),
            ("wardrobe_waiter_jacket", "#1d1f26", 0.08, 0.50),
            ("wardrobe_burgundy_coat", "#641c2e", 0.10, 0.46),
        ],
        "states": ["waiter", "burgundy_coat"],
    },
    "strays_vesper": {
        "gender": "female",
        "skin": "#eed8cc",
        "hair": "#e8e4dc",
        "ear_color": "#d8dde6",
        "ear_tip": "#525b6b",
        "tail_color": "#cfd6e0",
        "eye_color": "#38bdf8",
        "slit_pupils": True,
        "bust_scale": 1.02,
        "waist_scale": 0.78,
        "hip_scale": 1.06,
        "shoulder_scale": 0.96,
        "ear_style": "snow_leopard",
        "tail_radius": 0.048,
        "wardrobe": [
            ("wardrobe_navy_silver_bodice", "#1e2e4f", 0.22, 0.36),
        ],
        "states": ["silhouette_only", "fully_lit_seg13"],
    },
}


def _y_cylinder(radius: float, height: float, sections: int = 18) -> trimesh.Trimesh:
    m = trimesh.creation.cylinder(radius=radius, height=height, sections=sections)
    m.apply_transform(trimesh.transformations.rotation_matrix(-math.pi * 0.5, [1, 0, 0]))
    return m


def _y_capsule(height: float, radius: float, count: list[int] | None = None) -> trimesh.Trimesh:
    m = trimesh.creation.capsule(height=height, radius=radius, count=count or [12, 12])
    m.apply_transform(trimesh.transformations.rotation_matrix(-math.pi * 0.5, [1, 0, 0]))
    return m


def _y_cone(radius: float, height: float, sections: int = 14) -> trimesh.Trimesh:
    m = trimesh.creation.cone(radius=radius, height=height, sections=sections)
    m.apply_transform(trimesh.transformations.rotation_matrix(-math.pi * 0.5, [1, 0, 0]))
    return m


def _build_body_skin(prof: dict[str, Any]) -> trimesh.Trimesh:
    """Human head/neck/torso/limbs facing +Z with ZERO human side-ears."""
    sh_s = prof["shoulder_scale"]
    bu_s = prof["bust_scale"]
    wa_s = prof["waist_scale"]
    hi_s = prof["hip_scale"]

    parts: list[trimesh.Trimesh] = [
        # Smooth human head (no human side-ears)
        _xform(trimesh.creation.icosphere(subdivisions=3, radius=0.105), t=(0.0, 1.62, 0.01), s=(0.90, 1.12, 0.98)),
        # Neck
        _xform(_y_cylinder(radius=0.045, height=0.12, sections=16), t=(0.0, 1.48, 0.0)),
        # Upper chest / shoulders
        _xform(trimesh.creation.icosphere(subdivisions=3, radius=0.145), t=(0.0, 1.32, 0.01), s=(1.15 * sh_s, 0.95, 0.78 * bu_s)),
        # Narrow waist
        _xform(_y_cylinder(radius=0.102 * wa_s, height=0.26, sections=18), t=(0.0, 1.11, 0.0), s=(1.05, 1.0, 0.76)),
        # Pelvis / hips
        _xform(trimesh.creation.icosphere(subdivisions=3, radius=0.145), t=(0.0, 0.93, 0.0), s=(1.12 * hi_s, 0.85, 0.88 * hi_s)),
    ]

    if prof["gender"] == "female":
        for sign in (-1.0, 1.0):
            parts.append(
                _xform(
                    trimesh.creation.icosphere(subdivisions=2, radius=0.068 * bu_s),
                    t=(sign * 0.062, 1.29, 0.072 * bu_s),
                    s=(0.95, 0.92, 0.95),
                )
            )

    # Arms (A-pose, facing +Z) and upright legs grounded at y = 0
    for sign in (-1.0, 1.0):
        sx = sign * (0.175 * sh_s)
        parts.append(_xform(_y_capsule(height=0.25, radius=0.040 * sh_s), t=(sx + sign * 0.055, 1.24, 0.0), r_deg=(0.0, 0.0, sign * 24.0)))
        parts.append(_xform(_y_capsule(height=0.24, radius=0.034 * sh_s), t=(sx + sign * 0.145, 1.02, 0.02), r_deg=(5.0, 0.0, sign * 18.0)))
        parts.append(_xform(trimesh.creation.icosphere(subdivisions=2, radius=0.036), t=(sx + sign * 0.195, 0.86, 0.035)))
        lx = sign * (0.090 * hi_s)
        parts.append(_xform(_y_capsule(height=0.38, radius=0.058 * hi_s), t=(lx, 0.68, 0.0)))
        parts.append(_xform(_y_capsule(height=0.38, radius=0.044), t=(lx, 0.27, 0.0)))
        parts.append(_xform(trimesh.creation.box(extents=(0.085, 0.065, 0.21)), t=(lx, 0.0325, 0.045)))

    merged = trimesh.util.concatenate(parts)
    merged.process(validate=True)
    return merged


def _build_crown_ears(prof: dict[str, Any]) -> trimesh.Trimesh:
    """Crown-mounted animal ears (strictly on top of skull; zero human side-ears)."""
    style = prof["ear_style"]
    ears: list[trimesh.Trimesh] = []
    for sign in (-1.0, 1.0):
        if style == "snow_leopard":
            ear = _xform(trimesh.creation.icosphere(subdivisions=2, radius=0.042), t=(sign * 0.068, 1.745, 0.005), r_deg=(6.0, 0.0, sign * -22.0), s=(0.82, 1.15, 0.45))
        elif style == "tufted_lynx":
            base = _xform(_y_cone(radius=0.036, height=0.11, sections=14), t=(sign * 0.064, 1.72, 0.005), r_deg=(6.0, 0.0, sign * -18.0), s=(0.85, 1.0, 0.55))
            tuft = _xform(_y_cone(radius=0.010, height=0.045, sections=8), t=(sign * 0.086, 1.825, 0.012), r_deg=(6.0, 0.0, sign * -18.0))
            ear = trimesh.util.concatenate([base, tuft])
        elif style == "wolf":
            ear = _xform(_y_cone(radius=0.038, height=0.115, sections=14), t=(sign * 0.064, 1.72, 0.002), r_deg=(5.0, 0.0, sign * -16.0), s=(0.90, 1.0, 0.60))
        else:  # calico / panther
            ear = _xform(_y_cone(radius=0.035, height=0.095, sections=14), t=(sign * 0.064, 1.72, 0.006), r_deg=(6.0, 0.0, sign * -20.0), s=(0.88, 1.0, 0.52))
        ears.append(ear)
    merged = trimesh.util.concatenate(ears)
    merged.process(validate=True)
    return merged


def _build_sacrum_tail(prof: dict[str, Any]) -> trimesh.Trimesh:
    """10-segment sacrum-attached tail exiting cleanly at base of spine (pelvis back -Z)."""
    r0 = prof["tail_radius"]
    segs: list[trimesh.Trimesh] = []
    for i in range(10):
        t = i / 9.0
        z = -0.085 - t * 0.56
        y = 0.91 - math.sin(t * math.pi * 0.85) * 0.16 + (t * t) * 0.12
        x = math.sin(t * math.pi) * 0.04
        rad = r0 * (0.72 + 0.35 * math.sin(t * math.pi))
        segs.append(_xform(trimesh.creation.icosphere(subdivisions=2, radius=rad), t=(x, y, z), s=(1.0, 1.0, 1.45)))
    merged = trimesh.util.concatenate(segs)
    merged.process(validate=True)
    return merged


def _build_hair(prof: dict[str, Any], asset_id: str) -> trimesh.Trimesh:
    parts = [
        _xform(trimesh.creation.icosphere(subdivisions=3, radius=0.112), t=(0.0, 1.645, -0.015), s=(0.95, 1.08, 1.05)),
    ]
    if asset_id == "strays_nyx":
        parts.append(_xform(_y_capsule(height=0.34, radius=0.040), t=(0.0, 1.54, -0.15), r_deg=(-28.0, 0.0, 0.0)))
    elif prof["gender"] == "female":
        parts.append(_xform(_y_capsule(height=0.28, radius=0.072), t=(0.0, 1.45, -0.095), r_deg=(-10.0, 0.0, 0.0), s=(1.22, 1.0, 0.65)))
    else:
        parts.append(_xform(_y_capsule(height=0.16, radius=0.082), t=(0.0, 1.54, -0.075), s=(1.12, 1.0, 0.72)))
    merged = trimesh.util.concatenate(parts)
    merged.process(validate=True)
    return merged


def _build_eyes(prof: dict[str, Any]) -> trimesh.Trimesh:
    eyes = []
    for sign in (-1.0, 1.0):
        eyes.append(_xform(trimesh.creation.icosphere(subdivisions=2, radius=0.014), t=(sign * 0.036, 1.635, 0.094)))
    merged = trimesh.util.concatenate(eyes)
    merged.process(validate=True)
    return merged


def _build_wardrobe_mesh(mesh_name: str, prof: dict[str, Any], layer_idx: int) -> trimesh.Trimesh:
    """Generates a distinct separate upright garment shell offset cleanly outside body_skin."""
    pad = 0.012 + layer_idx * 0.008
    sh_s = prof["shoulder_scale"]
    bu_s = prof["bust_scale"]
    wa_s = prof["waist_scale"]
    hi_s = prof["hip_scale"]

    parts: list[trimesh.Trimesh] = []
    if "glove" in mesh_name:
        for sign in (-1.0, 1.0):
            sx = sign * (0.175 * sh_s)
            parts.append(_xform(_y_capsule(height=0.13, radius=0.042), t=(sx + sign * 0.175, 0.91, 0.030), r_deg=(5.0, 0.0, sign * 18.0)))
    elif "coat" in mesh_name or "jacket" in mesh_name or "overlay" in mesh_name:
        parts.append(_xform(_y_cylinder(radius=0.145 * sh_s + pad, height=0.42, sections=20), t=(0.0, 1.22, 0.0), s=(1.05, 1.0, 0.80 * bu_s)))
        parts.append(_xform(_y_cylinder(radius=0.160 * hi_s + pad, height=0.38, sections=20), t=(0.0, 0.84, -0.005), s=(1.08, 1.0, 0.85)))
        for sign in (-1.0, 1.0):
            sx = sign * (0.175 * sh_s)
            parts.append(_xform(_y_capsule(height=0.38, radius=0.046 * sh_s + pad * 0.5), t=(sx + sign * 0.09, 1.15, 0.008), r_deg=(3.0, 0.0, sign * 22.0)))
    else:
        parts.append(_xform(_y_cylinder(radius=0.134 * sh_s + pad, height=0.34, sections=20), t=(0.0, 1.25, 0.004), s=(1.04, 1.0, 0.82 * bu_s)))
        parts.append(_xform(_y_cylinder(radius=0.114 * wa_s + pad, height=0.22, sections=20), t=(0.0, 1.02, 0.0), s=(1.06, 1.0, 0.80)))
    merged = trimesh.util.concatenate(parts)
    merged.process(validate=True)
    return merged


def generate_strays_character_scene(
    manifest: AssetManifest,
    pbr_maps: dict[str, str] | None = None,
) -> tuple[trimesh.Scene, dict[str, Any]]:
    """Builds a normalized Y-up +Z-forward separated-mesh Strays character scene."""
    prof = CAST_PROFILES.get(manifest.id, CAST_PROFILES["strays_sable"])

    raw_parts: list[tuple[str, trimesh.Trimesh, str, float, float, str | None]] = [
        ("body_skin", _build_body_skin(prof), prof["skin"], 0.02, 0.58, None),
        ("hair_mesh", _build_hair(prof, manifest.id), prof["hair"], 0.05, 0.42, None),
        ("crown_ears", _build_crown_ears(prof), prof["ear_color"], 0.04, 0.55, None),
        ("tail_sacrum", _build_sacrum_tail(prof), prof["tail_color"], 0.04, 0.58, None),
        ("eyes_hero", _build_eyes(prof), prof["eye_color"], 0.05, 0.15, prof["eye_color"]),
    ]

    for idx, (w_name, w_hex, metal, rough) in enumerate(prof["wardrobe"]):
        raw_parts.append((w_name, _build_wardrobe_mesh(w_name, prof, idx), w_hex, metal, rough, None))

    # Normalize exact height to target_height_m and ground ymin = 0.0
    all_verts = np.vstack([m.vertices for _, m, *_ in raw_parts])
    bmin = all_verts.min(axis=0)
    bmax = all_verts.max(axis=0)
    cur_h = float(max(bmax[1] - bmin[1], 1e-4))
    scale = manifest.mesh_3d.target_height_m / cur_h
    cx = float((bmin[0] + bmax[0]) * 0.5)
    ymin = float(bmin[1])
    cz = float((bmin[2] + bmax[2]) * 0.5)

    scene = trimesh.Scene()
    total_v = 0
    total_f = 0
    for mat_id, (name, mesh, color_hex, metal, rough, emissive_hex) in enumerate(raw_parts, start=1):
        mesh.apply_translation((-cx, -ymin, -cz))
        mesh.apply_scale(scale)
        uv = _box_uvs(mesh)
        em = [c / 255.0 for c in _hex_rgba(emissive_hex)[:3]] if emissive_hex else None
        mat = PBRMaterial(
            name=f"M_{mat_id:02d}_{name}",
            baseColorFactor=_hex_rgba(color_hex),
            emissiveFactor=em,
            metallicFactor=metal,
            roughnessFactor=rough,
        )
        mesh.visual = TextureVisuals(uv=uv, material=mat)
        scene.add_geometry(mesh, node_name=name, geom_name=name)
        total_v += len(mesh.vertices)
        total_f += len(mesh.faces)

    bounds = scene.bounds
    dims = bounds[1] - bounds[0]
    stats = {
        "archetype": "strays_25d_character",
        "human_ears": False,
        "slit_pupils": prof["slit_pupils"],
        "tail_attachment": "sacrum_pelvis",
        "separate_wardrobe_meshes": [w[0] for w in prof["wardrobe"]],
        "wardrobe_states": prof["states"],
        "parts": [p[0] for p in raw_parts],
        "vertices": total_v,
        "triangles": total_f,
        "bounds_min": [round(float(x), 4) for x in bounds[0]],
        "bounds_max": [round(float(x), 4) for x in bounds[1]],
        "dimensions_m": [round(float(x), 4) for x in dims],
    }
    return scene, stats
