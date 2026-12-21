"""Procedural multi-part 3D asset generator with UV mapping and distinct PBR material groups.

Works natively in Python via trimesh + numpy with zero external API keys, and pairs with
packages/blender_workers when headless Blender is available on the host.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import trimesh
from trimesh.visual import TextureVisuals
from trimesh.visual.material import PBRMaterial

from packages.core.schema import AssetManifest, ProceduralParams


def _hex_rgba(hex_color: str, alpha: int = 255) -> list[int]:
    h = hex_color.lstrip("#")
    if len(h) != 6:
        return [180, 175, 168, alpha]
    return [int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha]


def _assign_box_uvs(mesh: trimesh.Trimesh) -> np.ndarray:
    """Computes clean triplanar/box-projected UVs in [0, 1] for any trimesh."""
    verts = mesh.vertices
    norms = np.abs(mesh.vertex_normals)
    bmin = verts.min(axis=0)
    span = np.maximum(verts.max(axis=0) - bmin, 1e-4)
    norm_v = (verts - bmin) / span

    uv = np.zeros((len(verts), 2), dtype=np.float32)
    dom_x = (norms[:, 0] >= norms[:, 1]) & (norms[:, 0] >= norms[:, 2])
    dom_y = (norms[:, 1] > norms[:, 0]) & (norms[:, 1] >= norms[:, 2])
    dom_z = ~(dom_x | dom_y)

    uv[dom_x, 0] = norm_v[dom_x, 2]
    uv[dom_x, 1] = norm_v[dom_x, 1]
    uv[dom_y, 0] = norm_v[dom_y, 0]
    uv[dom_y, 1] = norm_v[dom_y, 2]
    uv[dom_z, 0] = norm_v[dom_z, 0]
    uv[dom_z, 1] = norm_v[dom_z, 1]
    return np.clip(uv, 0.0, 1.0)


def _transform(
    mesh: trimesh.Trimesh,
    translate: tuple[float, float, float] = (0.0, 0.0, 0.0),
    rotate_xyz_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
    scale: tuple[float, float, float] = (1.0, 1.0, 1.0),
) -> trimesh.Trimesh:
    m = mesh.copy()
    if scale != (1.0, 1.0, 1.0):
        s_mat = np.eye(4)
        s_mat[0, 0], s_mat[1, 1], s_mat[2, 2] = scale
        m.apply_transform(s_mat)
    rx, ry, rz = [math.radians(a) for a in rotate_xyz_deg]
    if rx:
        m.apply_transform(trimesh.transformations.rotation_matrix(rx, [1, 0, 0]))
    if ry:
        m.apply_transform(trimesh.transformations.rotation_matrix(ry, [0, 1, 0]))
    if rz:
        m.apply_transform(trimesh.transformations.rotation_matrix(rz, [0, 0, 1]))
    if translate != (0.0, 0.0, 0.0):
        m.apply_translation(translate)
    return m


def _apply_organic_displacement(mesh: trimesh.Trimesh, amplitude: float, seed: int) -> trimesh.Trimesh:
    m = mesh.copy()
    v = m.vertices
    n = m.vertex_normals
    phase = float(seed % 97) * 0.13
    disp = (
        np.sin(v[:, 0] * 5.2 + phase) * np.cos(v[:, 1] * 4.7)
        + 0.5 * np.sin(v[:, 2] * 7.5 - phase)
    ) * amplitude
    m.vertices = v + n * disp[:, None]
    return m


def _build_gothic_creature(p: ProceduralParams) -> dict[str, list[trimesh.Trimesh]]:
    """Constructs an articulated heavy gothic beast (e.g. Quake Shambler / Demon) facing -Z."""
    sub = max(1, min(3, p.subdivision_level))
    bulk = p.bulk
    horn_s = p.horn_or_barrel_scale
    armor = p.armor_coverage

    primary: list[trimesh.Trimesh] = []
    secondary: list[trimesh.Trimesh] = []
    emissive: list[trimesh.Trimesh] = []

    # Torso & hunched upper chest
    torso = _transform(
        trimesh.creation.icosphere(subdivisions=sub + 1, radius=0.42),
        translate=(0.0, 1.38, -0.02),
        scale=(1.12 * bulk, 1.25, 0.92 * bulk),
    )
    torso = _apply_organic_displacement(torso, 0.028 * p.detail_density, p.seed)
    primary.append(torso)

    abdomen = _transform(
        trimesh.creation.icosphere(subdivisions=sub, radius=0.33),
        translate=(0.0, 0.92, 0.02),
        scale=(0.95 * bulk, 0.85, 0.82 * bulk),
    )
    primary.append(abdomen)

    # Eyeless beast head & jaw facing -Z
    head = _transform(
        trimesh.creation.icosphere(subdivisions=sub + 1, radius=0.25),
        translate=(0.0, 1.88, -0.18),
        scale=(0.95 * bulk, 1.05, 1.15),
    )
    head = _apply_organic_displacement(head, 0.02 * p.detail_density, p.seed + 5)
    primary.append(head)

    jaw = _transform(
        trimesh.creation.box(extents=(0.28 * bulk, 0.14, 0.28)),
        translate=(0.0, 1.70, -0.28),
        rotate_xyz_deg=(12.0, 0.0, 0.0),
    )
    primary.append(jaw)

    # Twin curved horns & dorsal spine spikes
    for side in (-1.0, 1.0):
        horn_base = _transform(
            trimesh.creation.cone(radius=0.075, height=0.42 * horn_s, sections=10),
            translate=(side * 0.22 * bulk, 2.08, -0.14),
            rotate_xyz_deg=(-22.0, 0.0, side * -34.0),
        )
        horn_tip = _transform(
            trimesh.creation.cone(radius=0.048, height=0.34 * horn_s, sections=10),
            translate=(side * (0.34 * bulk + 0.08 * horn_s), 2.26 + 0.10 * horn_s, -0.26),
            rotate_xyz_deg=(-48.0, 0.0, side * -12.0),
        )
        secondary.extend([horn_base, horn_tip])

    # Dorsal spikes along spine
    for i in range(4):
        spike = _transform(
            trimesh.creation.cone(radius=0.055, height=0.24 * horn_s, sections=8),
            translate=(0.0, 1.72 - i * 0.22, 0.34 * bulk + i * 0.02),
            rotate_xyz_deg=(65.0 + i * 5.0, 0.0, 0.0),
        )
        secondary.append(spike)

    # Heavy arms & oversized claws
    for side in (-1.0, 1.0):
        shoulder_x = side * 0.56 * bulk
        upper_arm = _transform(
            trimesh.creation.capsule(height=0.52, radius=0.16 * bulk, count=[10, 10]),
            translate=(shoulder_x + side * 0.10, 1.38, -0.05),
            rotate_xyz_deg=(10.0, 0.0, side * 18.0),
        )
        forearm = _transform(
            trimesh.creation.capsule(height=0.50, radius=0.18 * bulk, count=[10, 10]),
            translate=(shoulder_x + side * 0.22, 0.92, -0.22),
            rotate_xyz_deg=(36.0, 0.0, side * 8.0),
        )
        primary.extend([upper_arm, forearm])

        # 3 claws per hand
        for c_idx in (-1, 0, 1):
            claw = _transform(
                trimesh.creation.cone(radius=0.036, height=0.26 * horn_s, sections=8),
                translate=(shoulder_x + side * 0.24 + c_idx * 0.07, 0.65, -0.44),
                rotate_xyz_deg=(-70.0, 0.0, c_idx * 10.0),
            )
            secondary.append(claw)

        # Gothic iron shoulder pauldrons & bracers (hybrid hard-surface attachments)
        if armor > 0.15:
            pauldron = _transform(
                trimesh.creation.icosphere(subdivisions=2, radius=0.26 * bulk),
                translate=(shoulder_x + side * 0.04, 1.66, -0.02),
                scale=(1.2, 0.72, 1.15),
            )
            secondary.append(pauldron)
            if armor > 0.45:
                p_spike = _transform(
                    trimesh.creation.cone(radius=0.05, height=0.24 * horn_s, sections=8),
                    translate=(shoulder_x + side * 0.16, 1.85, -0.02),
                    rotate_xyz_deg=(0.0, 0.0, side * -28.0),
                )
                secondary.append(p_spike)

            bracer = _transform(
                trimesh.creation.cylinder(radius=0.20 * bulk, height=0.24, sections=10),
                translate=(shoulder_x + side * 0.21, 0.94, -0.22),
                rotate_xyz_deg=(36.0, 0.0, side * 8.0),
            )
            secondary.append(bracer)

        # Emissive arcane conduit on forearms
        conduit = _transform(
            trimesh.creation.icosphere(subdivisions=1, radius=0.065),
            translate=(shoulder_x + side * 0.25, 0.98, -0.34),
            scale=(0.8, 1.5, 0.8),
        )
        emissive.append(conduit)

    # Powerful legs & clawed feet
    for side in (-1.0, 1.0):
        lx = side * 0.28 * bulk
        thigh = _transform(
            trimesh.creation.capsule(height=0.45, radius=0.17 * bulk, count=[10, 10]),
            translate=(lx, 0.62, 0.02),
            rotate_xyz_deg=(-10.0, 0.0, side * -5.0),
        )
        shin = _transform(
            trimesh.creation.capsule(height=0.44, radius=0.14 * bulk, count=[10, 10]),
            translate=(lx * 1.08, 0.26, 0.05),
            rotate_xyz_deg=(12.0, 0.0, 0.0),
        )
        foot = _transform(
            trimesh.creation.box(extents=(0.24 * bulk, 0.12, 0.40)),
            translate=(lx * 1.08, 0.06, -0.08),
        )
        primary.extend([thigh, shin, foot])
        if armor > 0.35:
            greave = _transform(
                trimesh.creation.cylinder(radius=0.16 * bulk, height=0.26, sections=8),
                translate=(lx * 1.08, 0.28, -0.01),
            )
            secondary.append(greave)

    # Chest arcane rune core & forehead sigil
    chest_core = _transform(
        trimesh.creation.icosphere(subdivisions=2, radius=0.13),
        translate=(0.0, 1.44, -0.40 * bulk),
        scale=(0.85, 1.35, 0.45),
    )
    emissive.append(chest_core)

    belt = _transform(
        trimesh.creation.cylinder(radius=0.38 * bulk, height=0.14, sections=12),
        translate=(0.0, 0.88, 0.0),
    )
    secondary.append(belt)

    return {"body_primary": primary, "armor_secondary": secondary, "emissive_runes": emissive}


def _build_hero_sentinel(p: ProceduralParams) -> dict[str, list[trimesh.Trimesh]]:
    """Constructs a sleek heroic armored character suitable for film closeups & gameplay."""
    bulk = p.bulk
    primary: list[trimesh.Trimesh] = []
    secondary: list[trimesh.Trimesh] = []
    emissive: list[trimesh.Trimesh] = []

    # Sculpted chest & waist
    chest = _transform(
        trimesh.creation.box(extents=(0.46 * bulk, 0.44, 0.28 * bulk)),
        translate=(0.0, 1.34, 0.0),
    )
    waist = _transform(
        trimesh.creation.cylinder(radius=0.17 * bulk, height=0.26, sections=14),
        translate=(0.0, 1.04, 0.0),
    )
    pelvis = _transform(
        trimesh.creation.box(extents=(0.36 * bulk, 0.18, 0.24 * bulk)),
        translate=(0.0, 0.88, 0.0),
    )
    primary.extend([chest, waist, pelvis])

    # Angular helmet + crest + visor
    helm = _transform(
        trimesh.creation.icosphere(subdivisions=3, radius=0.135),
        translate=(0.0, 1.73, -0.01),
        scale=(0.95, 1.12, 1.08),
    )
    crest = _transform(
        trimesh.creation.box(extents=(0.04, 0.14 * p.horn_or_barrel_scale, 0.26)),
        translate=(0.0, 1.86, 0.02),
        rotate_xyz_deg=(-12.0, 0.0, 0.0),
    )
    visor = _transform(
        trimesh.creation.box(extents=(0.20, 0.045, 0.06)),
        translate=(0.0, 1.74, -0.135),
    )
    primary.append(helm)
    secondary.append(crest)
    emissive.append(visor)

    # Chest core & collar
    core = _transform(
        trimesh.creation.cylinder(radius=0.065, height=0.04, sections=16),
        translate=(0.0, 1.38, -0.15 * bulk),
        rotate_xyz_deg=(90.0, 0.0, 0.0),
    )
    emissive.append(core)

    # Back thruster wings / cloak plates
    for side in (-1.0, 1.0):
        wing = _transform(
            trimesh.creation.box(extents=(0.14, 0.56 * p.horn_or_barrel_scale, 0.05)),
            translate=(side * 0.22 * bulk, 1.36, 0.18 * bulk),
            rotate_xyz_deg=(12.0, side * -18.0, side * -14.0),
        )
        secondary.append(wing)

        # Shoulders, arms, gauntlets
        sx = side * 0.34 * bulk
        pauldron = _transform(
            trimesh.creation.icosphere(subdivisions=2, radius=0.14 * bulk),
            translate=(sx, 1.50, 0.0),
            scale=(1.2, 0.85, 1.1),
        )
        u_arm = _transform(
            trimesh.creation.capsule(height=0.28, radius=0.075 * bulk, count=[10, 10]),
            translate=(sx + side * 0.06, 1.28, 0.0),
            rotate_xyz_deg=(0.0, 0.0, side * 12.0),
        )
        f_arm = _transform(
            trimesh.creation.capsule(height=0.26, radius=0.08 * bulk, count=[10, 10]),
            translate=(sx + side * 0.12, 1.00, -0.04),
            rotate_xyz_deg=(14.0, 0.0, side * 6.0),
        )
        gauntlet_glow = _transform(
            trimesh.creation.box(extents=(0.03, 0.12, 0.03)),
            translate=(sx + side * 0.18, 1.02, -0.06),
        )
        secondary.append(pauldron)
        primary.extend([u_arm, f_arm])
        emissive.append(gauntlet_glow)

        # Legs & armored boots
        lx = side * 0.13 * bulk
        thigh = _transform(
            trimesh.creation.capsule(height=0.36, radius=0.09 * bulk, count=[10, 10]),
            translate=(lx, 0.62, 0.0),
        )
        shin = _transform(
            trimesh.creation.capsule(height=0.36, radius=0.078 * bulk, count=[10, 10]),
            translate=(lx, 0.28, 0.01),
        )
        greave = _transform(
            trimesh.creation.box(extents=(0.14 * bulk, 0.28, 0.16 * bulk)),
            translate=(lx, 0.27, -0.02),
        )
        boot = _transform(
            trimesh.creation.box(extents=(0.14 * bulk, 0.10, 0.28)),
            translate=(lx, 0.05, -0.05),
        )
        primary.extend([thigh, shin])
        secondary.extend([greave, boot])

    return {"body_primary": primary, "armor_secondary": secondary, "emissive_runes": emissive}


def _build_fps_weapon(p: ProceduralParams) -> dict[str, list[trimesh.Trimesh]]:
    """Constructs a crisp hard-surface gothic double-barrel shotgun/railgun facing -Z."""
    barrel_len = 0.62 * p.horn_or_barrel_scale
    bulk = p.bulk

    primary: list[trimesh.Trimesh] = []
    secondary: list[trimesh.Trimesh] = []
    emissive: list[trimesh.Trimesh] = []

    # Twin octagonal heavy barrels pointing along -Z
    for side in (-1.0, 1.0):
        barrel = _transform(
            trimesh.creation.cylinder(radius=0.034 * bulk, height=barrel_len, sections=8),
            translate=(side * 0.040 * bulk, 0.05, -0.22 - barrel_len * 0.5),
            rotate_xyz_deg=(90.0, 0.0, 0.0),
        )
        muzzle = _transform(
            trimesh.creation.cylinder(radius=0.043 * bulk, height=0.06, sections=8),
            translate=(side * 0.040 * bulk, 0.05, -0.22 - barrel_len + 0.03),
            rotate_xyz_deg=(90.0, 0.0, 0.0),
        )
        primary.append(barrel)
        secondary.append(muzzle)

    # Upper sight rail & receiver
    receiver = _transform(
        trimesh.creation.box(extents=(0.12 * bulk, 0.11 * bulk, 0.34)),
        translate=(0.0, 0.02, -0.05),
    )
    top_rail = _transform(
        trimesh.creation.box(extents=(0.055, 0.025, barrel_len * 0.75)),
        translate=(0.0, 0.095 * bulk, -0.18 - barrel_len * 0.35),
    )
    front_sight = _transform(
        trimesh.creation.box(extents=(0.018, 0.035, 0.02)),
        translate=(0.0, 0.115 * bulk, -0.22 - barrel_len + 0.05),
    )
    primary.extend([receiver, top_rail, front_sight])

    # Forend heat shroud & stock/grip
    forend = _transform(
        trimesh.creation.box(extents=(0.115 * bulk, 0.08 * bulk, barrel_len * 0.52)),
        translate=(0.0, -0.015, -0.20 - barrel_len * 0.30),
    )
    stock = _transform(
        trimesh.creation.box(extents=(0.08 * bulk, 0.11 * bulk, 0.36)),
        translate=(0.0, -0.04, 0.27),
        rotate_xyz_deg=(-12.0, 0.0, 0.0),
    )
    grip = _transform(
        trimesh.creation.box(extents=(0.065 * bulk, 0.16, 0.08)),
        translate=(0.0, -0.10, 0.08),
        rotate_xyz_deg=(24.0, 0.0, 0.0),
    )
    secondary.extend([forend, stock, grip])

    # Emissive rune heat-vents along both sides of the shroud
    for side in (-1.0, 1.0):
        for i in range(4):
            vent = _transform(
                trimesh.creation.box(extents=(0.012, 0.022, 0.045)),
                translate=(side * 0.062 * bulk, 0.01, -0.26 - i * (barrel_len * 0.12)),
            )
            emissive.append(vent)

    return {"body_primary": primary, "armor_secondary": secondary, "emissive_runes": emissive}


def _build_relic_prop(p: ProceduralParams) -> dict[str, list[trimesh.Trimesh]]:
    """Constructs a gothic relic pedestal / brazier with a floating crystal core."""
    bulk = p.bulk
    primary: list[trimesh.Trimesh] = []
    secondary: list[trimesh.Trimesh] = []
    emissive: list[trimesh.Trimesh] = []

    base1 = _transform(trimesh.creation.cylinder(radius=0.55 * bulk, height=0.16, sections=8), translate=(0, 0.08, 0))
    base2 = _transform(trimesh.creation.cylinder(radius=0.42 * bulk, height=0.14, sections=8), translate=(0, 0.23, 0))
    column = _transform(trimesh.creation.cylinder(radius=0.22 * bulk, height=0.88, sections=12), translate=(0, 0.74, 0))
    basin = _transform(trimesh.creation.cylinder(radius=0.46 * bulk, height=0.18, sections=8), translate=(0, 1.24, 0))
    primary.extend([base1, base2, column, basin])

    for i in range(4):
        ang = i * (math.pi / 2.0)
        rib = _transform(
            trimesh.creation.box(extents=(0.07, 0.96, 0.14)),
            translate=(math.cos(ang) * 0.28 * bulk, 0.76, math.sin(ang) * 0.28 * bulk),
            rotate_xyz_deg=(0.0, -math.degrees(ang), 0.0),
        )
        secondary.append(rib)

    crystal = _transform(
        trimesh.creation.icosphere(subdivisions=1, radius=0.18 * p.horn_or_barrel_scale),
        translate=(0.0, 1.62, 0.0),
        scale=(0.75, 1.55, 0.75),
    )
    emissive.append(crystal)

    return {"body_primary": primary, "armor_secondary": secondary, "emissive_runes": emissive}


ARCHETYPE_BUILDERS = {
    "gothic_creature": _build_gothic_creature,
    "hero_sentinel": _build_hero_sentinel,
    "fps_weapon": _build_fps_weapon,
    "relic_prop": _build_relic_prop,
}


def generate_procedural_scene(
    manifest: AssetManifest,
    pbr_maps: dict[str, str] | None = None,
) -> tuple[trimesh.Scene, dict[str, Any]]:
    """Generates a normalized, UV-mapped, multi-material trimesh.Scene matching manifest specs."""
    p = manifest.mesh_3d.procedural
    if p.archetype == "cinematic_1928":
        from packages.providers.procedural_bpy.cinematic_humanoid import generate_cinematic_1928_scene

        return generate_cinematic_1928_scene(manifest, pbr_maps=pbr_maps)
    if p.archetype == "strays_25d_character":
        from packages.providers.procedural_bpy.strays_character import generate_strays_character_scene

        return generate_strays_character_scene(manifest, pbr_maps=pbr_maps)

    builder = ARCHETYPE_BUILDERS.get(p.archetype, _build_gothic_creature)
    groups = builder(p)

    # Combine each material group into a single clean sub-mesh
    combined_parts: dict[str, trimesh.Trimesh] = {}
    for group_name, meshes in groups.items():
        if not meshes:
            continue
        merged = trimesh.util.concatenate(meshes)
        merged.process(validate=True)
        combined_parts[group_name] = merged

    # Compute global bounds and normalize scale + pivot to match manifest exactly
    all_verts = np.vstack([m.vertices for m in combined_parts.values()])
    bmin = all_verts.min(axis=0)
    bmax = all_verts.max(axis=0)
    current_height = float(max(bmax[1] - bmin[1], 1e-4))
    scale_factor = manifest.mesh_3d.target_height_m / current_height

    center_x = float((bmin[0] + bmax[0]) * 0.5)
    center_z = float((bmin[2] + bmax[2]) * 0.5)
    if manifest.mesh_3d.pivot == "center":
        pivot_y = float((bmin[1] + bmax[1]) * 0.5)
    else:  # bottom_center
        pivot_y = float(bmin[1])

    from PIL import Image

    albedo_img = Image.open(pbr_maps["albedo"]).convert("RGB") if pbr_maps and "albedo" in pbr_maps else None
    normal_img = Image.open(pbr_maps["normal"]).convert("RGB") if pbr_maps and "normal" in pbr_maps else None
    emissive_img = Image.open(pbr_maps["emissive"]).convert("RGB") if pbr_maps and "emissive" in pbr_maps else None

    scene = trimesh.Scene()
    total_verts = 0
    total_faces = 0

    for group_name, mesh in combined_parts.items():
        mesh.apply_translation((-center_x, -pivot_y, -center_z))
        mesh.apply_scale(scale_factor)
        uv = _assign_box_uvs(mesh)

        if group_name == "body_primary":
            mat = PBRMaterial(
                name="M_Primary_PBR",
                baseColorFactor=_hex_rgba(p.primary_color),
                baseColorTexture=albedo_img,
                normalTexture=normal_img,
                metallicFactor=max(0.05, p.metallic_level * 0.45),
                roughnessFactor=min(0.95, 0.42 + p.wear_amount * 0.45),
            )
        elif group_name == "armor_secondary":
            mat = PBRMaterial(
                name="M_Armor_PBR",
                baseColorFactor=_hex_rgba(p.secondary_color),
                normalTexture=normal_img,
                metallicFactor=min(1.0, 0.35 + p.metallic_level * 0.65),
                roughnessFactor=max(0.15, 0.25 + p.wear_amount * 0.35),
            )
        else:
            em_rgb = [c / 255.0 for c in _hex_rgba(p.emissive_color)[:3]]
            mat = PBRMaterial(
                name="M_Emissive_Rune",
                baseColorFactor=_hex_rgba(p.emissive_color),
                emissiveFactor=em_rgb,
                emissiveTexture=emissive_img,
                metallicFactor=0.1,
                roughnessFactor=0.2,
            )

        mesh.visual = TextureVisuals(uv=uv, material=mat)
        scene.add_geometry(mesh, node_name=group_name, geom_name=group_name)
        total_verts += len(mesh.vertices)
        total_faces += len(mesh.faces)

    bounds = scene.bounds
    dims = bounds[1] - bounds[0]
    stats = {
        "archetype": p.archetype,
        "parts": list(combined_parts.keys()),
        "vertices": total_verts,
        "triangles": total_faces,
        "bounds_min": [round(float(x), 4) for x in bounds[0]],
        "bounds_max": [round(float(x), 4) for x in bounds[1]],
        "dimensions_m": [round(float(x), 4) for x in dims],
    }
    return scene, stats


def decimate_scene_lod(scene: trimesh.Scene, ratio: float) -> trimesh.Scene:
    """Produces a lower-triangle LOD scene via vertex-grid clustering while preserving materials."""
    if ratio >= 0.99:
        return scene.copy()

    lod_scene = trimesh.Scene()
    for name, geom in scene.geometry.items():
        if not isinstance(geom, trimesh.Trimesh) or len(geom.faces) < 24:
            lod_scene.add_geometry(geom.copy(), node_name=name, geom_name=name)
            continue

        # Fast deterministic vertex quantization clustering for guaranteed triangle reduction
        m = geom.copy()
        span = np.maximum(m.bounds[1] - m.bounds[0], 1e-4)
        grid_res = max(6, int(round(28 * math.sqrt(ratio))))
        cell = span / grid_res
        quant = np.round((m.vertices - m.bounds[0]) / cell).astype(np.int64)
        _, inv, counts = np.unique(quant, axis=0, return_inverse=True, return_counts=True)

        # Average vertex positions & UVs per cluster
        new_verts = np.zeros((len(counts), 3), dtype=np.float64)
        np.add.at(new_verts, inv, m.vertices)
        new_verts /= counts[:, None]

        new_faces = inv[m.faces]
        # Drop degenerate collapsed triangles
        valid_mask = (
            (new_faces[:, 0] != new_faces[:, 1])
            & (new_faces[:, 1] != new_faces[:, 2])
            & (new_faces[:, 0] != new_faces[:, 2])
        )
        new_faces = new_faces[valid_mask]
        if len(new_faces) < 4:
            lod_scene.add_geometry(geom.copy(), node_name=name, geom_name=name)
            continue

        reduced = trimesh.Trimesh(vertices=new_verts, faces=new_faces, process=True)
        uv = _assign_box_uvs(reduced)
        mat = getattr(geom.visual, "material", None)
        reduced.visual = TextureVisuals(uv=uv, material=mat)
        lod_scene.add_geometry(reduced, node_name=name, geom_name=name)

    return lod_scene
