"""Unified Studio Wardrobe, Head-Swap, and Rigid Prop CLI for Asset Foundry.

Examples:
  # 1. Lock Thomas Hale's hero head onto Victor Hale's wardrobe (identical twin parity or costume variant)
  python -m studio.assets.wardrobe head-swap \\
    --head-blend builds/echoes_of_1928/assets/characters/thomas_hale/thomas_hale_film_lookdev.blend \\
    --body-blend builds/echoes_of_1928/assets/characters/victor_hale/victor_hale_film_lookdev.blend \\
    --out-blend builds/echoes_of_1928/assets/characters/victor_hale/victor_hale_twin_locked.blend \\
    --out-id victor_hale_twin_locked --preview twin_preview.png

  # 2. Attach a rigid prop (.glb/.fbx/.obj) directly to a Mixamo bone (zero stretching)
  python -m studio.assets.wardrobe attach-prop \\
    --input-blend dr_arthur_crane_film_lookdev.blend \\
    --prop-file spectacles.glb --prop-name spectacles --bone mixamorig:Head \\
    --out-blend dr_arthur_crane_props.blend

  # 3. Fit a separate garment (.glb/.fbx/.obj) onto any rigged actor with skin-weight transfer + cloth hem sim
  python -m studio.assets.wardrobe fit-garment \\
    --actor-blend clara_voss_film_lookdev.blend \\
    --garment noir_cape.glb --garment-name noir_velvet_cape --slot cape \\
    --auto-fit --cloth-sim-hem --cloth-material silk \\
    --out-blend clara_voss_with_cape.blend --pose-test --preview cape_preview.png
"""

from __future__ import annotations

import argparse
from packages.blender_workers.runner import run_blender_script


