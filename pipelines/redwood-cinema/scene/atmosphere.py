"""100-Acre Physical Nishita Atmosphere + Reel-Style Morning -> Sunset -> Moonlit Twilight Cycle
with Volumetric Canopy God-Ray Shafts and Homogeneous Valley Mist Domain."""

import math
import bpy
from mathutils import Vector

import config


def _sun_rotation_from_angles(elev_deg: float, azim_deg: float):
    """Euler rotation for a directional SUN/MOON lamp shining FROM (azim_deg, elev_deg) diagonally into the valley."""
    eff_elev = max(12.0, elev_deg) if elev_deg < 4.0 else elev_deg
    elev = math.radians(eff_elev)
    az = math.radians(azim_deg)
    to_light = Vector((math.sin(az) * math.cos(elev), math.cos(az) * math.cos(elev), math.sin(elev))).normalized()
    return to_light.to_track_quat("Z", "Y").to_euler("XYZ")


def build_atmosphere(
    scene: bpy.types.Scene,
    collection: bpy.types.Collection,
    sun_elev_start_deg: float = 30.0,
    sun_elev_mid_deg: float = 13.5,
    sun_elev_end_deg: float = -4.0,
    sun_azimuth_deg: float = 32.0,
    fog_density: float = 0.0055,
    fog_anisotropy: float = 0.78,
    total_frames: int = 720,
    wireframe_mode: bool = False,
) -> tuple[bpy.types.World, bpy.types.Object | None]:
    """Configure full 100-acre physical sky, morning->sunset->twilight sun animation, and valley mist volume."""
    world = bpy.data.worlds.new("RedwoodEstate100A_Atmosphere")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")

    # Pitch-black studio void in glowing electric-blue wireframe breakdown mode!
    if wireframe_mode:
        bg.inputs["Color"].default_value = (0.003, 0.007, 0.018, 1.0)
        bg.inputs["Strength"].default_value = 1.0
        nt.links.new(bg.outputs["Background"], out.inputs["Surface"])
        return world, None

    # Blend Physical Nishita Daylight/Sunset Sky into rich Sapphire-Violet Moonlit Twilight at end of 30s!
    sky = nt.nodes.new("ShaderNodeTexSky")
    sky.sky_type = "NISHITA"
    sky.sun_disc = False
    sky.sun_elevation = math.radians(sun_elev_start_deg)
    sky.sun_rotation = math.radians(180.0 - sun_azimuth_deg)
    sky.altitude = 240.0
    sky.air_density = 1.35
    sky.dust_density = 2.4
    sky.ozone_density = 1.2

    mix_twilight = nt.nodes.new("ShaderNodeMix")
    mix_twilight.data_type = "RGBA"
    mix_twilight.inputs["Factor"].default_value = 0.0
    mix_twilight.inputs["B"].default_value = (0.04, 0.08, 0.18, 1.0)  # Deep moonlit sapphire twilight sky
    nt.links.new(sky.outputs["Color"], mix_twilight.inputs["A"])
    nt.links.new(mix_twilight.outputs["Result"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])

    # --- Primary MIS Directional Sun/Moon Lamp ---
    sun_data = bpy.data.lights.new("EstateSun_Data", type="SUN")
    sun_data.angle = math.radians(1.6)
    sun_obj = bpy.data.objects.new("EstateSun", sun_data)
    sun_obj.location = (60.0, 80.0, 95.0)
    collection.objects.link(sun_obj)

    # --- Diagonal Volumetric Canopy God-Ray Shafts (origins sit above mist ceiling z=63m to prevent aerial spot orbs) ---
    shaft_spots = []
    shaft_specs = [
        ("GodRayShaft_Bridge", (42.0, -4.0, 68.0), (-2.0, -24.0, 0.0), 420000.0, 14.0),
        ("GodRayShaft_Trail",  (40.0,  8.0, 68.0), (-2.0,  -9.0, 1.5), 380000.0, 14.0),
        ("GodRayShaft_Lodge",  (46.0, 34.0, 70.0), ( 0.0,  10.0, 3.0), 450000.0, 18.0),
    ]
    for sname, sloc, stgt, power, cone_deg in shaft_specs:
        sdata = bpy.data.lights.new(f"{sname}_Data", type="SPOT")
        sdata.energy = power
        sdata.spot_size = math.radians(cone_deg)
        sdata.spot_blend = 0.65
        sdata.shadow_soft_size = 0.85
        if hasattr(sdata, "volume_factor"):
            sdata.volume_factor = 0.55
        sobj = bpy.data.objects.new(sname, sdata)
        sobj.location = sloc
        aim = (Vector(stgt) - Vector(sloc)).normalized()
        sobj.rotation_euler = aim.to_track_quat("-Z", "Y").to_euler("XYZ")
        collection.objects.link(sobj)
        shaft_spots.append((sdata, power))

    # Animate Reel-Style Lighting Arc:
    #   Frame 1..380   -> Golden Morning (30° -> 22°)
    #   Frame 380..560 -> Blazing Amber-Orange Sunset (22° -> 13.5°)
    #   Frame 560..720 -> Cool Moonlit Sapphire Twilight (-4°) with glowing cabin windows & lookout beacon!
    f_morn = int(total_frames * 0.45)
    f_suns = int(total_frames * 0.72)
    f_twil = total_frames
    keyframes = [
        # (frame, elev_deg, sun_rgb,            sun_E, sky_str, twil_mix, shaft_rgb,           shaft_scale)
        (1,      sun_elev_start_deg, (1.00, 0.88, 0.64), 19.0, 0.66, 0.00, (1.00, 0.84, 0.50), 0.70),
        (f_morn, 23.0,               (1.00, 0.78, 0.46), 21.0, 0.56, 0.00, (1.00, 0.76, 0.42), 1.00),
        (f_suns, sun_elev_mid_deg,   (1.00, 0.44, 0.14), 22.0, 0.38, 0.10, (1.00, 0.42, 0.12), 0.65),
        (f_twil, sun_elev_end_deg,   (0.46, 0.66, 1.00), 12.5, 0.48, 0.86, (0.42, 0.62, 1.00), 0.15),
    ]
    for fr, elev, sun_rgb, sun_e, sky_str, twil_f, sh_rgb, sh_sc in keyframes:
        sky.sun_elevation = math.radians(max(2.0, elev))
        sky.keyframe_insert(data_path="sun_elevation", frame=fr)

        mix_twilight.inputs["Factor"].default_value = twil_f
        mix_twilight.inputs["Factor"].keyframe_insert(data_path="default_value", frame=fr)

        bg.inputs["Strength"].default_value = sky_str
        bg.inputs["Strength"].keyframe_insert(data_path="default_value", frame=fr)

        sun_obj.rotation_euler = _sun_rotation_from_angles(elev, sun_azimuth_deg)
        sun_obj.keyframe_insert(data_path="rotation_euler", frame=fr)

        sun_data.color = sun_rgb
        sun_data.keyframe_insert(data_path="color", frame=fr)

        sun_data.energy = sun_e
        sun_data.keyframe_insert(data_path="energy", frame=fr)

        for sd, base_p in shaft_spots:
            sd.color = sh_rgb
            sd.keyframe_insert(data_path="color", frame=fr)
            sd.energy = base_p * sh_sc
            sd.keyframe_insert(data_path="energy", frame=fr)

    # --- 100-Acre Bounded Homogeneous Valley Mist Domain (644m x 644m x 74m) ---
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, 26.0))
    fog_obj = bpy.context.active_object
    fog_obj.name = "VolumetricMistDomain_100Acres"
    fog_obj.scale = (config.PLOT_SIZE_M + 8.0, config.PLOT_SIZE_M + 8.0, 74.0)
    for col in list(fog_obj.users_collection):
        col.objects.unlink(fog_obj)
    collection.objects.link(fog_obj)

    fog_mat = bpy.data.materials.new("Mat_ForestMistVolume")
    fog_mat.use_nodes = True
    fnt = fog_mat.node_tree
    fnt.nodes.clear()

    fout = fnt.nodes.new("ShaderNodeOutputMaterial")
    vol = fnt.nodes.new("ShaderNodeVolumePrincipled")
    vol.inputs["Color"].default_value = (0.96, 0.94, 0.90, 1.0)
    vol.inputs["Density"].default_value = fog_density * 0.32
    vol.inputs["Anisotropy"].default_value = fog_anisotropy
    fnt.links.new(vol.outputs["Volume"], fout.inputs["Volume"])

    # Lighter mist for crisp 100-acre aerial vistas; lush golden mist on ground trail/bridge!
    dens_keys = [
        (1,                        fog_density * 0.30),
        (int(total_frames * 0.22), fog_density * 0.55),
        (int(total_frames * 0.40), fog_density * 0.92),
        (int(total_frames * 0.72), fog_density * 0.48),
        (total_frames,             fog_density * 0.34),
    ]
    for fr, dval in dens_keys:
        vol.inputs["Density"].default_value = dval
        vol.inputs["Density"].keyframe_insert(data_path="default_value", frame=fr)

    fog_obj.data.materials.append(fog_mat)
    fog_obj.visible_shadow = False

    return world, fog_obj
