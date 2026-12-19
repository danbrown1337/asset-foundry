"""Headless Blender 4.x Cinema Test Reel Renderer (Mixamo Acting + Cycles AgX).

Opens a `<id>_film_lookdev.blend` file, animates the real 23-bone `mixamorig:*`
skeleton from A-pose into a natural poised character performance (arms relaxed,
breathing cycle, contemplative head turn + subtle analytical nod + forearm gesture),
animates a slow cinematic dolly/arc camera with shallow depth of field, and renders
either pose verification frames (`--check-frames`) or a full 24fps frame sequence.

Usage:
  blender --background dr_arthur_crane_film_lookdev.blend --python-exit-code 1 \\
    --python packages/blender_workers/render_cinema_reel.py -- \\
    --out-dir /tmp/crane_reel --frames 96 --width 768 --height 432 --samples 14
"""

from __future__ import annotations

import argparse
import math
import sys
import time
from pathlib import Path


def parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="Render animated Cycles AgX character cinema reel")
    parser.add_argument("--out-dir", required=True, help="Directory for rendered PNG frames")
    parser.add_argument("--frames", type=int, default=96, help="Total frames at 24fps (96 = 4.0s)")
    parser.add_argument("--width", type=int, default=768)
    parser.add_argument("--height", type=int, default=432)
    parser.add_argument("--samples", type=int, default=14)
    parser.add_argument("--check-frames", default="", help="Comma-separated frames to render for quick pose check, e.g. 1,55")
    return parser.parse_args(argv)


def _rotate_bone_world_axis(pbone, arm_obj, world_axis, angle_deg: float) -> None:
    """Apply a clean rotation around a WORLD axis (X=pitch, Y=roll, Z=yaw) in bone local pose space."""
    from mathutils import Matrix, Vector  # type: ignore[import-not-found]

    # Convert desired world-space axis into the pose bone's local rest-aligned space
    bone_world_rot = (arm_obj.matrix_world.to_3x3() @ pbone.bone.matrix_local.to_3x3()).normalized()
    local_axis = (bone_world_rot.inverted() @ Vector(world_axis)).normalized()
    delta_q = Matrix.Rotation(math.radians(angle_deg), 3, local_axis).to_quaternion()
    pbone.rotation_mode = "QUATERNION"
    pbone.rotation_quaternion = (delta_q @ pbone.rotation_quaternion).normalized()


def _reset_pose(arm_obj) -> None:
    for pb in arm_obj.pose.bones:
        pb.rotation_mode = "QUATERNION"
        pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
        pb.location = (0.0, 0.0, 0.0)
        pb.scale = (1.0, 1.0, 1.0)


