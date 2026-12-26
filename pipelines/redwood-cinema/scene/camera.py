"""100-Acre Cinematic Camera Choreography:
Sweeping 30-second aerial-to-trail-to-lodge-to-twilight estate camera (plus optional character tracking)."""

import math
import bpy
from mathutils import Vector

from scene.math_utils import trail_center_x, terrain_height, lerp


def _catmull_rom(p0: Vector, p1: Vector, p2: Vector, p3: Vector, t: float) -> Vector:
    """Centripetal-style smooth Catmull-Rom spline interpolation between p1 and p2."""
    t2 = t * t
    t3 = t2 * t
    return 0.5 * (
        (2.0 * p1)
        + (-p0 + p2) * t
        + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
        + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3
    )


def _sample_spline(waypoints: list[tuple[float, Vector]], u: float) -> Vector:
    """Sample a time-parameterized list of (u_time, Vector) waypoints with smooth cubic interpolation."""
    if u <= waypoints[0][0]:
        return waypoints[0][1].copy()
    if u >= waypoints[-1][0]:
        return waypoints[-1][1].copy()

    idx = 0
    for i in range(len(waypoints) - 1):
        if waypoints[i][0] <= u <= waypoints[i + 1][0]:
            idx = i
            break

    u0, p1 = waypoints[idx]
    u1, p2 = waypoints[idx + 1]
    local_t = (u - u0) / max(1e-6, u1 - u0)

    p0 = waypoints[max(0, idx - 1)][1]
    p3 = waypoints[min(len(waypoints) - 1, idx + 2)][1]
    return _catmull_rom(p0, p1, p2, p3, local_t)


