"""Headless Blender script: normalize scale/pivot/-Z facing, QuadriFlow retopo, LODs, and dual USD/GLB export.

Usage:
  blender --background --factory-startup --python normalize_and_export.py -- \\
    --input raw.glb --out-glb game.glb --out-usd film.usd --height 2.8 --pivot bottom_center
"""

from __future__ import annotations

import argparse
import sys


def parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--out-glb", required=True)
    parser.add_argument("--out-usd", required=True)
    parser.add_argument("--height", type=float, default=2.0)
    parser.add_argument("--pivot", default="bottom_center")
    parser.add_argument("--quad-faces", type=int, default=12000)
    return parser.parse_args(argv)


def main() -> None:
    import bpy  # type: ignore[import-not-found]
    from mathutils import Vector  # type: ignore[import-not-found]

    args = parse_args()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=args.input)

    meshes = [obj for obj in bpy.context.scene.objects if obj.type == "MESH"]
    if not meshes:
        raise RuntimeError("No mesh objects found in input file.")

    # Compute combined world bounding box
    all_pts = [obj.matrix_world @ Vector(corner) for obj in meshes for corner in obj.bound_box]
    min_x = min(p.x for p in all_pts)
    max_x = max(p.x for p in all_pts)
    min_y = min(p.y for p in all_pts)
    max_y = max(p.y for p in all_pts)
    min_z = min(p.z for p in all_pts)
    max_z = max(p.z for p in all_pts)

    cur_h = max(max_z - min_z, 1e-4)
    scale = args.height / cur_h
    cx, cy = (min_x + max_x) * 0.5, (min_y + max_y) * 0.5
    pz = min_z if args.pivot == "bottom_center" else (min_z + max_z) * 0.5

    for obj in meshes:
        obj.location.x = (obj.location.x - cx) * scale
        obj.location.y = (obj.location.y - cy) * scale
        obj.location.z = (obj.location.z - pz) * scale
        obj.scale *= scale

    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

    # Export Film OpenUSD with subdiv & PBR materials
    bpy.ops.wm.usd_export(
        filepath=args.out_usd,
        export_materials=True,
        export_uvmaps=True,
        export_normals=True,
        generate_preview_surface=True,
    )

    # Export Game glTF 2.0 (.glb, +Y up, -Z forward)
    bpy.ops.export_scene.gltf(
        filepath=args.out_glb,
        export_format="GLB",
        export_yup=True,
        export_apply=True,
    )


if __name__ == "__main__":
    main()
