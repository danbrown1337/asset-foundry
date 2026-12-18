"""Batch-prepare all 5 Echoes of 1928 characters for Blender Cycles AgX film production.

Runs `packages/blender_workers/film_lookdev_prep.py` via headless Blender 4.x on each
Mixamo-rigged character to generate:
  - `builds/echoes_of_1928/assets/characters/<id>/<id>_film_lookdev.blend`
  - `builds/echoes_of_1928/assets/characters/<id>/cycles_agx_preview.png`
  - `builds/echoes_of_1928/shots/m01_sh_010/m01_sh_010_staging.blend`
  - `builds/echoes_of_1928/shots/m01_sh_010/m01_sh_010_preview.png`
"""

from __future__ import annotations

import argparse
from pathlib import Path

from packages.blender_workers.runner import run_blender_script

CAST_FILM_SPECS = [
    ("dr_arthur_crane", 1.82, "hypno_study_present", "wool", 0.0),
    ("julian_vance", 1.80, "hypno_study_present", "wool", 0.0),
    ("clara_voss", 1.68, "noir_1928", "silk", 0.0),
    ("thomas_hale", 1.83, "noir_1928", "wool", 0.0),
    ("victor_hale", 1.83, "noir_1928", "wool", 0.0),
]


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare Echoes of 1928 Cycles AgX .blend film assets")
    parser.add_argument("--studio-root", default="builds/echoes_of_1928")
    parser.add_argument("--only", nargs="*", help="Optional subset of character IDs")
    parser.add_argument("--samples", type=int, default=24, help="Preview Cycles samples")
    parser.add_argument("--rotate-z-deg", type=float, default=0.0, help="Global Z rotation override")
    parser.add_argument("--skip-scene01", action="store_true")
    args = parser.parse_args()

    studio_root = Path(args.studio_root).resolve()
    chars_dir = studio_root / "assets" / "characters"
    selected = set(args.only) if args.only else {c[0] for c in CAST_FILM_SPECS}

    for char_id, height, palette, cloth_type, rot_z in CAST_FILM_SPECS:
        if char_id not in selected:
            continue
        char_dir = chars_dir / char_id
        rigged_fbx = char_dir / "rigged_mixamo.fbx"
        if not rigged_fbx.exists():
            raise FileNotFoundError(f"Missing rigged FBX: {rigged_fbx}")

        out_blend = char_dir / f"{char_id}_film_lookdev.blend"
        out_prev = char_dir / "cycles_agx_preview.png"
        print(f"=== Preparing {char_id} ({height}m, {palette}, {cloth_type}) ===")
        res = run_blender_script(
            "film_lookdev_prep.py",
            [
                "--mode", "character",
                "--input", str(rigged_fbx),
                "--out-blend", str(out_blend),
                "--character-id", char_id,
                "--height", str(height),
                "--palette", palette,
                "--cloth-type", cloth_type,
                "--rotate-z-deg", str(rot_z + args.rotate_z_deg),
                "--render-preview", str(out_prev),
                "--preview-samples", str(args.samples),
                "--preview-res", "640",
            ],
            timeout_s=360,
        )
        for line in res.stdout.splitlines():
            if "FILM_PREP_OK" in line:
                print(line)

    if not args.skip_scene01:
        crane_blend = chars_dir / "dr_arthur_crane" / "dr_arthur_crane_film_lookdev.blend"
        julian_blend = chars_dir / "julian_vance" / "julian_vance_film_lookdev.blend"
        if crane_blend.exists() and julian_blend.exists():
            shot_dir = studio_root / "shots" / "m01_sh_010"
            shot_dir.mkdir(parents=True, exist_ok=True)
            out_shot = shot_dir / "m01_sh_010_staging.blend"
            out_prev = shot_dir / "m01_sh_010_preview.png"
            print("=== Building Scene 1 (m01_sh_010) Staging Blend ===")
            res = run_blender_script(
                "film_lookdev_prep.py",
                [
                    "--mode", "scene01",
                    "--crane-blend", str(crane_blend),
                    "--julian-blend", str(julian_blend),
                    "--out-blend", str(out_shot),
                    "--render-preview", str(out_prev),
                    "--preview-samples", str(args.samples),
                ],
                timeout_s=360,
            )
            for line in res.stdout.splitlines():
                if "SCENE01_STAGING_OK" in line:
                    print(line)


if __name__ == "__main__":
    main()
