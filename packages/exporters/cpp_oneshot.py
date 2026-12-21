"""Pure C++ One-Shot Exporter (Metres, Y-up, +Z forward, ymin = 0.0, Material-ID edge table).

Bridges Asset Foundry's default -Z forward game/glTF scenes (and native +Z scenes) into the
strict coordinate & metadata contract required by THE STRAYS C++20 2.5D comic renderer (§5.0–5.3).
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import trimesh

from packages.core.schema import AssetManifest


def _clone_to_yup_posz(scene: trimesh.Scene, source_facing: str) -> trimesh.Scene:
    """Returns a scene guaranteed to be Y-up, +Z forward, metres, and grounded at ymin = 0.0."""
    out = trimesh.Scene()
    needs_flip_y180 = source_facing.strip().upper() == "-Z"
    rot = trimesh.transformations.rotation_matrix(math.pi, [0, 1, 0]) if needs_flip_y180 else None

    geoms: list[tuple[str, trimesh.Trimesh]] = []
    for name, geom in scene.geometry.items():
        if not isinstance(geom, trimesh.Trimesh):
            continue
        m = geom.copy()
        if rot is not None:
            m.apply_transform(rot)
        geoms.append((name, m))

    if geoms:
        all_v = np.vstack([m.vertices for _, m in geoms])
        ymin = float(all_v[:, 1].min())
        if abs(ymin) > 1e-6:
            for _, m in geoms:
                m.apply_translation((0.0, -ymin, 0.0))

    for name, m in geoms:
        out.add_geometry(m, node_name=name, geom_name=name)
    return out


def export_cpp_oneshot(
    manifest: AssetManifest,
    scene: trimesh.Scene,
    pbr_maps: dict[str, str],
    rig_data: dict[str, Any],
    out_dir: Path,
) -> dict[str, str]:
    """Exports Y-up +Z-forward .glb + C++20 comic material-ID / rig sidecar manifest."""
    out_dir.mkdir(parents=True, exist_ok=True)
    artifacts: dict[str, str] = {}

    cpp_scene = _clone_to_yup_posz(scene, manifest.mesh_3d.facing)
    glb_path = out_dir / f"{manifest.id}_cpp_yup_posz.glb"
    cpp_scene.export(glb_path)
    artifacts["cpp_oneshot_glb"] = str(glb_path)

    bounds = cpp_scene.bounds
    dims = bounds[1] - bounds[0]

    # Build deterministic material-ID table for the C++20 depth+normal+material-ID ink shader
    parts_meta: list[dict[str, Any]] = []
    total_tris = 0
    for mat_id, (name, geom) in enumerate(cpp_scene.geometry.items(), start=1):
        if not isinstance(geom, trimesh.Trimesh):
            continue
        tris = len(geom.faces)
        total_tris += tris
        is_wardrobe = name.startswith("wardrobe_") or name.startswith("garment_")
        parts_meta.append(
            {
                "material_id": mat_id,
                "mesh_name": name,
                "triangles": tris,
                "is_wardrobe_mesh": is_wardrobe,
                "ink_weight": "hero_silhouette" if not is_wardrobe else "wardrobe_crease",
            }
        )

    bone_names = [b["name"] for b in rig_data.get("bones", [])]
    tail_bones = [n for n in bone_names if n.startswith("tail_")]
    ear_bones = [n for n in bone_names if n.startswith("ear_crown_")]

    sidecar = {
        "schema_version": "strays_cpp_asset_v1",
        "asset_id": manifest.id,
        "name": manifest.name,
        "version": manifest.version,
        "style_bible": manifest.style_bible,
        "coordinate_system": {
            "units": "meters",
            "up_axis": "+Y",
            "forward_axis": "+Z",
            "source_facing": manifest.mesh_3d.facing,
            "rotated_y180_on_export": manifest.mesh_3d.facing.strip().upper() == "-Z",
            "ymin_m": round(float(bounds[0][1]), 5),
        },
        "bounds_min_m": [round(float(x), 4) for x in bounds[0]],
        "bounds_max_m": [round(float(x), 4) for x in bounds[1]],
        "dimensions_m": [round(float(x), 4) for x in dims],
        "glb_file": glb_path.name,
        "total_triangles": total_tris,
        "anatomy_locks": {
            "human_ears": False,
            "separate_wardrobe_meshes": any(p["is_wardrobe_mesh"] for p in parts_meta),
            "tail_attachment": "pelvis_sacrum" if tail_bones else "none",
            "tail_bone_count": len(tail_bones),
            "crown_ear_bone_count": len(ear_bones),
        },
        "parts": parts_meta,
        "rig": {
            "template": rig_data.get("template", "static"),
            "bone_count": len(bone_names),
            "rhubarb_visemes": ["A", "B", "C", "D", "E", "F", "G", "H", "X"],
            "hand_key_consonants": ["MBP_Closed", "FV_Contact"],
            "micro_acting_targets": [
                "Ear_Tuft_Flare",
                "Ear_Flatten",
                "Ear_Swivel_Back",
                "Ear_Snap_Upright",
                "Tail_Coil_Grip",
                "Pupil_Slit_Needle",
                "Fang_Smirk",
            ],
        },
        "pbr_maps": {k: Path(v).name for k, v in pbr_maps.items()},
    }

    meta_path = out_dir / f"{manifest.id}_cpp_manifest.json"
    meta_path.write_text(json.dumps(sidecar, indent=2), encoding="utf-8")
    artifacts["cpp_oneshot_manifest"] = str(meta_path)
    return artifacts
