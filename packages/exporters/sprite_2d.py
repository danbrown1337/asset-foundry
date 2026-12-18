"""3D-to-2D Sprite Sheet, Normal-Map Sprite Atlas, and UI Portrait Exporter."""

from __future__ import annotations

import json
from pathlib import Path

import trimesh
from PIL import Image

from packages.core.schema import AssetManifest
from packages.providers.concept_2d.providers import _project_mesh_view


def export_sprite_2d(
    manifest: AssetManifest,
    scene: trimesh.Scene,
    out_dir: Path,
) -> dict[str, str]:
    """Renders an 8-direction orthographic 2D sprite sheet, matching tangent normal sheet, and UI portrait."""
    out_dir.mkdir(parents=True, exist_ok=True)
    frame_size = 256
    directions = [
        ("S", 180.0),
        ("SW", 135.0),
        ("W", 90.0),
        ("NW", 45.0),
        ("N", 0.0),
        ("NE", 315.0),
        ("E", 270.0),
        ("SE", 225.0),
    ]

    cols, rows = 4, 2
    albedo_sheet = Image.new("RGBA", (frame_size * cols, frame_size * rows), (0, 0, 0, 0))
    normal_sheet = Image.new("RGBA", (frame_size * cols, frame_size * rows), (128, 128, 255, 255))

    frames_meta = []
    for idx, (dir_name, yaw) in enumerate(directions):
        r, c = divmod(idx, cols)
        frame = _project_mesh_view(
            scene,
            yaw_deg=yaw,
            pitch_deg=-15.0,
            panel_w=frame_size,
            panel_h=frame_size,
            bg_rgb=(14, 17, 24),
            emissive_hex=manifest.mesh_3d.procedural.emissive_color,
            normal_mode=False,
        )
        n_frame = _project_mesh_view(
            scene,
            yaw_deg=yaw,
            pitch_deg=-15.0,
            panel_w=frame_size,
            panel_h=frame_size,
            bg_rgb=(128, 128, 255),
            normal_mode=True,
        )
        albedo_sheet.paste(frame, (c * frame_size, r * frame_size))
        normal_sheet.paste(n_frame, (c * frame_size, r * frame_size))
        frames_meta.append(
            {
                "name": f"{manifest.id}_{dir_name}",
                "direction": dir_name,
                "yaw_deg": yaw,
                "x": c * frame_size,
                "y": r * frame_size,
                "w": frame_size,
                "h": frame_size,
            }
        )

    sheet_path = out_dir / f"{manifest.id}_sprites.png"
    normal_path = out_dir / f"{manifest.id}_sprites_normal.png"
    albedo_sheet.save(sheet_path)
    normal_sheet.save(normal_path)

    # 3/4 Hero UI Portrait / Card Thumbnail
    portrait = _project_mesh_view(
        scene,
        yaw_deg=152.0,
        pitch_deg=-10.0,
        panel_w=512,
        panel_h=512,
        bg_rgb=(16, 20, 30),
        emissive_hex=manifest.mesh_3d.procedural.emissive_color,
    )
    portrait_path = out_dir / f"{manifest.id}_portrait.png"
    portrait.save(portrait_path)

    atlas_path = out_dir / f"{manifest.id}_sprites.json"
    atlas_path.write_text(
        json.dumps(
            {
                "asset_id": manifest.id,
                "version": manifest.version,
                "albedo_sheet": sheet_path.name,
                "normal_sheet": normal_path.name,
                "frame_size": frame_size,
                "frames": frames_meta,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    return {
        "sprite_sheet": str(sheet_path),
        "sprite_normal_sheet": str(normal_path),
        "portrait_2d": str(portrait_path),
        "sprite_atlas_json": str(atlas_path),
    }
