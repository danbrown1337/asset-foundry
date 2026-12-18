"""Unreal Engine 5.4+ Editor Python Bridge for Asset Foundry / Echoes of 1928.

Run inside Unreal Engine Editor via:
  Tools -> Execute Python Script -> unreal_sequencer_import.py

Automatically batch-imports all Mixamo-rigged character FBX files from an Atlas or
local Asset Foundry directory into `/Game/EchoesOf1928/Characters/<id>/`, configures
Skeletal Meshes + textures + physics assets, and creates a starter Level Sequence
(`SEQ_m01_sh_010`) ready for Sequencer & Movie Render Queue (MRQ) 16-bit EXR rendering.
"""

from __future__ import annotations

import os
from pathlib import Path

CHARACTERS = [
    ("dr_arthur_crane", (-95.0, 55.0, 0.0), -25.0),
    ("julian_vance", (95.0, -35.0, 0.0), 150.0),
    ("clara_voss", (0.0, 220.0, 0.0), 0.0),
    ("thomas_hale", (-180.0, 220.0, 0.0), 0.0),
    ("victor_hale", (180.0, 220.0, 0.0), 0.0),
]


def import_echoes_cast_to_ue5(source_root: str | None = None) -> dict[str, str]:
    """Import all rigged Mixamo FBX characters into UE5 Content Browser."""
    import unreal  # type: ignore[import-not-found]

    root = Path(source_root or os.getenv("ATLAS_ECHOES_ROOT", "Z:/echoes_of_1928/assets/characters"))
    asset_tools = unreal.AssetToolsHelpers.get_asset_tools()
    imported: dict[str, str] = {}

    for char_id, _, _ in CHARACTERS:
        fbx_path = root / char_id / "rigged_mixamo.fbx"
        if not fbx_path.exists():
            unreal.log_warning(f"[AssetFoundry] Skipping {char_id}: missing {fbx_path}")
            continue

        dest_path = f"/Game/EchoesOf1928/Characters/{char_id}"
        task = unreal.AssetImportTask()
        task.filename = str(fbx_path)
        task.destination_path = dest_path
        task.destination_name = f"SK_{char_id}"
        task.replace_existing = True
        task.automated = True
        task.save = True

        opts = unreal.FbxImportUI()
        opts.import_mesh = True
        opts.import_as_skeletal = True
        opts.import_materials = True
        opts.import_textures = True
        opts.import_animations = False
        opts.mesh_type_to_import = unreal.FBXImportType.FBXIT_SKELETAL_MESH
        opts.skeletal_mesh_import_data.import_content_type = unreal.FBXImportContentType.FBXICT_ALL
        opts.skeletal_mesh_import_data.update_skeleton_reference_pose = True
        opts.skeletal_mesh_import_data.use_t0_as_ref_pose = True
        opts.skeletal_mesh_import_data.convert_scene = True
        task.options = opts

        asset_tools.import_asset_tasks([task])
        imported[char_id] = f"{dest_path}/SK_{char_id}"
        unreal.log(f"[AssetFoundry] Imported UE5 Skeletal Mesh: {imported[char_id]}")

    # Create starter Level Sequence for Scene 1 (m01_sh_010)
    seq_path = "/Game/EchoesOf1928/Sequences"
    seq_name = "SEQ_m01_sh_010"
    if not unreal.EditorAssetLibrary.does_asset_exist(f"{seq_path}/{seq_name}"):
        factory = unreal.LevelSequenceFactoryNew()
        seq = asset_tools.create_asset(seq_name, seq_path, unreal.LevelSequence, factory)
        if seq:
            seq.set_display_rate(unreal.FrameRate(24, 1))
            seq.set_playback_start(0)
            seq.set_playback_end(240)
            unreal.EditorAssetLibrary.save_loaded_asset(seq)
            unreal.log(f"[AssetFoundry] Created 24fps Level Sequence: {seq_path}/{seq_name}")

    return imported


if __name__ == "__main__":
    import_echoes_cast_to_ue5()
