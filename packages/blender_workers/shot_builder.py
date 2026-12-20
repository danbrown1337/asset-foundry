"""Headless Blender 4.x Shot Scaffolder & Crash-Resumable Render Farm Worker.

Two modes:
  1. `scaffold`: Builds a complete production shot `.blend` from a shot JSON spec +
     `lip_sync.json`, importing/linking characters from `<id>_film_lookdev.blend`,
     animating Mixamo skeletons with acting presets (including optional Arcane/Spider-Verse
     `on_twos` 12fps character stepping inside a smooth 24fps camera move), keyframing
     audio-driven lip-sync & natural blinks onto Shape Keys, staging temporal palette
     lighting + optional 2.5D backdrop plate, and wiring Cycles AgX EXR View Layers.
  2. `render`: Opens any shot `.blend` and renders its frame range with OptiX/CUDA/CPU
     auto-configuration, persistent data caching, and crash-resumable frame skipping
     (already-rendered frames on disk are skipped unless `--force` is passed).
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

PALETTE_LIGHTING = {
    "hypno_study_present": {
        "key_color": (1.0, 0.84, 0.64),
        "key_energy": 250.0,
        "fill_color": (0.56, 0.76, 0.70),
        "fill_energy": 70.0,
        "rim_color": (1.0, 0.88, 0.70),
        "rim_energy": 210.0,
        "world_color": (0.022, 0.026, 0.028),
        "wall_color": (0.018, 0.024, 0.022),
        "spot_color": (1.0, 0.72, 0.42),
    },
    "noir_1928": {
        "key_color": (0.74, 0.86, 1.0),
        "key_energy": 245.0,
        "fill_color": (0.44, 0.54, 0.78),
        "fill_energy": 60.0,
        "rim_color": (1.0, 0.78, 0.48),
        "rim_energy": 240.0,
        "world_color": (0.014, 0.018, 0.030),
        "wall_color": (0.014, 0.018, 0.028),
        "spot_color": (0.95, 0.76, 0.48),
    },
}


def parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="Blender Shot Scaffolder & Resumable Farm Renderer")
    parser.add_argument("--mode", choices=["scaffold", "render"], required=True)
    parser.add_argument("--shot-json", default="", help="Shot spec JSON (scaffold mode)")
    parser.add_argument("--lipsync-json", default="", help="Lip-sync curve JSON (scaffold mode)")
    parser.add_argument("--studio-root", default="", help="Studio root containing assets/characters/")
    parser.add_argument("--blend", required=True, help="Output .blend (scaffold) or input .blend (render)")
    parser.add_argument("--link-assets", action="store_true", help="Link master character .blend instead of appending")
    # Render mode args
    parser.add_argument("--out-dir", default="", help="Directory for rendered frame sequence")
    parser.add_argument("--width", type=int, default=768)
    parser.add_argument("--height", type=int, default=432)
    parser.add_argument("--samples", type=int, default=12)
    parser.add_argument("--fps", type=int, default=24)
    parser.add_argument("--file-format", choices=["PNG", "OPEN_EXR_MULTILAYER"], default="PNG")
    parser.add_argument("--device", choices=["OPTIX", "CUDA", "CPU"], default="CPU")
    parser.add_argument("--single-layer-beauty", action="store_true")
    parser.add_argument("--use-denoising", action="store_true")
    parser.add_argument("--frame-step", type=int, default=1)
    parser.add_argument("--force", action="store_true", help="Re-render existing frames instead of resuming")
    return parser.parse_args(argv)


def _point_at(obj, target_vec) -> None:
    from mathutils import Vector  # type: ignore[import-not-found]

    direction = Vector(target_vec) - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def _rotate_bone_world_axis(pbone, arm_obj, world_axis, angle_deg: float) -> None:
    from mathutils import Matrix, Vector  # type: ignore[import-not-found]

    bone_world_rot = (arm_obj.matrix_world.to_3x3() @ pbone.bone.matrix_local.to_3x3()).normalized()
    local_axis = (bone_world_rot.inverted() @ Vector(world_axis)).normalized()
    delta_q = Matrix.Rotation(math.radians(angle_deg), 3, local_axis).to_quaternion()
    pbone.rotation_mode = "QUATERNION"
    pbone.rotation_quaternion = (delta_q @ pbone.rotation_quaternion).normalized()


def _reset_pose(arm_obj) -> None:
    for pb in arm_obj.pose.bones:
        pb.rotation_mode = "QUATERNION"
        pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)


def _apply_preset_pose(arm_obj, preset: str, t: float) -> None:
    """Apply clean Mixamo acting pose preset at normalized shot time t in [0, 1]."""
    _reset_pose(arm_obj)
    pb = arm_obj.pose.bones

    def smoothstep(e0: float, e1: float, x: float) -> float:
        u = max(0.0, min(1.0, (x - e0) / max(e1 - e0, 1e-6)))
        return u * u * (3.0 - 2.0 * u)

    breath = math.sin(2.0 * math.pi * t * 1.15)
    turn = smoothstep(0.15, 0.65, t)
    nod = math.sin(math.pi * smoothstep(0.62, 0.92, t))

    # Relax A-pose arms naturally down at sides (using character local-aligned world axes)
    rot_z = arm_obj.parent.rotation_euler.z if arm_obj.parent else arm_obj.rotation_euler.z
    cos_z, sin_z = math.cos(rot_z), math.sin(rot_z)
    # Character's local +X (left), +Y (back/into-character), +Z (up) expressed in world coordinates
    ax_x = (cos_z, sin_z, 0.0)
    ax_y = (-sin_z, cos_z, 0.0)
    ax_z = (0.0, 0.0, 1.0)

    def r(name: str, axis, deg: float) -> None:
        if name in pb:
            _rotate_bone_world_axis(pb[name], arm_obj, axis, deg)

    # Base tailored suit arm drape
    r("mixamorig:LeftShoulder", ax_y, 2.5 - 1.2 * breath)
    r("mixamorig:RightShoulder", ax_y, -2.5 + 1.2 * breath)
    r("mixamorig:LeftArm", ax_y, 21.0 - 1.2 * breath)
    r("mixamorig:LeftArm", ax_x, -6.0)
    r("mixamorig:LeftForeArm", ax_x, -14.0 - 2.5 * breath)
    r("mixamorig:RightArm", ax_y, -20.0 + 1.2 * breath)
    r("mixamorig:RightArm", ax_x, -9.0)
    r("mixamorig:RightForeArm", ax_x, -18.0 - 3.0 * breath)

    if preset == "analytical_turn":
        r("mixamorig:Spine2", ax_z, -6.0 + 10.0 * turn)
        r("mixamorig:Neck", ax_z, (-18.0 + 22.0 * turn) * 0.42)
        r("mixamorig:Head", ax_z, (-18.0 + 22.0 * turn) * 0.58)
        r("mixamorig:Head", ax_x, 3.0 - 2.0 * turn + 8.0 * nod)
        r("mixamorig:RightForeArm", ax_x, -12.0 * turn)
    elif preset == "listening":
        r("mixamorig:Spine1", ax_x, 1.8 * breath)
        r("mixamorig:Head", ax_z, 6.0 - 4.0 * turn)
        r("mixamorig:Head", ax_x, 2.0 + 5.5 * nod)
        r("mixamorig:Head", ax_y, 3.5)
    elif preset == "seated_armchair":
        # Subtle leaned-back contemplative hypnosis posture
        r("mixamorig:Spine", ax_x, -6.0 + 1.2 * breath)
        r("mixamorig:Spine2", ax_x, -4.0 + 1.0 * breath)
        r("mixamorig:Head", ax_x, -4.0 + 6.0 * turn)
        r("mixamorig:Head", ax_z, -8.0 + 10.0 * turn)
        r("mixamorig:LeftArm", ax_x, -16.0)
        r("mixamorig:RightArm", ax_x, -16.0)
    elif preset == "dramatic_reveal":
        r("mixamorig:Hips", ax_z, -14.0 + 16.0 * turn)
        r("mixamorig:Spine2", ax_z, -12.0 + 16.0 * turn)
        r("mixamorig:Neck", ax_z, (-24.0 + 28.0 * turn) * 0.45)
        r("mixamorig:Head", ax_z, (-24.0 + 28.0 * turn) * 0.55)
        r("mixamorig:Head", ax_x, 6.0 - 7.0 * turn)
    else:  # poised_standing
        r("mixamorig:Spine1", ax_x, 1.5 * breath)
        r("mixamorig:Head", ax_z, -5.0 + 8.0 * turn)
        r("mixamorig:Head", ax_x, 2.0 * breath)


def _create_area_light(name: str, location, target, energy: float, color, size: float, col):
    import bpy  # type: ignore[import-not-found]

    ldata = bpy.data.lights.new(name=name, type="AREA")
    ldata.energy = energy
    ldata.color = color
    ldata.size = size
    ldata.shape = "RECTANGLE"
    ldata.size_y = size * 1.3
    lobj = bpy.data.objects.new(name=name, object_data=ldata)
    lobj.location = location
    _point_at(lobj, target)
    col.objects.link(lobj)
    return lobj


def _configure_cycles_agx(scene, fps: int) -> None:
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 64
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.02
    scene.cycles.max_bounces = 6
    scene.cycles.diffuse_bounces = 3
    scene.cycles.glossy_bounces = 3
    scene.cycles.sample_clamp_direct = 6.0
    scene.cycles.sample_clamp_indirect = 3.0
    scene.render.fps = fps
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1080
    scene.display_settings.display_device = "sRGB"
    for tf in ("AgX", "Filmic"):
        try:
            scene.view_settings.view_transform = tf
            break
        except Exception:
            continue
    for lk in ("AgX - Medium High Contrast", "AgX - Base Contrast", "None"):
        try:
            scene.view_settings.look = lk
            break
        except Exception:
            continue
    scene.view_settings.exposure = 0.15


def run_scaffold(args: argparse.Namespace) -> None:
    import bpy  # type: ignore[import-not-found]
    from mathutils import Vector  # type: ignore[import-not-found]

    shot = json.loads(Path(args.shot_json).read_text(encoding="utf-8"))
    lipsync = json.loads(Path(args.lipsync_json).read_text(encoding="utf-8")) if args.lipsync_json and Path(args.lipsync_json).exists() else None
    studio_root = Path(args.studio_root).resolve()

    fps = int(shot.get("fps", 24))
    total_frames = int(lipsync["total_frames"]) if lipsync else max(int(round(float(shot["duration_s"]) * fps)), 1)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.frame_start = 1
    scene.frame_end = total_frames
    _configure_cycles_agx(scene, fps)

    palette_name = shot.get("palette", "hypno_study_present")
    pal = PALETTE_LIGHTING.get(palette_name, PALETTE_LIGHTING["hypno_study_present"])

    world = bpy.data.worlds.new(f"World_{shot['shot_id']}")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (*pal["world_color"], 1.0)
        bg.inputs["Strength"].default_value = 0.7

    chars_col = bpy.data.collections.new("SHOT_CHARACTERS")
    set_col = bpy.data.collections.new("SHOT_SET_AND_BACKDROP")
    lights_col = bpy.data.collections.new("SHOT_LIGHTS")
    cams_col = bpy.data.collections.new("SHOT_CAMERAS")
    for c in (chars_col, set_col, lights_col, cams_col):
        scene.collection.children.link(c)

    # Floor shadow catcher + dark moody cyclorama / optional 2.5D backdrop plate
    bpy.ops.mesh.primitive_plane_add(size=12.0, location=(0.0, 0.0, 0.0))
    floor = bpy.context.active_object
    floor.name = "Shot_ShadowCatcher_Floor"
    floor.is_shadow_catcher = True
    for c in list(floor.users_collection):
        c.objects.unlink(floor)
    set_col.objects.link(floor)

    bpy.ops.mesh.primitive_plane_add(size=14.0, location=(0.0, 2.8, 1.6))
    wall = bpy.context.active_object
    wall.name = "Shot_Backdrop_Wall"
    wall.rotation_euler.x = math.radians(90.0)
    wmat = bpy.data.materials.new("MAT_Shot_Backdrop")
    wmat.use_nodes = True
    bsdf = wmat.node_tree.nodes["Principled BSDF"]
    backdrop_img = shot.get("backdrop_image")
    if backdrop_img and Path(backdrop_img).exists():
        tex = wmat.node_tree.nodes.new("ShaderNodeTexImage")
        tex.image = bpy.data.images.load(str(Path(backdrop_img).resolve()))
        wmat.node_tree.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        bsdf.inputs["Roughness"].default_value = 0.95
    else:
        bsdf.inputs["Base Color"].default_value = (*pal["wall_color"], 1.0)
        bsdf.inputs["Roughness"].default_value = 0.92
    wall.data.materials.append(wmat)
    for c in list(wall.users_collection):
        c.objects.unlink(wall)
    set_col.objects.link(wall)

    # 3-Point Cinema Lighting + soft practical wall spot
    _create_area_light("KEY_Shot", (1.9, -2.2, 2.25), (0.0, 0.0, 1.25), pal["key_energy"], pal["key_color"], 1.1, lights_col)
    _create_area_light("FILL_Shot", (-2.3, -1.7, 1.65), (0.0, 0.0, 1.15), pal["fill_energy"], pal["fill_color"], 1.8, lights_col)
    _create_area_light("RIM_Shot", (-1.1, 2.1, 2.35), (0.0, 0.0, 1.35), pal["rim_energy"], pal["rim_color"], 0.95, lights_col)

    sdata = bpy.data.lights.new("BACKDROP_Spot", type="SPOT")
    sdata.energy = 140.0
    sdata.color = pal["spot_color"]
    sdata.spot_size = math.radians(66.0)
    sdata.spot_blend = 1.0
    sdata.shadow_soft_size = 0.85
    sobj = bpy.data.objects.new("BACKDROP_Spot", sdata)
    sobj.location = (-1.1, 1.0, 2.05)
    _point_at(sobj, (0.35, 2.8, 1.48))
    lights_col.objects.link(sobj)

    # Import/link each character in the shot & keyframe acting + lip-sync
    placed_chars = []
    for char_spec in shot.get("characters", []):
        cid = char_spec["asset_id"]
        char_blend = studio_root / "assets" / "characters" / cid / f"{cid}_film_lookdev.blend"
        if not char_blend.exists():
            raise FileNotFoundError(f"Missing character lookdev blend: {char_blend}")

        before_objs = set(bpy.data.objects)
        col_name = f"CHAR_{cid}"
        with bpy.data.libraries.load(str(char_blend), link=args.link_assets) as (data_from, data_to):
            data_to.collections = [c for c in data_from.collections if c == col_name]
        if not data_to.collections or data_to.collections[0] is None:
            raise RuntimeError(f"Collection {col_name} not found in {char_blend}")
        ccol = data_to.collections[0]
        chars_col.children.link(ccol)

        new_objs = [o for o in bpy.data.objects if o not in before_objs]
        root_obj = next((o for o in new_objs if o.parent is None), None)
        arm_obj = next((o for o in new_objs if o.type == "ARMATURE"), None)
        meshes = [o for o in new_objs if o.type == "MESH"]
        hero_mesh = max(meshes, key=lambda m: len(m.data.vertices)) if meshes else None

        if root_obj is not None:
            root_obj.location = tuple(char_spec.get("location", (0.0, 0.0, 0.0)))
            root_obj.rotation_euler.z += math.radians(float(char_spec.get("rotation_z_deg", 0.0)))

        bpy.context.view_layer.update()
        placed_chars.append((char_spec, arm_obj, hero_mesh))

    # Keyframe character Mixamo acting + Shape Key lip-sync across [1..total_frames]
    for char_spec, arm_obj, hero_mesh in placed_chars:
        if arm_obj is None:
            continue
        preset = char_spec.get("pose_preset", "poised_standing")
        on_twos = bool(char_spec.get("on_twos", False))
        speaking = bool(char_spec.get("speaking", False))

        # Keyframe pose every 2 frames (or every 4 frames when on_twos stepped)
        step = 2 if on_twos else 4
        key_frames = list(range(1, total_frames + 1, step))
        if total_frames not in key_frames:
            key_frames.append(total_frames)

        for f in key_frames:
            t = (f - 1) / max(total_frames - 1, 1)
            scene.frame_set(f)
            _apply_preset_pose(arm_obj, preset, t)
            for pb in arm_obj.pose.bones:
                pb.keyframe_insert(data_path="rotation_quaternion", frame=f)

        # If on_twos, switch armature f-curves to CONSTANT interpolation (Arcane/Spider-Verse feel!)
        if on_twos and arm_obj.animation_data and arm_obj.animation_data.action:
            for fc in arm_obj.animation_data.action.fcurves:
                for kp in fc.keyframe_points:
                    kp.interpolation = "CONSTANT"

        # Apply lip-sync & blinks onto Shape Keys
        if hero_mesh is not None and hero_mesh.data.shape_keys is not None and lipsync is not None:
            kb = hero_mesh.data.shape_keys.key_blocks
            for f_str, sk_map in lipsync.get("frames", {}).items():
                f_num = int(f_str)
                for sk_name, val in sk_map.items():
                    if not speaking and not sk_name.startswith("Blink_"):
                        continue
                    if sk_name in kb:
                        kb[sk_name].value = float(val)
                        kb[sk_name].keyframe_insert(data_path="value", frame=f_num)

    # Animated 24fps Cinema Camera (smooth dolly/arc with dynamic DoF focus)
    cam_spec = shot.get("camera", {})
    cdata = bpy.data.cameras.new(f"CAM_{shot['shot_id']}")
    cdata.lens = float(cam_spec.get("lens_mm", 50.0))
    cdata.sensor_width = 36.0
    cdata.dof.use_dof = True
    cdata.dof.aperture_fstop = float(cam_spec.get("fstop", 3.2))
    cam = bpy.data.objects.new(f"CAM_{shot['shot_id']}", cdata)
    cams_col.objects.link(cam)
    scene.camera = cam

    start_loc = Vector(cam_spec.get("start_loc", (0.0, -2.2, 1.48)))
    end_loc = Vector(cam_spec.get("end_loc", (0.2, -1.8, 1.50)))
    target_loc = Vector(cam_spec.get("target_loc", (0.0, 0.0, 1.46)))

    for f in (1, max(1, total_frames // 2), total_frames):
        t = (f - 1) / max(total_frames - 1, 1)
        eased = t * t * (3.0 - 2.0 * t)
        cam.location = start_loc.lerp(end_loc, eased)
        _point_at(cam, target_loc)
        cdata.dof.focus_distance = (target_loc - cam.location).length
        cam.keyframe_insert(data_path="location", frame=f)
        cam.keyframe_insert(data_path="rotation_euler", frame=f)
        cdata.dof.keyframe_insert(data_path="focus_distance", frame=f)

    # Configure 3 standard View Layers (`char_beauty`, `char_matte`, `char_shadow`)
    vl_beauty = scene.view_layers[0]
    vl_beauty.name = "char_beauty"
    vl_matte = scene.view_layers.new(name="char_matte")
    vl_matte.use_pass_cryptomatte_object = True
    vl_matte.use_pass_cryptomatte_material = True
    vl_shadow = scene.view_layers.new(name="char_shadow")

    def _find_lc(root_lc, name: str):
        if root_lc.collection.name == name:
            return root_lc
        for ch in root_lc.children:
            hit = _find_lc(ch, name)
            if hit:
                return hit
        return None

    lc_chars_shadow = _find_lc(vl_shadow.layer_collection, chars_col.name)
    if lc_chars_shadow:
        lc_chars_shadow.indirect_only = True

    scene.frame_set(1)
    out_blend = Path(args.blend).resolve()
    out_blend.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(out_blend))
    print(f"SHOT_SCAFFOLD_OK shot={shot['shot_id']} frames={total_frames} fps={fps} blend={out_blend}", flush=True)


def _configure_render_device(scene, device_choice: str) -> str:
    import bpy  # type: ignore[import-not-found]

    if device_choice in {"OPTIX", "CUDA"}:
        try:
            prefs = bpy.context.preferences.addons["cycles"].preferences
            prefs.compute_device_type = device_choice
            prefs.get_devices()
            gpu_found = False
            for d in prefs.devices:
                if d.type in {"OPTIX", "CUDA"}:
                    d.use = True
                    gpu_found = True
                else:
                    d.use = False
            if gpu_found:
                scene.cycles.device = "GPU"
                return device_choice
        except Exception:
            pass
    scene.cycles.device = "CPU"
    return "CPU"


def run_render(args: argparse.Namespace) -> None:
    import bpy  # type: ignore[import-not-found]

    blend_path = Path(args.blend).resolve()
    if not blend_path.exists():
        raise FileNotFoundError(f"Missing shot blend: {blend_path}")

    bpy.ops.wm.open_mainfile(filepath=str(blend_path))
    scene = bpy.context.scene
    active_dev = _configure_render_device(scene, args.device)

    scene.render.engine = "CYCLES"
    scene.cycles.samples = args.samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.03 if args.samples <= 16 else 0.015
    scene.cycles.use_denoising = bool(args.use_denoising)
    if args.use_denoising:
        try:
            scene.cycles.denoiser = "OPENIMAGEDENOISE"
        except Exception:
            scene.cycles.use_denoising = False
    scene.cycles.max_bounces = 3 if args.samples <= 16 else 8
    scene.cycles.diffuse_bounces = 2 if args.samples <= 16 else 4
    scene.cycles.glossy_bounces = 2 if args.samples <= 16 else 4
    scene.render.use_persistent_data = True
    scene.render.resolution_x = args.width
    scene.render.resolution_y = args.height
    scene.render.resolution_percentage = 100
    scene.render.fps = args.fps

    if args.single_layer_beauty:
        scene.use_nodes = False
        scene.render.film_transparent = False
        scene.render.use_single_layer = True
        for vl in scene.view_layers:
            vl.use = vl.name == "char_beauty"
        if "char_beauty" in scene.view_layers:
            bpy.context.window.view_layer = scene.view_layers["char_beauty"]
    else:
        scene.render.film_transparent = True
        scene.render.use_single_layer = False
        for vl in scene.view_layers:
            vl.use = True

    if args.file_format == "PNG":
        scene.render.image_settings.file_format = "PNG"
        scene.render.image_settings.color_depth = "8"
        ext = ".png"
    else:
        scene.render.image_settings.file_format = "OPEN_EXR_MULTILAYER"
        scene.render.image_settings.color_depth = "16"
        ext = ".exr"

    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    frames = list(range(scene.frame_start, scene.frame_end + 1, max(1, args.frame_step)))
    rendered = 0
    skipped = 0
    t0 = time.time()

    for idx, f in enumerate(frames, start=1):
        out_file = out_dir / f"frame_{f:04d}{ext}"
        if out_file.exists() and out_file.stat().st_size > 1024 and not args.force:
            skipped += 1
            continue
        scene.frame_set(f)
        scene.render.filepath = str(out_file)
        bpy.ops.render.render(write_still=True)
        rendered += 1
        if rendered == 1 or rendered % 10 == 0 or idx == len(frames):
            print(f"RENDER_PROGRESS frame={f}/{scene.frame_end} done={rendered + skipped}/{len(frames)} elapsed={time.time() - t0:.1f}s", flush=True)

    print(
        f"SHOT_RENDER_OK blend={blend_path.name} device={active_dev} "
        f"rendered={rendered} skipped={skipped} total={len(frames)} elapsed={time.time() - t0:.1f}s",
        flush=True,
    )


def main() -> None:
    args = parse_args()
    if args.mode == "scaffold":
        run_scaffold(args)
    else:
        run_render(args)


if __name__ == "__main__":
    main()