def main() -> None:
    parser = argparse.ArgumentParser(description="Asset Foundry Studio Wardrobe & Head-Swap CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    # head-swap
    p_hs = sub.add_parser("head-swap", help="Lock Hero Head from one rigged .blend onto another costume .blend")
    p_hs.add_argument("--head-blend", required=True)
    p_hs.add_argument("--body-blend", required=True)
    p_hs.add_argument("--out-blend", required=True)
    p_hs.add_argument("--out-id", default="character_variant")
    p_hs.add_argument("--neck-offset-m", type=float, default=0.0)
    p_hs.add_argument("--preview", default="")
    p_hs.add_argument("--samples", type=int, default=20)

    # attach-prop
    p_ap = sub.add_parser("attach-prop", help="Rigidly parent an external prop (.glb/.fbx/.obj) to a Mixamo bone")
    p_ap.add_argument("--input-blend", required=True)
    p_ap.add_argument("--prop-file", required=True)
    p_ap.add_argument("--prop-name", required=True)
    p_ap.add_argument("--bone", default="mixamorig:Head")
    p_ap.add_argument("--offset-xyz", default="0,0,0")
    p_ap.add_argument("--rot-xyz", default="0,0,0")
    p_ap.add_argument("--scale", type=float, default=1.0)
    p_ap.add_argument("--out-blend", required=True)
    p_ap.add_argument("--preview", default="")

    # detach-prop
    p_dp = sub.add_parser("detach-prop", help="Split a bounding box region out of a fused mesh and rigidly bone-parent it")
    p_dp.add_argument("--input-blend", required=True)
    p_dp.add_argument("--prop-name", required=True)
    p_dp.add_argument("--bone", default="mixamorig:Head")
    p_dp.add_argument("--box-min", required=True, help="x,y,z world min")
    p_dp.add_argument("--box-max", required=True, help="x,y,z world max")
    p_dp.add_argument("--out-blend", required=True)

    # tag-zones
    p_tz = sub.add_parser("tag-zones", help="Auto-paint 6 anatomical ZONE_* vertex groups onto a rigged actor")
    p_tz.add_argument("--actor-blend", required=True)
    p_tz.add_argument("--out-blend", required=True)

    # fit-garment
    p_fg = sub.add_parser("fit-garment", help="Auto-fit separate garment + transfer skin weights + optional cloth sim")
    p_fg.add_argument("--actor-blend", required=True)
    p_fg.add_argument("--garment", required=True)
    p_fg.add_argument("--garment-name", required=True)
    p_fg.add_argument("--slot", default="torso_coat")
    p_fg.add_argument("--mask-zones", default="")
    p_fg.add_argument("--auto-fit", action="store_true")
    p_fg.add_argument("--scale-mult", type=float, default=1.0)
    p_fg.add_argument("--offset-xyz", default="0,0,0")
    p_fg.add_argument("--cloth-sim-hem", action="store_true")
    p_fg.add_argument("--cloth-material", default="wool")
    p_fg.add_argument("--pose-test", action="store_true")
    p_fg.add_argument("--out-blend", required=True)
    p_fg.add_argument("--preview", default="")
    p_fg.add_argument("--samples", type=int, default=20)

    args = parser.parse_args()

    if args.command == "head-swap":
        cli_args = [
            "--mode", "head_swap",
            "--head-blend", args.head_blend,
            "--body-blend", args.body_blend,
            "--out-blend", args.out_blend,
            "--out-id", args.out_id,
            "--neck-offset-m", str(args.neck_offset_m),
            "--preview-samples", str(args.samples),
        ]
        if args.preview:
            cli_args += ["--render-preview", args.preview]
        res = run_blender_script("head_swap_and_props.py", cli_args)
    elif args.command == "attach-prop":
        cli_args = [
            "--mode", "attach_prop",
            "--input-blend", args.input_blend,
            "--prop-file", args.prop_file,
            "--prop-name", args.prop_name,
            "--bone", args.bone,
            f"--offset-xyz={args.offset_xyz}",
            f"--rot-xyz={args.rot_xyz}",
            "--scale", str(args.scale),
            "--out-blend", args.out_blend,
        ]
        if args.preview:
            cli_args += ["--render-preview", args.preview]
        res = run_blender_script("head_swap_and_props.py", cli_args)
    elif args.command == "detach-prop":
        res = run_blender_script(
            "head_swap_and_props.py",
            [
                "--mode", "detach_prop",
                "--input-blend", args.input_blend,
                "--prop-name", args.prop_name,
                "--bone", args.bone,
                f"--box-min={args.box_min}",
                f"--box-max={args.box_max}",
                "--out-blend", args.out_blend,
            ],
        )
    elif args.command == "tag-zones":
        res = run_blender_script(
            "wardrobe_transfer.py",
            ["--mode", "tag_zones", "--actor-blend", args.actor_blend, "--out-blend", args.out_blend],
        )
    else:
        cli_args = [
            "--mode", "fit_garment",
            "--actor-blend", args.actor_blend,
            "--garment", args.garment,
            "--garment-name", args.garment_name,
            "--slot", args.slot,
            "--mask-zones", args.mask_zones,
            "--scale-mult", str(args.scale_mult),
            f"--offset-xyz={args.offset_xyz}",
            "--cloth-material", args.cloth_material,
            "--out-blend", args.out_blend,
            "--preview-samples", str(args.samples),
        ]
        if args.auto_fit:
            cli_args.append("--auto-fit")
        if args.cloth_sim_hem:
            cli_args.append("--cloth-sim-hem")
        if args.pose_test:
            cli_args.append("--pose-test")
        if args.preview:
            cli_args += ["--render-preview", args.preview]
        res = run_blender_script("wardrobe_transfer.py", cli_args)

    for line in res.stdout.splitlines():
        if any(tok in line for tok in ("HEAD_SWAP_OK", "ATTACH_PROP_OK", "DETACH_PROP_OK", "TAG_ZONES_OK", "WARDROBE_FIT_OK")):
            print(line)


if __name__ == "__main__":
    main()