def _apply_acting_pose(arm_obj, t: float) -> None:
    """Apply smooth procedural acting pose at normalized time t in [0, 1].

    World axes after our film_lookdev_prep normalization:
      +X = character's LEFT (viewer's right)
      -Y = character's FRONT (toward camera)
      +Z = UP
    """
    _reset_pose(arm_obj)
    pb = arm_obj.pose.bones

    # Smooth easing helpers
    def smoothstep(edge0: float, edge1: float, x: float) -> float:
        u = max(0.0, min(1.0, (x - edge0) / max(edge1 - edge0, 1e-6)))
        return u * u * (3.0 - 2.0 * u)

    breath = math.sin(2.0 * math.pi * t * 1.25)  # ~1.25 calm breaths over 4s
    turn_to_cam = smoothstep(0.12, 0.58, t)      # turns from off-camera listening -> analytical gaze at lens
    nod = math.sin(math.pi * smoothstep(0.62, 0.92, t))  # subtle thoughtful nod near end
    gesture = smoothstep(0.28, 0.72, t)          # subtle right forearm/hand poise shift

    # 1. Relax arms down from 35-deg A-pose into natural tailored-suit posture
    # Right-hand rule around +Y (into screen): +angle lowers +X (LeftArm), -angle lowers -X (RightArm)
    if "mixamorig:LeftShoulder" in pb:
        _rotate_bone_world_axis(pb["mixamorig:LeftShoulder"], arm_obj, (0, 1, 0), 2.5 - 1.2 * breath)
    if "mixamorig:RightShoulder" in pb:
        _rotate_bone_world_axis(pb["mixamorig:RightShoulder"], arm_obj, (0, 1, 0), -2.5 + 1.2 * breath)

    if "mixamorig:LeftArm" in pb:
        _rotate_bone_world_axis(pb["mixamorig:LeftArm"], arm_obj, (0, 1, 0), 21.0 - 1.4 * breath)
        _rotate_bone_world_axis(pb["mixamorig:LeftArm"], arm_obj, (1, 0, 0), -6.0)  # gentle forward drape
    if "mixamorig:LeftForeArm" in pb:
        _rotate_bone_world_axis(pb["mixamorig:LeftForeArm"], arm_obj, (1, 0, 0), -14.0 - 3.0 * breath)
        _rotate_bone_world_axis(pb["mixamorig:LeftForeArm"], arm_obj, (0, 0, 1), -6.0)

    if "mixamorig:RightArm" in pb:
        _rotate_bone_world_axis(pb["mixamorig:RightArm"], arm_obj, (0, 1, 0), -20.0 + 1.4 * breath)
        _rotate_bone_world_axis(pb["mixamorig:RightArm"], arm_obj, (1, 0, 0), -10.0 - 5.0 * gesture)
    if "mixamorig:RightForeArm" in pb:
        _rotate_bone_world_axis(pb["mixamorig:RightForeArm"], arm_obj, (1, 0, 0), -22.0 - 12.0 * gesture)
        _rotate_bone_world_axis(pb["mixamorig:RightForeArm"], arm_obj, (0, 0, 1), 10.0 + 6.0 * gesture)
    if "mixamorig:RightHand" in pb:
        _rotate_bone_world_axis(pb["mixamorig:RightHand"], arm_obj, (0, 1, 0), 6.0 * gesture)

    # 2. Subtle torso weight shift & breathing
    if "mixamorig:Hips" in pb:
        _rotate_bone_world_axis(pb["mixamorig:Hips"], arm_obj, (0, 0, 1), -8.0 + 7.0 * turn_to_cam)
    if "mixamorig:Spine" in pb:
        _rotate_bone_world_axis(pb["mixamorig:Spine"], arm_obj, (1, 0, 0), -1.5 + 1.4 * breath)
        _rotate_bone_world_axis(pb["mixamorig:Spine"], arm_obj, (0, 0, 1), -5.0 + 6.0 * turn_to_cam)
    if "mixamorig:Spine1" in pb:
        _rotate_bone_world_axis(pb["mixamorig:Spine1"], arm_obj, (1, 0, 0), 1.6 * breath)
    if "mixamorig:Spine2" in pb:
        _rotate_bone_world_axis(pb["mixamorig:Spine2"], arm_obj, (0, 0, 1), -6.0 + 9.0 * turn_to_cam)
        _rotate_bone_world_axis(pb["mixamorig:Spine2"], arm_obj, (1, 0, 0), 1.4 * breath)

    # 3. Expressive head & neck turn (off-camera contemplative -> direct analytical gaze + gentle nod)
    head_yaw = -20.0 + 24.0 * turn_to_cam
    head_pitch = 4.0 - 3.0 * turn_to_cam + 8.5 * nod
    head_tilt = -4.0 + 6.0 * turn_to_cam
    if "mixamorig:Neck" in pb:
        _rotate_bone_world_axis(pb["mixamorig:Neck"], arm_obj, (0, 0, 1), head_yaw * 0.42)
        _rotate_bone_world_axis(pb["mixamorig:Neck"], arm_obj, (1, 0, 0), head_pitch * 0.35)
    if "mixamorig:Head" in pb:
        _rotate_bone_world_axis(pb["mixamorig:Head"], arm_obj, (0, 0, 1), head_yaw * 0.58)
        _rotate_bone_world_axis(pb["mixamorig:Head"], arm_obj, (1, 0, 0), head_pitch * 0.65)
        _rotate_bone_world_axis(pb["mixamorig:Head"], arm_obj, (0, 1, 0), head_tilt)


def _point_at(obj, target_vec) -> None:
    from mathutils import Vector  # type: ignore[import-not-found]

    direction = Vector(target_vec) - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def _setup_cinema_backdrop(scene) -> None:
    """Create a dark moody 1928 study studio sweep backdrop so shadows and rim lights pop."""
    import bpy  # type: ignore[import-not-found]

    # Warm dark vignette studio cyclorama wall behind character
    bpy.ops.mesh.primitive_plane_add(size=12.0, location=(0.0, 2.55, 1.5))
    wall = bpy.context.active_object
    wall.name = "Cinema_Backdrop_Wall"
    wall.rotation_euler.x = math.radians(90.0)
    mat = bpy.data.materials.new("MAT_Noir_Study_Backdrop")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (0.018, 0.024, 0.022, 1.0)  # Deep charcoal-emerald study wall
    bsdf.inputs["Roughness"].default_value = 0.92
    wall.data.materials.append(mat)

    # Soft diffused practical warm lamp glow on the backdrop wall for cinema depth
    ldata = bpy.data.lights.new("BACKDROP_Practical_Warm", type="SPOT")
    ldata.energy = 135.0
    ldata.color = (1.0, 0.74, 0.44)
    ldata.spot_size = math.radians(68.0)
    ldata.spot_blend = 1.0
    ldata.shadow_soft_size = 0.85
    lobj = bpy.data.objects.new("BACKDROP_Practical_Warm", ldata)
    lobj.location = (-0.9, 1.1, 1.95)
    _point_at(lobj, (0.35, 2.55, 1.48))
    scene.collection.objects.link(lobj)


