"""Real-Time Game Engine Exporter (Godot 4.8+ / Unreal / Unity .glb + LOD0-LOD2 + metadata)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import trimesh

from packages.core.schema import AssetManifest
from packages.providers.procedural_bpy.generator import decimate_scene_lod


def _scene_tri_count(scene: trimesh.Scene) -> int:
    return sum(len(g.faces) for g in scene.geometry.values() if isinstance(g, trimesh.Trimesh))


def export_game_glb(
    manifest: AssetManifest,
    scene: trimesh.Scene,
    pbr_maps: dict[str, str],
    rig_data: dict[str, Any],
    out_dir: Path,
) -> dict[str, str]:
    """Exports LOD0, LOD1, LOD2 binary glTF 2.0 (.glb) assets plus Godot drop-in sidecar metadata."""
    out_dir.mkdir(parents=True, exist_ok=True)
    artifacts: dict[str, str] = {}

    # LOD0 (Hero / primary drop-in .glb)
    lod0_path = out_dir / f"{manifest.id}.glb"
    scene.export(lod0_path)
    artifacts["game_glb"] = str(lod0_path)
    artifacts["game_glb_lod0"] = str(lod0_path)

    # LOD1 (~55% detail) & LOD2 (~28% detail)
    lod1_scene = decimate_scene_lod(scene, ratio=0.52)
    lod1_path = out_dir / f"{manifest.id}_lod1.glb"
    lod1_scene.export(lod1_path)
    artifacts["game_glb_lod1"] = str(lod1_path)

    lod2_scene = decimate_scene_lod(scene, ratio=0.26)
    lod2_path = out_dir / f"{manifest.id}_lod2.glb"
    lod2_scene.export(lod2_path)
    artifacts["game_glb_lod2"] = str(lod2_path)

    # Engine metadata sidecar (directly compatible with Godot 4.8 / Iron Breach AssetLoader)
    meta_path = out_dir / f"{manifest.id}_game_manifest.json"
    bounds = scene.bounds
    dims = bounds[1] - bounds[0]
    meta_path.write_text(
        json.dumps(
            {
                "asset_id": manifest.id,
                "version": manifest.version,
                "engine_targets": ["godot_4.8", "unreal_5", "unity_6"],
                "drop_in_path": manifest.export.godot_drop_in_path,
                "facing": manifest.mesh_3d.facing,
                "pivot": manifest.mesh_3d.pivot,
                "dimensions_m": [round(float(x), 4) for x in dims],
                "lods": {
                    "lod0": {"file": lod0_path.name, "triangles": _scene_tri_count(scene)},
                    "lod1": {"file": lod1_path.name, "triangles": _scene_tri_count(lod1_scene)},
                    "lod2": {"file": lod2_path.name, "triangles": _scene_tri_count(lod2_scene)},
                },
                "animations": manifest.rig.animations if manifest.rig.enabled else [],
                "rig_template": manifest.rig.template if manifest.rig.enabled else "static",
                "bone_count": len(rig_data.get("bones", [])),
                "pbr_maps": {k: Path(v).name for k, v in pbr_maps.items()},
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    artifacts["game_manifest_json"] = str(meta_path)
    return artifacts