def build_cinema_camera(
    scene: bpy.types.Scene,
    collection: bpy.types.Collection,
    target_rig: bpy.types.Object | None = None,
    total_frames: int = 720,
    fps: int = 24,
    start_y: float = 6.5,
    end_y: float = 25.5,
) -> bpy.types.Object:
    """Create a sweeping 100-acre estate cinema camera (or optional character-tracking Steadicam).

    4 Showcase Beats across 30 seconds (720 frames @ 24fps):
      1. Frames   1..180 (0-7.5s)  : High aerial crane soaring over the 100-acre misty redwood canopy,
                                     revealing the creek, Timber Lodge, Workshop Barn & Ridge Watchtower.
      2. Frames 180..420 (7.5-17.5s): Ground-level glide along the cathedral redwood trail & arched creek
                                     footbridge toward the sunlit Timber Lodge through golden god rays.
      3. Frames 420..560 (17.5-23.3s): Hero 3/4 portrait of the Timber Redwood Lodge & sentinel redwoods
                                     bathed in blazing amber-orange sunset.
      4. Frames 560..720 (23.3-30s): Elevated moonlit twilight pullback over the misty 100-acre valley
                                     as glowing Lodge, Barn, Bridge & Ridge Lookout lights shine through the blue mist.
    """
    cam_data = bpy.data.cameras.new("CinemaCam_Data")
    cam_data.lens = 26.0
    cam_data.sensor_width = 36.0
    cam_data.clip_start = 0.2
    cam_data.clip_end = 980.0  # Covers entire 636m x 636m (900m diagonal) 100-acre estate with zero clipping!

    cam_data.dof.use_dof = True
    cam_data.dof.aperture_fstop = 5.6

    cam_obj = bpy.data.objects.new("CinemaCamera", cam_data)
    collection.objects.link(cam_obj)
    scene.camera = cam_obj

    aim_empty = bpy.data.objects.new("CameraAimTarget", None)
    collection.objects.link(aim_empty)

    track = cam_obj.constraints.new(type="TRACK_TO")
    track.target = aim_empty
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"

    cam_data.dof.focus_object = aim_empty

    frames = list(range(1, total_frames + 1, 12))
    if frames[-1] != total_frames:
        frames.append(total_frames)

    # Optional hero-character Steadicam mode when --with-character is enabled
    if target_rig is not None:
        cam_data.lens = 35.0
        cam_data.dof.aperture_fstop = 3.5
        for fr in frames:
            u = (fr - 1) / float(max(1, total_frames - 1))
            t_sec = (fr - 1) / float(fps)
            char_y = lerp(start_y, end_y, u)
            char_x = trail_center_x(char_y)
            char_z = terrain_height(char_x, char_y)
            trail_dist = lerp(4.8, 6.4, u)
            lateral = math.sin(u * math.pi * 1.15 - 0.55) * 1.65
            cam_y = char_y - trail_dist
            cam_x = trail_center_x(cam_y) + lateral
            cam_z = terrain_height(cam_x, cam_y) + lerp(1.55, 2.05, u) + math.sin(t_sec * 0.7) * 0.06
            cam_obj.location = (cam_x, cam_y, cam_z)
            cam_obj.keyframe_insert(data_path="location", frame=fr)
            aim_y = char_y + lerp(2.2, 4.5, u)
            aim_x = lerp(char_x, trail_center_x(aim_y), 0.35)
            aim_z = char_z + lerp(1.55, 2.35, u)
            aim_empty.location = (aim_x, aim_y, aim_z)
            aim_empty.keyframe_insert(data_path="location", frame=fr)
        return cam_obj

    # --- Default 100-Acre Procedural Estate Showcase Camera ---
    # Exact ground-verified trail elevations for low cathedral beats
    trail_y_bridge_approach = -32.8
    trail_x_bridge_approach = trail_center_x(trail_y_bridge_approach)
    trail_z_bridge_approach = terrain_height(trail_x_bridge_approach, trail_y_bridge_approach) + 2.2

    trail_y_north_bridge = -13.0
    trail_x_north_bridge = trail_center_x(trail_y_north_bridge)
    trail_z_north_bridge = terrain_height(trail_x_north_bridge, trail_y_north_bridge) + 2.6

    # Time-normalized (u in [0, 1]) camera & aim splines synced cleanly with lighting keyframes:
    #   u = 0.000 (f=  1): High 100-acre aerial drone vista looking cleanly into the meadow clearing, creek & tower
    #   u = 0.388 (f=280): Ground-level trail & arched creek footbridge looking straight up to sunlit Lodge
    #   u = 0.722 (f=520): Hero 3/4 Lodge meadow sunset portrait (full gable, porch, stone chimney & redwoods)
    #   u = 1.000 (f=720): Elevated moonlit twilight crane looking into the glowing Lodge, Barn, Bridge & Tower
    cam_waypoints = [
        (0.000, Vector((-36.0, -68.0, 74.0))),
        (0.180, Vector((-14.0, -54.0, 34.0))),
        (0.388, Vector((trail_x_bridge_approach + 0.5, trail_y_bridge_approach, trail_z_bridge_approach))),
        (0.550, Vector((trail_x_north_bridge - 0.8, trail_y_north_bridge, trail_z_north_bridge))),
        (0.722, Vector((-10.2, -6.8, 5.1))),
        (0.860, Vector((-22.0, -30.0, 28.0))),
        (1.000, Vector((-32.0, -54.0, 56.0))),
    ]

    aim_waypoints = [
        (0.000, Vector((4.0, 20.0, 8.0))),
        (0.180, Vector((1.0, 4.0, 5.0))),
        (0.388, Vector((0.0, 5.0, 3.8))),
        (0.550, Vector((0.4, 12.0, 5.8))),
        (0.722, Vector((1.2, 13.0, 5.8))),
        (0.860, Vector((4.0, 17.0, 9.0))),
        (1.000, Vector((6.0, 21.0, 9.5))),
    ]

    lens_keys = [
        (1,                        24.0),
        (int(total_frames * 0.39), 29.0),
        (int(total_frames * 0.72), 27.0),
        (total_frames,             25.0),
    ]
    for fr, fl in lens_keys:
        cam_data.lens = fl
        cam_data.keyframe_insert(data_path="lens", frame=fr)

    for fr in frames:
        u = (fr - 1) / float(max(1, total_frames - 1))
        pos = _sample_spline(cam_waypoints, u)
        aim = _sample_spline(aim_waypoints, u)

        # Safety floor so spline overshoot never dips below terrain surface
        min_z = terrain_height(pos.x, pos.y) + 1.85
        if pos.z < min_z:
            pos.z = min_z

        cam_obj.location = pos
        cam_obj.keyframe_insert(data_path="location", frame=fr)

        aim_empty.location = aim
        aim_empty.keyframe_insert(data_path="location", frame=fr)

    return cam_obj