def main() -> None:
    import bpy  # type: ignore[import-not-found]
    from mathutils import Vector  # type: ignore[import-not-found]

    args = parse_args()
    scene = bpy.context.scene
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    arm_obj = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
    if arm_obj is None:
        raise RuntimeError("No Armature found in .blend file.")

    # Fast high-quality Cycles AgX settings tuned for CPU video rendering
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = args.samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.03
    scene.cycles.use_denoising = False  # Distro Blender lacks OIDN; ffmpeg hqdn3d denoises cleanly in post
    scene.cycles.max_bounces = 3
    scene.cycles.diffuse_bounces = 2
    scene.cycles.glossy_bounces = 2
    scene.cycles.transmission_bounces = 2
    scene.cycles.transparent_max_bounces = 4
    scene.cycles.sample_clamp_direct = 6.0
    scene.cycles.sample_clamp_indirect = 3.0
    scene.render.use_persistent_data = True

    scene.render.resolution_x = args.width
    scene.render.resolution_y = args.height
    scene.render.resolution_percentage = 100
    scene.render.fps = 24
    scene.render.film_transparent = False
    scene.render.use_single_layer = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_depth = "8"

    # Render ONLY char_beauty (disable compositor multi-layer evaluation for 3x speedup)
    scene.use_nodes = False
    for vl in scene.view_layers:
        vl.use = (vl.name == "char_beauty")
    bpy.context.window.view_layer = scene.view_layers["char_beauty"]

    _setup_cinema_backdrop(scene)

    # Create animated cinema camera (52mm lens, slow Steadicam arc + gentle push-in with proper headroom)
    cdata = bpy.data.cameras.new("CAM_Cinema_Reel")
    cdata.lens = 52.0
    cdata.sensor_width = 36.0
    cdata.dof.use_dof = True
    cdata.dof.aperture_fstop = 3.2
    cam = bpy.data.objects.new("CAM_Cinema_Reel", cdata)
    scene.collection.objects.link(cam)
    scene.camera = cam

    # Measure character height for exact framing
    meshes = [o for o in bpy.data.objects if o.type == "MESH" and "ShadowCatcher" not in o.name and "Backdrop" not in o.name]
    depsgraph = bpy.context.evaluated_depsgraph_get()
    max_z = 1.82
    for m in meshes:
        ev = m.evaluated_get(depsgraph)
        me = ev.to_mesh()
        try:
            zs = [(ev.matrix_world @ v.co).z for v in me.vertices]
            if zs:
                max_z = max(max_z, max(zs))
        finally:
            ev.to_mesh_clear()

    # Determine which frames to render
    if args.check_frames.strip():
        frame_list = [int(x.strip()) for x in args.check_frames.split(",") if x.strip()]
    else:
        frame_list = list(range(1, args.frames + 1))

    t0 = time.time()
    for idx, f in enumerate(frame_list, start=1):
        t = (f - 1) / max(args.frames - 1, 1)
        scene.frame_set(f)
        _apply_acting_pose(arm_obj, t)

        # Smooth slow camera arc (-16 deg -> +14 deg) + subtle push-in (2.15m -> 1.65m) framed cleanly with headroom
        eased = t * t * (3.0 - 2.0 * t)
        az = math.radians(-16.0 + 30.0 * eased)
        dist = 2.15 - 0.48 * eased
        cam_z = max_z * (0.81 + 0.03 * eased)
        target = Vector((0.0, 0.0, max_z * (0.80 + 0.04 * eased)))
        cam.location = Vector((dist * math.sin(az), -dist * math.cos(az), cam_z))
        _point_at(cam, target)
        cdata.dof.focus_distance = (target - cam.location).length

        bpy.context.view_layer.update()
        out_png = out_dir / f"frame_{f:04d}.png"
        scene.render.filepath = str(out_png)
        ft0 = time.time()
        bpy.ops.render.render(write_still=True)
        dt = time.time() - ft0
        if idx == 1 or idx % 12 == 0 or idx == len(frame_list):
            print(f"FRAME {f}/{args.frames} ({idx}/{len(frame_list)}) rendered in {dt:.2f}s (total {time.time() - t0:.1f}s)", flush=True)

    print(f"REEL_FRAMES_OK count={len(frame_list)} total_s={time.time() - t0:.1f} out={out_dir}", flush=True)


if __name__ == "__main__":
    main()
