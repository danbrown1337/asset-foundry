"""Headless Blender 4.x Head-Swap & Rigid Prop Detach / Attach Worker.

Solves two real-world AI-character film production bottlenecks:
  1. `head_swap`: Locks 100% identical facial identity (and facial Shape Keys) across
     multiple costume variants OR twin characters (e.g., locking Thomas Hale's hero head
     onto Victor Hale's wardrobe, or locking Dr. Crane Outfit #1's head onto Outfit #2).
     Both characters share the 23-bone `mixamorig:*` skeleton, so animations transfer 1:1
     while the neck collar hides the graft seam cleanly.
  2. `attach_prop` / `detach_prop`: Attaches rigid hard-surface props (eyeglasses,
     pocket-watch chain, hat, locket) directly to a Mixamo bone (`mixamorig:Head`,
     `mixamorig:Spine2`, etc.) or detaches a bounding region from a fused AI mesh so
     rigid accessories never bend or stretch during animation.

Usage:
  # Head-swap (Hero Head from Outfit 1 -> Costume Body from Outfit 2)
  blender --background --factory-startup --python-exit-code 1 \\
    --python packages/blender_workers/head_swap_and_props.py -- \\
    --mode head_swap \\
    --head-blend thomas_hale_film_lookdev.blend \\
    --body-blend victor_hale_film_lookdev.blend \\
    --out-blend victor_hale_twin_locked.blend \\
    --out-id victor_hale_twin_locked \\
    --render-preview twin_locked_preview.png

  # Attach a rigid hard-surface prop (.glb/.fbx/.obj) to a Mixamo bone
  blender --background dr_arthur_crane_film_lookdev.blend --python-exit-code 1 \\
    --python packages/blender_workers/head_swap_and_props.py -- \\
    --mode attach_prop \\
    --prop-file spectacles.glb \\
    --prop-name prop_spectacles \\
    --bone mixamorig:Head \\
    --out-blend dr_arthur_crane_with_props.blend
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path


def parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="Blender Head-Swap & Rigid Prop Worker")
    parser.add_argument("--mode", choices=["head_swap", "detach_prop", "attach_prop"], required=True)
    parser.add_argument("--head-blend", default="", help="Source hero head .blend (head_swap mode)")
    parser.add_argument("--body-blend", default="", help="Target costume body .blend (head_swap mode)")
    parser.add_argument("--input-blend", default="", help="Input character .blend (detach_prop / attach_prop)")
    parser.add_argument("--out-blend", required=True, help="Output .blend path")
    parser.add_argument("--out-id", default="character_variant", help="Output character asset ID")
    parser.add_argument("--neck-offset-m", type=float, default=0.0, help="Vertical shift of neck cut plane in meters")
    parser.add_argument("--collar-tuck-m", type=float, default=0.014, help="Downward overlap on grafted head neck (m)")
    # Prop detach/attach arguments
    parser.add_argument("--prop-file", default="", help="External rigid prop .glb/.fbx/.obj (attach_prop)")
    parser.add_argument("--prop-name", default="rigid_prop", help="Object name for detached/attached prop")
    parser.add_argument("--bone", default="mixamorig:Head", help="Mixamo bone to rigidly parent prop to")
    parser.add_argument("--box-min", default="", help="World-space AABB min x,y,z for detach_prop")
    parser.add_argument("--box-max", default="", help="World-space AABB max x,y,z for detach_prop")
    parser.add_argument("--offset-xyz", default="0,0,0", help="Local offset x,y,z relative to bone head (m)")
    parser.add_argument("--rot-xyz", default="0,0,0", help="Local Euler rotation rx,ry,rz in degrees for attached prop")
    parser.add_argument("--scale", type=float, default=1.0, help="Uniform scale multiplier for attached prop")
    # Preview render
    parser.add_argument("--render-preview", default="", help="Optional Cycles AgX preview PNG path")
    parser.add_argument("--preview-samples", type=int, default=20)
    return parser.parse_args(argv)


def _find_primary_armature_and_mesh(objects):
    arms = [o for o in objects if o.type == "ARMATURE"]
    meshes = [
        o
        for o in objects
        if o.type == "MESH"
        and "ShadowCatcher" not in o.name
        and "Backdrop" not in o.name
        and "PROXY_" not in o.name
    ]
    arm = arms[0] if arms else None
    mesh = max(meshes, key=lambda m: len(m.data.vertices)) if meshes else None
    return arm, mesh


def _bone_world_head(arm_obj, bone_name: str):
    bone = arm_obj.data.bones.get(bone_name)
    if bone is None:
        return None
    return arm_obj.matrix_world @ bone.head_local


def _bone_world_tail(arm_obj, bone_name: str):
    bone = arm_obj.data.bones.get(bone_name)
    if bone is None:
        return None
    return arm_obj.matrix_world @ bone.tail_local


def _slice_mesh_by_world_z(mesh_obj, cut_z: float, keep_above: bool) -> int:
    """Delete faces strictly on the unwanted side of world plane Z = cut_z using BMesh.

    Preserves UVs, materials, vertex groups, and shape keys on all surviving geometry.
    """
    import bmesh  # type: ignore[import-not-found]
    import bpy  # type: ignore[import-not-found]

    bpy.ops.object.select_all(action="DESELECT")
    mesh_obj.select_set(True)
    bpy.context.view_layer.objects.active = mesh_obj

    mw = mesh_obj.matrix_world
    bm = bmesh.new()
    bm.from_mesh(mesh_obj.data)
    bm.verts.ensure_lookup_table()
    bm.faces.ensure_lookup_table()

    # Delete vertices whose world Z is on the unwanted side of cut_z
    to_delete = []
    for v in bm.verts:
        wz = (mw @ v.co).z
        if keep_above and wz < cut_z:
            to_delete.append(v)
        elif (not keep_above) and wz > cut_z:
            to_delete.append(v)

    bmesh.ops.delete(bm, geom=to_delete, context="VERTS")
    remaining = len(bm.verts)
    bm.to_mesh(mesh_obj.data)
    bm.free()
    mesh_obj.data.update()
    return remaining


def _render_preview_png(scene, prev_path: Path, samples: int, target_z: float | None = None) -> None:
    import bpy  # type: ignore[import-not-found]

    prev_path.parent.mkdir(parents=True, exist_ok=True)
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = False
    scene.render.film_transparent = False
    scene.render.use_single_layer = True
    scene.use_nodes = False
    for vl in scene.view_layers:
        vl.use = vl.name == "char_beauty"
    if "char_beauty" in scene.view_layers:
        bpy.context.window.view_layer = scene.view_layers["char_beauty"]

    # Prefer close-up 85mm camera for head-swap verification if available
    cu_cam = bpy.data.objects.get("CAM_CloseUp_85mm")
    hero_cam = bpy.data.objects.get("CAM_Hero_50mm")
    if cu_cam is not None and target_z is not None:
        scene.camera = cu_cam
        scene.render.resolution_x = 640
        scene.render.resolution_y = 640
    elif hero_cam is not None:
        scene.camera = hero_cam
        scene.render.resolution_x = 540
        scene.render.resolution_y = 720

    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_depth = "8"
    scene.render.filepath = str(prev_path)
    bpy.ops.render.render(write_still=True)


def run_head_swap(args: argparse.Namespace) -> None:
    import bpy  # type: ignore[import-not-found]
    from mathutils import Vector  # type: ignore[import-not-found]

    head_blend = Path(args.head_blend).resolve()
    body_blend = Path(args.body_blend).resolve()
    if not head_blend.exists():
        raise FileNotFoundError(f"Missing head blend: {head_blend}")
    if not body_blend.exists():
        raise FileNotFoundError(f"Missing body blend: {body_blend}")

    # 1. Open target costume body .blend as the master scene
    bpy.ops.wm.open_mainfile(filepath=str(body_blend))
    scene = bpy.context.scene
    bpy.context.view_layer.update()

    body_arm, body_mesh = _find_primary_armature_and_mesh(scene.objects)
    if body_arm is None or body_mesh is None:
        raise RuntimeError("Target body .blend must contain a rigged Armature + Mesh.")

    body_char_col = next((c for c in body_mesh.users_collection if c.name.startswith("CHAR_")), scene.collection)
    body_neck_pos = _bone_world_head(body_arm, "mixamorig:Neck")
    body_head_pos = _bone_world_head(body_arm, "mixamorig:Head")
    if body_neck_pos is None or body_head_pos is None:
        raise RuntimeError("Target body armature missing mixamorig:Neck / mixamorig:Head bones.")

    # 2. Append hero head collection from head_blend into a temporary collection
    temp_col = bpy.data.collections.new("TEMP_HEAD_SOURCE")
    scene.collection.children.link(temp_col)

    existing_objs = set(bpy.data.objects)
    with bpy.data.libraries.load(str(head_blend), link=False) as (data_from, data_to):
        char_cols = [c for c in data_from.collections if c.startswith("CHAR_")]
        if not char_cols:
            raise RuntimeError(f"No CHAR_* collection found in {head_blend}")
        data_to.collections = [char_cols[0]]

    src_col = data_to.collections[0]
    temp_col.children.link(src_col)
    new_objs = [o for o in bpy.data.objects if o not in existing_objs]
    src_arm, src_mesh = _find_primary_armature_and_mesh(new_objs)
    if src_arm is None or src_mesh is None:
        raise RuntimeError("Source head .blend did not contain Armature + Mesh inside CHAR_* collection.")

    bpy.context.view_layer.update()
    src_neck_pos = _bone_world_head(src_arm, "mixamorig:Neck")
    src_head_pos = _bone_world_head(src_arm, "mixamorig:Head")
    if src_neck_pos is None or src_head_pos is None:
        raise RuntimeError("Source head armature missing mixamorig:Neck / mixamorig:Head bones.")

    # 3. Compute exact neck alignment (scale + translate src_root so Neck->Head matches target body)
    src_neck_len = max((src_head_pos - src_neck_pos).length, 1e-4)
    body_neck_len = max((body_head_pos - body_neck_pos).length, 1e-4)
    # Clamp scale ratio to sane anatomical range (0.85..1.15)
    head_scale = max(0.85, min(1.15, body_neck_len / src_neck_len))

    src_root = next((o for o in new_objs if o.parent is None), src_arm)
    src_root.scale = tuple(s * head_scale for s in src_root.scale)
    bpy.context.view_layer.update()
    src_neck_after = _bone_world_head(src_arm, "mixamorig:Neck")
    delta = body_neck_pos - src_neck_after
    src_root.location += delta
    bpy.context.view_layer.update()

    # 4. Bake world transform onto src_mesh (detaching from src_arm cleanly without losing Shape Keys)
    # Wait: if Shape Keys exist, keep parent matrix via unparent KEEP_TRANSFORM and re-parent to body_arm!
    bpy.ops.object.select_all(action="DESELECT")
    src_mesh.select_set(True)
    bpy.context.view_layer.objects.active = src_mesh
    mw_src = src_mesh.matrix_world.copy()
    src_mesh.parent = None
    src_mesh.matrix_world = mw_src

    # Remove old Armature modifiers on src_mesh and re-bind to target body_arm
    for mod in list(src_mesh.modifiers):
        if mod.type == "ARMATURE":
            src_mesh.modifiers.remove(mod)
    arm_mod = src_mesh.modifiers.new(name="Armature_BodyRig", type="ARMATURE")
    arm_mod.object = body_arm
    src_mesh.parent = body_arm
    src_mesh.matrix_parent_inverse = body_arm.matrix_world.inverted()

    # 5. Slice cleanly in the bare neck cylinder strictly ABOVE the shirt collar & tie knot:
    #    mixamorig:Head head sits at lower neck; +0.048m sits cleanly on bare neck skin above collar!
    neck_cut_z = body_head_pos.z + 0.048 + args.neck_offset_m
    body_verts = _slice_mesh_by_world_z(body_mesh, cut_z=neck_cut_z, keep_above=False)
    head_verts = _slice_mesh_by_world_z(src_mesh, cut_z=neck_cut_z - args.collar_tuck_m, keep_above=True)

    # 6. Smoothly transfer Mixamo weights from target body onto neck seam region (optional polish:
    #    since both already have exact mixamorig:Neck/Head/Spine2 groups, verify groups exist!)
    src_mesh.name = f"HERO_HEAD_{args.out_id}"
    body_mesh.name = f"COSTUME_BODY_{args.out_id}"

    # Move src_mesh into target body_char_col and remove temporary source armature & empty
    for col in list(src_mesh.users_collection):
        col.objects.unlink(src_mesh)
    body_char_col.objects.link(src_mesh)

    for obj in new_objs:
        if obj != src_mesh and obj.name in bpy.data.objects:
            bpy.data.objects.remove(obj, do_unlink=True)
    if src_col.name in bpy.data.collections:
        bpy.data.collections.remove(src_col)
    if temp_col.name in bpy.data.collections:
        bpy.data.collections.remove(temp_col)

    # Rename character collection to out_id
    body_char_col.name = f"CHAR_{args.out_id}"

    try:
        bpy.ops.file.pack_all()
    except Exception:
        pass

    out_blend = Path(args.out_blend).resolve()
    out_blend.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(out_blend))

    if args.render_preview:
        _render_preview_png(scene, Path(args.render_preview).resolve(), args.preview_samples, target_z=body_head_pos.z)

    print(
        f"HEAD_SWAP_OK out={out_blend} neck_cut_z={neck_cut_z:.3f}m "
        f"head_scale={head_scale:.3f} body_verts={body_verts} head_verts={head_verts}"
    )


def run_detach_prop(args: argparse.Namespace) -> None:
    """Separate a world-space bounding region of a character mesh into a rigid bone-parented prop."""
    import bmesh  # type: ignore[import-not-found]
    import bpy  # type: ignore[import-not-found]

    in_blend = Path(args.input_blend).resolve()
    bpy.ops.wm.open_mainfile(filepath=str(in_blend))
    scene = bpy.context.scene
    bpy.context.view_layer.update()

    arm, mesh = _find_primary_armature_and_mesh(scene.objects)
    if arm is None or mesh is None:
        raise RuntimeError("Input .blend must contain Armature + Mesh.")

    if not args.box_min or not args.box_max:
        raise ValueError("--box-min and --box-max (x,y,z) are required for detach_prop.")
    bmin = [float(v) for v in args.box_min.split(",")]
    bmax = [float(v) for v in args.box_max.split(",")]

    # Duplicate mesh to extract prop faces cleanly without disturbing shape keys
    prop_mesh_data = mesh.data.copy()
    prop_obj = bpy.data.objects.new(f"PROP_{args.prop_name}", prop_mesh_data)
    prop_obj.matrix_world = mesh.matrix_world.copy()
    char_col = next((c for c in mesh.users_collection if c.name.startswith("CHAR_")), scene.collection)
    char_col.objects.link(prop_obj)

    mw = mesh.matrix_world

    # Keep ONLY vertices inside [bmin, bmax] on prop_obj
    bm_prop = bmesh.new()
    bm_prop.from_mesh(prop_obj.data)
    outside = [
        v
        for v in bm_prop.verts
        if not (
            bmin[0] <= (mw @ v.co).x <= bmax[0]
            and bmin[1] <= (mw @ v.co).y <= bmax[1]
            and bmin[2] <= (mw @ v.co).z <= bmax[2]
        )
    ]
    bmesh.ops.delete(bm_prop, geom=outside, context="VERTS")
    prop_verts = len(bm_prop.verts)
    bm_prop.to_mesh(prop_obj.data)
    bm_prop.free()
    prop_obj.data.update()

    # Remove those vertices from base character mesh
    bm_body = bmesh.new()
    bm_body.from_mesh(mesh.data)
    inside = [
        v
        for v in bm_body.verts
        if (
            bmin[0] <= (mw @ v.co).x <= bmax[0]
            and bmin[1] <= (mw @ v.co).y <= bmax[1]
            and bmin[2] <= (mw @ v.co).z <= bmax[2]
        )
    ]
    bmesh.ops.delete(bm_body, geom=inside, context="VERTS")
    bm_body.to_mesh(mesh.data)
    bm_body.free()
    mesh.data.update()

    # Clear skin vertex groups on prop and rigidly Bone-Parent it to the target Mixamo bone
    prop_obj.vertex_groups.clear()
    if args.bone not in arm.data.bones:
        raise ValueError(f"Bone '{args.bone}' not found in armature.")
    prop_obj.parent = arm
    prop_obj.parent_type = "BONE"
    prop_obj.parent_bone = args.bone
    # Preserve world position after bone parenting
    bone_mat = arm.matrix_world @ arm.pose.bones[args.bone].matrix
    prop_obj.matrix_parent_inverse = bone_mat.inverted()

    try:
        bpy.ops.file.pack_all()
    except Exception:
        pass

    out_blend = Path(args.out_blend).resolve()
    out_blend.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(out_blend))
    print(f"DETACH_PROP_OK prop={prop_obj.name} bone={args.bone} verts={prop_verts} out={out_blend}")


def run_attach_prop(args: argparse.Namespace) -> None:
    """Import an external rigid prop (.glb/.fbx/.obj) and rigidly parent it to a Mixamo bone."""
    import bpy  # type: ignore[import-not-found]
    from mathutils import Vector  # type: ignore[import-not-found]

    if args.input_blend:
        bpy.ops.wm.open_mainfile(filepath=str(Path(args.input_blend).resolve()))
    scene = bpy.context.scene
    bpy.context.view_layer.update()

    arm, mesh = _find_primary_armature_and_mesh(scene.objects)
    if arm is None:
        raise RuntimeError("Character .blend must contain an Armature.")
    if args.bone not in arm.data.bones:
        raise ValueError(f"Bone '{args.bone}' not found in armature.")

    prop_path = Path(args.prop_file).resolve()
    if not prop_path.exists():
        raise FileNotFoundError(f"Missing prop file: {prop_path}")

    before = set(bpy.data.objects)
    ext = prop_path.suffix.lower()
    if ext in {".glb", ".gltf"}:
        bpy.ops.import_scene.gltf(filepath=str(prop_path))
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=str(prop_path))
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=str(prop_path))
    else:
        raise ValueError(f"Unsupported prop format: {ext}")

    imported = [o for o in bpy.data.objects if o not in before and o.type == "MESH"]
    if not imported:
        raise RuntimeError("No meshes found in imported prop file.")

    # Join multiple prop meshes if needed and place at bone head + offset
    char_col = next((c for c in (mesh.users_collection if mesh else []) if c.name.startswith("CHAR_")), scene.collection)
    props_col = bpy.data.collections.get("PROPS_RIGID") or bpy.data.collections.new("PROPS_RIGID")
    if props_col.name not in scene.collection.children:
        scene.collection.children.link(props_col)

    bone_world_head = _bone_world_head(arm, args.bone)
    ox, oy, oz = [float(v) for v in args.offset_xyz.split(",")]
    target_loc = bone_world_head + Vector((ox, oy, oz))

    # Create rigid anchor empty parented directly to the bone
    anchor = bpy.data.objects.new(f"PROP_ANCHOR_{args.prop_name}", None)
    anchor.empty_display_type = "SPHERE"
    anchor.empty_display_size = 0.05
    props_col.objects.link(anchor)
    anchor.location = target_loc
    rx, ry, rz = [math.radians(float(v)) for v in args.rot_xyz.split(",")]
    anchor.rotation_euler = (rx, ry, rz)
    anchor.scale = (args.scale, args.scale, args.scale)

    bpy.context.view_layer.update()
    bone_mat = arm.matrix_world @ arm.pose.bones[args.bone].matrix
    anchor.parent = arm
    anchor.parent_type = "BONE"
    anchor.parent_bone = args.bone
    anchor.matrix_parent_inverse = bone_mat.inverted()

    for obj in imported:
        for col in list(obj.users_collection):
            col.objects.unlink(obj)
        props_col.objects.link(obj)
        obj.parent = anchor
        obj.location = (0.0, 0.0, 0.0)
        obj.name = f"PROP_{args.prop_name}_{obj.name}"

    try:
        bpy.ops.file.pack_all()
    except Exception:
        pass

    out_blend = Path(args.out_blend).resolve()
    out_blend.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(out_blend))

    if args.render_preview:
        _render_preview_png(scene, Path(args.render_preview).resolve(), args.preview_samples, target_z=bone_world_head.z)

    print(f"ATTACH_PROP_OK prop={args.prop_name} bone={args.bone} meshes={len(imported)} out={out_blend}")


def main() -> None:
    args = parse_args()
    if args.mode == "head_swap":
        run_head_swap(args)
    elif args.mode == "detach_prop":
        run_detach_prop(args)
    elif args.mode == "attach_prop":
        run_attach_prop(args)


if __name__ == "__main__":
    main()
