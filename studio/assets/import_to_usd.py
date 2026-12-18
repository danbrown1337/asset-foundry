#!/usr/bin/env python3
"""Echoes of 1928 Studio USD Ingestion CLI (`studio/assets/import_to_usd.py`).

Implements Section 5 of Doc ID 002_echoes_of_1928:
Packages raw character `.glb` assets from `assets/characters/<id>/source.glb` (or directly
from Asset Foundry builds) into versioned production OpenUSD structures:
  assets/characters/<character_id>/v001/<character_id>.usda
with clamped real-world metric heights (1.68m Clara, 1.80m Julian, 1.82m Crane, 1.83m Thomas/Victor).
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

FOUNDRY_ROOT = Path(__file__).resolve().parents[2]
if str(FOUNDRY_ROOT) not in sys.path:
    sys.path.insert(0, str(FOUNDRY_ROOT))

from packages.core.dag import PipelineRunner
from packages.core.storage import load_manifest

ECHOES_CHARACTERS = [
    "dr_arthur_crane",
    "julian_vance",
    "clara_voss",
    "thomas_hale",
    "victor_hale",
]


def package_character(character_id: str, output_root: Path, version_tag: str = "v001") -> dict[str, str]:
    manifest = load_manifest(character_id)
    runner = PipelineRunner()
    record = runner.get_latest_build(character_id)
    if record is None:
        record = runner.run(manifest)

    char_dir = output_root / "assets" / "characters" / character_id
    ver_dir = char_dir / version_tag
    tex_dir = ver_dir / "textures"
    plates_dir = char_dir / "plates"
    for d in (char_dir, ver_dir, tex_dir, plates_dir):
        d.mkdir(parents=True, exist_ok=True)

    # 1. Raw source.glb + native all-quad source_quad.fbx + rigged Mixamo FBX/GLB (Section 5 incoming paths)
    src_glb = Path(record.outputs["game_glb"])
    dst_source_glb = char_dir / "source.glb"
    shutil.copy2(src_glb, dst_source_glb)
    if "tripo_quad_fbx" in record.outputs and Path(record.outputs["tripo_quad_fbx"]).exists():
        fbx_src = Path(record.outputs["tripo_quad_fbx"])
        shutil.copy2(fbx_src, char_dir / "source_quad.fbx")
        stage_dir = fbx_src.parent
        for extra_name in ("rigged_mixamo.fbx", "rigged_mixamo.glb", "tripo_render.webp"):
            extra_p = stage_dir / extra_name
            if extra_p.exists():
                shutil.copy2(extra_p, char_dir / extra_name)

    # 2. Versioned production OpenUSD (.usda) + film package JSON
    src_usd = Path(record.outputs["film_usd"])
    dst_usd = ver_dir / f"{character_id}.usda"
    shutil.copy2(src_usd, dst_usd)
    if "film_package_json" in record.outputs:
        shutil.copy2(record.outputs["film_package_json"], ver_dir / f"{character_id}_film_package.json")

    # 3. PBR texture maps alongside USD
    for tex_key in ("albedo", "normal", "roughness", "metallic", "ao", "height", "emissive", "orm"):
        if tex_key in record.outputs and Path(record.outputs[tex_key]).exists():
            shutil.copy2(record.outputs[tex_key], tex_dir / f"{tex_key}.png")

    # 4. Pre-flight cropped orthographic plates (frontal_plate.png + RGBA cutout for Meshy/Tripo/Hunyuan3D)
    for plate_key in ("turnaround_sheet", "frontal_plate", "frontal_plate_rgba", "three_quarter_plate", "side_plate", "back_plate"):
        if plate_key in record.outputs and Path(record.outputs[plate_key]).exists():
            shutil.copy2(record.outputs[plate_key], plates_dir / f"{plate_key}.png")

    return {
        "character_id": character_id,
        "height_m": f"{manifest.mesh_3d.target_height_m:.2f}",
        "source_glb": str(dst_source_glb),
        "usd": str(dst_usd),
        "plates_dir": str(plates_dir),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Package Echoes of 1928 characters into OpenUSD studio layout.")
    parser.add_argument(
        "characters",
        nargs="*",
        default=ECHOES_CHARACTERS,
        help="Character IDs to package (default: all 5 Echoes of 1928 characters)",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=FOUNDRY_ROOT / "builds" / "echoes_of_1928",
        help="Output project root (creates assets/characters/<id>/source.glb & v001/<id>.usda)",
    )
    parser.add_argument("--version-tag", default="v001")
    args = parser.parse_args()

    for cid in args.characters:
        info = package_character(cid, args.out, version_tag=args.version_tag)
        print(f"[OK] {info['character_id']} ({info['height_m']}m) -> {info['usd']}")


if __name__ == "__main__":
    main()
