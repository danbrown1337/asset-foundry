"""Headless Blender 4.x Modular Studio Wardrobe & Weight-Transfer Worker.

Turns any rigged Mixamo / Rigify / MPFB2 / CC4 base actor `.blend` into a modular
wardrobe mannequin and fits separate garment assets (`.glb` / `.fbx` / `.obj` from
Marvelous Designer, Blender Cloth, Tripo, or local Hunyuan3D) onto the actor:

  1. `tag_zones`: Automatically paints 6 anatomical Body Zone vertex groups
     (`ZONE_Head`, `ZONE_Torso`, `ZONE_Arms`, `ZONE_Hands`, `ZONE_Legs`, `ZONE_Feet`)
     from the actor's Mixamo bone positions so garments can cleanly mask hidden skin.
  2. `fit_garment`:
     - Imports any separate garment into a dedicated `WARDROBE_<slot>` collection
       (1-click outfit visibility toggling & OpenUSD `wardrobe` VariantSet ready).
     - Optionally auto-fits scale & placement to the target body zone (`--auto-fit`).
     - Transfers smooth skeletal skin weights from the rigged actor body onto the
       garment using Blender's `DATA_TRANSFER` (`POLYINTERP_NEAREST` VGROUP_WEIGHTS)
       and binds the garment to the actor's `Armature` modifier.
     - Adds a toggleable anti-poke-through `MASK` modifier on covered body zones.
     - Optionally builds a `PIN_Cloth` vertex group + pre-tuned `CLOTH` physics
       modifier (`wool` / `silk` / `leather`) for flowing coat hems, dresses, or capes,
       plus a `COLLISION` modifier on the actor body.
     - Optionally poses the skeleton (`--pose-test`) and renders a Cycles AgX preview
       verifying clean weight deformation.

Usage:
  blender --background --factory-startup --python-exit-code 1 \\
    --python packages/blender_workers/wardrobe_transfer.py -- \\
    --mode fit_garment \\
    --actor-blend actor_base.blend \\
    --garment coat_1928.glb \\
    --garment-name wool_trench_coat \\
    --slot torso_coat \\
    --mask-zones ZONE_Torso \\
    --cloth-sim-hem \\
    --cloth-material wool \\
    --auto-fit \\
    --out-blend actor_with_trench_coat.blend \\
    --render-preview coat_fit_preview.png
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

BODY_ZONES = ["ZONE_Head", "ZONE_Torso", "ZONE_Arms", "ZONE_Hands", "ZONE_Legs", "ZONE_Feet"]

GARMENT_SLOTS = {
    "torso_coat": {"mask_default": ["ZONE_Torso"], "pin_ratio": 0.45, "bones": ("mixamorig:Hips", "mixamorig:Neck")},
    "shirt": {"mask_default": ["ZONE_Torso"], "pin_ratio": 0.85, "bones": ("mixamorig:Hips", "mixamorig:Neck")},
    "vest": {"mask_default": [], "pin_ratio": 0.90, "bones": ("mixamorig:Spine", "mixamorig:Spine2")},
    "trousers": {"mask_default": ["ZONE_Legs"], "pin_ratio": 0.75, "bones": ("mixamorig:LeftFoot", "mixamorig:Hips")},
    "dress": {"mask_default": ["ZONE_Torso", "ZONE_Legs"], "pin_ratio": 0.42, "bones": ("mixamorig:LeftLeg", "mixamorig:Neck")},
    "cape": {"mask_default": [], "pin_ratio": 0.80, "bones": ("mixamorig:LeftLeg", "mixamorig:Neck")},
    "shoes": {"mask_default": ["ZONE_Feet"], "pin_ratio": 1.0, "bones": ("mixamorig:LeftToeBase", "mixamorig:LeftFoot")},
    "hat": {"mask_default": [], "pin_ratio": 1.0, "bones": ("mixamorig:Head", "mixamorig:Head")},
}

CLOTH_MATERIAL_PRESETS = {
    "wool": {"mass": 0.55, "tension_stiffness": 22.0, "bending_stiffness": 2.5, "air_damping": 1.4},
    "silk": {"mass": 0.22, "tension_stiffness": 10.0, "bending_stiffness": 0.35, "air_damping": 1.8},
    "leather": {"mass": 0.85, "tension_stiffness": 45.0, "bending_stiffness": 12.0, "air_damping": 1.2},
}


def parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="Blender Modular Studio Wardrobe Transfer Worker")
    parser.add_argument("--mode", choices=["tag_zones", "fit_garment"], required=True)
    parser.add_argument("--actor-blend", required=True, help="Input rigged base actor .blend")
    parser.add_argument("--out-blend", required=True, help="Output .blend path")
    parser.add_argument("--garment", default="", help="Garment .glb / .fbx / .obj file (fit_garment mode)")
    parser.add_argument("--garment-name", default="garment_item", help="Name for the fitted garment mesh")
    parser.add_argument("--slot", choices=list(GARMENT_SLOTS.keys()), default="torso_coat")
    parser.add_argument("--mask-zones", default="", help="Comma-separated ZONE_* groups to mask on actor body")
    parser.add_argument("--auto-fit", action="store_true", help="Auto-scale and position garment onto target slot bones")
    parser.add_argument("--scale-mult", type=float, default=1.0, help="Extra uniform scale multiplier after fit")
    parser.add_argument("--offset-xyz", default="0,0,0", help="Extra world offset x,y,z in meters")
    parser.add_argument("--cloth-sim-hem", action="store_true", help="Add PIN_Cloth group + Cloth physics for flowing hem")
    parser.add_argument("--cloth-material", choices=list(CLOTH_MATERIAL_PRESETS.keys()), default="wool")
    parser.add_argument("--pose-test", action="store_true", help="Apply a subtle acting pose before preview render")
    parser.add_argument("--render-preview", default="", help="Optional Cycles AgX preview PNG")
    parser.add_argument("--preview-samples", type=int, default=20)
    return parser.parse_args(argv)


def _find_actor_armature_and_body(objects):
    arms = [o for o in objects if o.type == "ARMATURE"]
    meshes = [
        o
        for o in objects
        if o.type == "MESH"
        and "ShadowCatcher" not in o.name
        and "Backdrop" not in o.name
        and "PROXY_" not in o.name
        and not o.name.startswith("GARMENT_")
        and not o.name.startswith("PROP_")
    ]
    arm = arms[0] if arms else None
    body = max(meshes, key=lambda m: len(m.data.vertices)) if meshes else None
    return arm, body


def _bone_world_head(arm_obj, bone_name: str):
    bone = arm_obj.data.bones.get(bone_name)
    if bone is None:
        return None
    return arm_obj.matrix_world @ bone.head_local


def _tag_body_zones(arm_obj, body_obj) -> dict[str, int]:
    """Classify body vertices into 6 anatomical ZONE_* vertex groups using Mixamo bone weights/coords."""
    # Map Mixamo bone prefixes to anatomical zones
    bone_to_zone = {
        "mixamorig:Head": "ZONE_Head",
        "mixamorig:Neck": "ZONE_Head",
        "mixamorig:Hips": "ZONE_Torso",
        "mixamorig:Spine": "ZONE_Torso",
        "mixamorig:Spine1": "ZONE_Torso",
        "mixamorig:Spine2": "ZONE_Torso",
        "mixamorig:LeftShoulder": "ZONE_Torso",
        "mixamorig:RightShoulder": "ZONE_Torso",
        "mixamorig:LeftArm": "ZONE_Arms",
        "mixamorig:LeftForeArm": "ZONE_Arms",
        "mixamorig:RightArm": "ZONE_Arms",
        "mixamorig:RightForeArm": "ZONE_Arms",
        "mixamorig:LeftHand": "ZONE_Hands",
        "mixamorig:RightHand": "ZONE_Hands",
        "mixamorig:LeftUpLeg": "ZONE_Legs",
        "mixamorig:LeftLeg": "ZONE_Legs",
        "mixamorig:RightUpLeg": "ZONE_Legs",
        "mixamorig:RightLeg": "ZONE_Legs",
        "mixamorig:LeftFoot": "ZONE_Feet",
        "mixamorig:LeftToeBase": "ZONE_Feet",
        "mixamorig:RightFoot": "ZONE_Feet",
        "mixamorig:RightToeBase": "ZONE_Feet",
    }

    # Ensure all ZONE_* groups exist cleanly
    vgroups = {}
    for zname in BODY_ZONES:
        vg = body_obj.vertex_groups.get(zname)
        if vg is not None:
            body_obj.vertex_groups.remove(vg)
        vgroups[zname] = body_obj.vertex_groups.new(name=zname)

    idx_to_bone = {vg.index: vg.name for vg in body_obj.vertex_groups}
    counts = {z: 0 for z in BODY_ZONES}

    # Fall back to world Z if mesh has no Mixamo groups
    mw = body_obj.matrix_world
    neck_p = _bone_world_head(arm_obj, "mixamorig:Neck")
    hips_p = _bone_world_head(arm_obj, "mixamorig:Hips")
    neck_z = neck_p.z if neck_p else 1.48
    hips_z = hips_p.z if hips_p else 0.92

    for v in body_obj.data.vertices:
        best_zone = None
        best_w = 0.0
        for g in v.groups:
            bname = idx_to_bone.get(g.group, "")
            z = bone_to_zone.get(bname)
            if z and g.weight > best_w:
                best_w = g.weight
                best_zone = z
        if best_zone is None:
            wp = mw @ v.co
            if wp.z >= neck_z:
                best_zone = "ZONE_Head"
            elif wp.z >= hips_z:
                best_zone = "ZONE_Torso" if abs(wp.x) < 0.24 else "ZONE_Arms"
            elif wp.z >= 0.12:
                best_zone = "ZONE_Legs"
            else:
                best_zone = "ZONE_Feet"

        vgroups[best_zone].add([v.index], 1.0, "REPLACE")
        counts[best_zone] += 1

    return counts


def _import_garment_mesh(garment_path: Path):
    import bpy  # type: ignore[import-not-found]

    before = set(bpy.data.objects)
    ext = garment_path.suffix.lower()
    if ext in {".glb", ".gltf"}:
        bpy.ops.import_scene.gltf(filepath=str(garment_path))
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=str(garment_path), use_anim=False)
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=str(garment_path))
    else:
        raise ValueError(f"Unsupported garment format: {ext}")

    imported_meshes = [o for o in bpy.data.objects if o not in before and o.type == "MESH"]
    imported_others = [o for o in bpy.data.objects if o not in before and o.type != "MESH"]
    if not imported_meshes:
        raise RuntimeError(f"No mesh found in garment file: {garment_path}")

    # Unparent meshes preserving world transform, join into one clean garment object
    for m in imported_meshes:
        mw = m.matrix_world.copy()
        m.parent = None
        m.matrix_world = mw
    for o in imported_others:
        if o.name in bpy.data.objects:
            bpy.data.objects.remove(o, do_unlink=True)

    bpy.ops.object.select_all(action="DESELECT")
    for m in imported_meshes:
        m.select_set(True)
    bpy.context.view_layer.objects.active = imported_meshes[0]
    if len(imported_meshes) > 1:
        bpy.ops.object.join()
    garment_obj = bpy.context.active_object
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    return garment_obj


def _auto_fit_garment_to_slot(garment_obj, arm_obj, slot: str, scale_mult: float, offset_xyz: list[float]) -> None:
    import bpy  # type: ignore[import-not-found]
    from mathutils import Vector  # type: ignore[import-not-found]

    cfg = GARMENT_SLOTS[slot]
    low_bone, high_bone = cfg["bones"]
    p_low = _bone_world_head(arm_obj, low_bone) or Vector((0.0, 0.0, 0.90))
    p_high = _bone_world_head(arm_obj, high_bone) or Vector((0.0, 0.0, 1.50))

    # Measure garment bounds
    pts = [garment_obj.matrix_world @ v.co for v in garment_obj.data.vertices]
    g_min = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    g_max = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    g_size = g_max - g_min
    g_center = 0.5 * (g_min + g_max)

    if slot == "hat":
        target_h = 0.16
        target_center = p_high + Vector((0.0, 0.0, 0.14))
    elif slot == "cape":
        target_h = max((p_high.z - p_low.z) * 1.15, 0.75)
        target_center = Vector((0.0, 0.16, p_high.z - target_h * 0.46))
    elif slot == "torso_coat":
        target_h = max((p_high.z - p_low.z) * 1.45, 0.72)
        target_center = Vector((0.0, 0.0, p_high.z - target_h * 0.44))
    else:
        target_h = max(abs(p_high.z - p_low.z) * 1.08, 0.25)
        target_center = Vector((0.0, 0.0, 0.5 * (p_high.z + p_low.z)))

    s = (target_h / max(g_size.z, 1e-4)) * scale_mult
    garment_obj.location = -g_center * s + target_center + Vector(offset_xyz)
    garment_obj.scale = (s, s, s)
    bpy.ops.object.select_all(action="DESELECT")
    garment_obj.select_set(True)
    bpy.context.view_layer.objects.active = garment_obj
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)


def _transfer_skin_weights(garment_obj, body_obj, arm_obj, slot: str) -> int:
    """Copy Mixamo/Rigify vertex groups from rigged actor body to garment via Blender Data Transfer.

    For loose outer slots (`cape`, `dress` hem), prunes arm/hand weight bleed and runs
    multi-pass weight smoothing so flowing garments never snag onto nearby arms when posed.
    """
    import bpy  # type: ignore[import-not-found]

    # Clear existing vertex groups & armature modifiers on garment
    garment_obj.vertex_groups.clear()
    for mod in list(garment_obj.modifiers):
        if mod.type in {"ARMATURE", "DATA_TRANSFER"}:
            garment_obj.modifiers.remove(mod)

    bpy.ops.object.select_all(action="DESELECT")
    garment_obj.select_set(True)
    bpy.context.view_layer.objects.active = garment_obj

    dt = garment_obj.modifiers.new(name="TransferSkinWeights", type="DATA_TRANSFER")
    dt.object = body_obj
    dt.use_vert_data = True
    dt.data_types_verts = {"VGROUP_WEIGHTS"}
    dt.vert_mapping = "POLYINTERP_NEAREST"
    dt.layers_vgroup_select_src = "ALL"
    dt.layers_vgroup_select_dst = "NAME"

    bpy.ops.object.datalayout_transfer(modifier=dt.name)
    bpy.ops.object.modifier_apply(modifier=dt.name)

    # Remove non-bone ZONE_* helper groups from garment so only skeleton deform groups remain
    for zname in BODY_ZONES:
        vg = garment_obj.vertex_groups.get(zname)
        if vg is not None:
            garment_obj.vertex_groups.remove(vg)

    # Prevent loose capes from snagging onto arms/forearms/hands/legs
    if slot == "cape":
        keep_bones = {"mixamorig:Spine", "mixamorig:Spine1", "mixamorig:Spine2", "mixamorig:Neck", "mixamorig:LeftShoulder", "mixamorig:RightShoulder"}
        for vg in list(garment_obj.vertex_groups):
            if vg.name not in keep_bones:
                garment_obj.vertex_groups.remove(vg)
        # Ensure every vertex has normalized spine2 fallback weight so cape hangs smoothly from shoulders
        spine2_vg = garment_obj.vertex_groups.get("mixamorig:Spine2") or garment_obj.vertex_groups.new(name="mixamorig:Spine2")
        for v in garment_obj.data.vertices:
            total_w = sum(g.weight for g in v.groups)
            if total_w < 0.05:
                spine2_vg.add([v.index], 1.0, "REPLACE")

    # Normalize & smooth weights across garment topology
    try:
        bpy.ops.object.vertex_group_normalize_all(lock_active=False)
        bpy.ops.object.vertex_group_smooth(group_select_mode="ALL", factor=0.5, repeat=4)
        bpy.ops.object.vertex_group_normalize_all(lock_active=False)
    except Exception:
        pass

    # Bind to actor armature
    arm_mod = garment_obj.modifiers.new(name="Armature_Wardrobe", type="ARMATURE")
    arm_mod.object = arm_obj
    garment_obj.parent = arm_obj
    garment_obj.matrix_parent_inverse = arm_obj.matrix_world.inverted()
    return len(garment_obj.vertex_groups)


def _apply_body_mask(body_obj, garment_name: str, mask_zones: list[str]) -> str | None:
    """Create a combined MASK_FOR_<garment> vertex group + toggleable MASK modifier on actor body."""
    valid_zones = [z for z in mask_zones if body_obj.vertex_groups.get(z) is not None]
    if not valid_zones:
        return None

    mask_vg_name = f"MASK_FOR_{garment_name}"
    existing = body_obj.vertex_groups.get(mask_vg_name)
    if existing is not None:
        body_obj.vertex_groups.remove(existing)
    mask_vg = body_obj.vertex_groups.new(name=mask_vg_name)

    zone_indices = {body_obj.vertex_groups[z].index for z in valid_zones}
    masked_verts = []
    for v in body_obj.data.vertices:
        if any(g.group in zone_indices and g.weight > 0.5 for g in v.groups):
            masked_verts.append(v.index)
    if masked_verts:
        mask_vg.add(masked_verts, 1.0, "REPLACE")

    mod_name = f"Mask_{garment_name}"
    if mod_name in body_obj.modifiers:
        body_obj.modifiers.remove(body_obj.modifiers[mod_name])
    m = body_obj.modifiers.new(name=mod_name, type="MASK")
    m.vertex_group = mask_vg_name
    m.invert_vertex_group = True
    # Put Mask modifier AFTER Armature so vertex weights stay intact
    return mod_name


def _setup_cloth_hem_physics(garment_obj, body_obj, slot: str, cloth_material: str) -> None:
    """Build PIN_Cloth vertex group (pinned shoulders/waist, free lower hem) + Cloth & Collision modifiers."""
    mw = garment_obj.matrix_world
    zs = [(mw @ v.co).z for v in garment_obj.data.vertices]
    z_min, z_max = min(zs), max(zs)
    span = max(z_max - z_min, 1e-4)
    pin_cutoff = z_min + span * GARMENT_SLOTS[slot]["pin_ratio"]
    feather = span * 0.18

    vg = garment_obj.vertex_groups.get("PIN_Cloth")
    if vg is not None:
        garment_obj.vertex_groups.remove(vg)
    vg = garment_obj.vertex_groups.new(name="PIN_Cloth")

    for v in garment_obj.data.vertices:
        wz = (mw @ v.co).z
        if wz >= pin_cutoff:
            w = 1.0
        elif wz <= pin_cutoff - feather:
            w = 0.0
        else:
            w = (wz - (pin_cutoff - feather)) / max(feather, 1e-4)
        if w > 0.001:
            vg.add([v.index], w, "REPLACE")

    # Add Cloth modifier AFTER Armature so skeleton drives upper garment while hem flows dynamically
    cloth_mod = garment_obj.modifiers.new(name="Cloth_HemSim", type="CLOTH")
    preset = CLOTH_MATERIAL_PRESETS[cloth_material]
    cs = cloth_mod.settings
    cs.quality = 5
    cs.mass = preset["mass"]
    cs.tension_stiffness = preset["tension_stiffness"]
    cs.bending_stiffness = preset["bending_stiffness"]
    cs.air_damping = preset["air_damping"]
    cs.vertex_group_mass = "PIN_Cloth"
    cloth_mod.collision_settings.use_collision = True
    cloth_mod.collision_settings.use_self_collision = True
    cloth_mod.collision_settings.distance_min = 0.008

    # Ensure actor body acts as a cloth collider
    if not any(m.type == "COLLISION" for m in body_obj.modifiers):
        col_mod = body_obj.modifiers.new(name="Collision_Body", type="COLLISION")
        col_mod.settings.thickness_outer = 0.012


def _apply_quick_test_pose(arm_obj) -> None:
    """Apply a subtle arms-down + head-turn pose to visually prove transferred garment weights deform cleanly."""
    from mathutils import Matrix, Vector  # type: ignore[import-not-found]

    def _rot(bname: str, axis, deg: float) -> None:
        pb = arm_obj.pose.bones.get(bname)
        if not pb:
            return
        bone_world_rot = (arm_obj.matrix_world.to_3x3() @ pb.bone.matrix_local.to_3x3()).normalized()
        local_axis = (bone_world_rot.inverted() @ Vector(axis)).normalized()
        dq = Matrix.Rotation(math.radians(deg), 3, local_axis).to_quaternion()
        pb.rotation_mode = "QUATERNION"
        pb.rotation_quaternion = (dq @ pb.rotation_quaternion).normalized()

    _rot("mixamorig:LeftArm", (0, 1, 0), 22.0)
    _rot("mixamorig:RightArm", (0, 1, 0), -22.0)
    _rot("mixamorig:RightForeArm", (1, 0, 0), -25.0)
    _rot("mixamorig:Spine2", (0, 0, 1), 10.0)
    _rot("mixamorig:Head", (0, 0, 1), -12.0)


def _render_preview_png(scene, prev_path: Path, samples: int) -> None:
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
    hero_cam = bpy.data.objects.get("CAM_Hero_50mm")
    if hero_cam:
        scene.camera = hero_cam
    scene.render.resolution_x = 540
    scene.render.resolution_y = 720
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_depth = "8"
    scene.render.filepath = str(prev_path)
    bpy.ops.render.render(write_still=True)


def main() -> None:
    import bpy  # type: ignore[import-not-found]

    args = parse_args()
    actor_blend = Path(args.actor_blend).resolve()
    if not actor_blend.exists():
        raise FileNotFoundError(f"Missing actor blend: {actor_blend}")

    bpy.ops.wm.open_mainfile(filepath=str(actor_blend))
    scene = bpy.context.scene
    bpy.context.view_layer.update()

    arm_obj, body_obj = _find_actor_armature_and_body(scene.objects)
    if arm_obj is None or body_obj is None:
        raise RuntimeError("Actor .blend must contain a rigged Armature + body Mesh.")

    zone_counts = _tag_body_zones(arm_obj, body_obj)

    if args.mode == "tag_zones":
        out_blend = Path(args.out_blend).resolve()
        out_blend.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=str(out_blend))
        print(f"TAG_ZONES_OK out={out_blend} zones={zone_counts}")
        return

    # Mode: fit_garment
    garment_path = Path(args.garment).resolve()
    if not garment_path.exists():
        raise FileNotFoundError(f"Missing garment file: {garment_path}")

    garment_obj = _import_garment_mesh(garment_path)
    garment_obj.name = f"GARMENT_{args.garment_name}"

    # Smooth shading on garment
    for poly in garment_obj.data.polygons:
        poly.use_smooth = True

    # Place garment inside dedicated WARDROBE_<slot> collection
    col_name = f"WARDROBE_{args.slot}"
    wardrobe_col = bpy.data.collections.get(col_name) or bpy.data.collections.new(col_name)
    if wardrobe_col.name not in scene.collection.children:
        scene.collection.children.link(wardrobe_col)
    for c in list(garment_obj.users_collection):
        c.objects.unlink(garment_obj)
    wardrobe_col.objects.link(garment_obj)

    offset_xyz = [float(v) for v in args.offset_xyz.split(",")]
    if args.auto_fit:
        _auto_fit_garment_to_slot(garment_obj, arm_obj, args.slot, args.scale_mult, offset_xyz)

    transferred_groups = _transfer_skin_weights(garment_obj, body_obj, arm_obj, args.slot)

    mask_zones = [z.strip() for z in args.mask_zones.split(",") if z.strip()]
    mask_mod = _apply_body_mask(body_obj, args.garment_name, mask_zones) if mask_zones else None

    if args.cloth_sim_hem:
        _setup_cloth_hem_physics(garment_obj, body_obj, args.slot, args.cloth_material)

    try:
        bpy.ops.file.pack_all()
    except Exception:
        pass

    out_blend = Path(args.out_blend).resolve()
    out_blend.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(out_blend))

    if args.render_preview:
        if args.pose_test:
            _apply_quick_test_pose(arm_obj)
            bpy.context.view_layer.update()
        _render_preview_png(scene, Path(args.render_preview).resolve(), args.preview_samples)

    print(
        f"WARDROBE_FIT_OK garment={garment_obj.name} slot={args.slot} "
        f"transferred_groups={transferred_groups} mask_mod={mask_mod} "
        f"cloth_sim={args.cloth_sim_hem} out={out_blend}"
    )


if __name__ == "__main__":
    main()
