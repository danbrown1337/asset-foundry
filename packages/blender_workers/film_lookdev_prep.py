"""Headless Blender 4.x Film LookDev & Cycles AgX Production Prep Worker.

Converts a Mixamo-rigged character FBX (from Asset Foundry / Tripo v3.1 Ultra) into a
self-contained, cinema-ready `.blend` file matching the *Echoes of 1928* specification:
  - Exact metric height normalization & floor grounding (Z = 0)
  - Cycles + AgX color management + OpenImageDenoise (RGB + Albedo + Normal)
  - Principled BSDF v2 LookDev upgrade (Non-Color roughness/metallic/normal, cloth sheen,
    albedo de-shadow tweak) + pre-built Assign-ready material presets (Skin SSS, Wool,
    Silk, Brass, Eye Cornea)
  - Pre-initialized facial Shape Key slots compatible with Rhubarb / Qwen3-TTS lip-sync
  - 3-point temporal palette lighting rig (`hypno_study_present` or `noir_1928`)
  - 3 View Layers (`char_beauty`, `char_matte`, `char_shadow`) + 16-bit Half-Float
    Multilayer OpenEXR Compositor File Output node
  - Hero 50mm + Close-Up 85mm (f/2.8 DoF) cameras + optional Cycles preview render
  - Packed textures so the `.blend` opens cleanly on Atlas or any workstation

Usage:
  blender --background --factory-startup --python film_lookdev_prep.py -- \\
    --input rigged_mixamo.fbx \\
    --out-blend dr_arthur_crane_film_lookdev.blend \\
    --character-id dr_arthur_crane \\
    --height 1.82 \\
    --palette hypno_study_present \\
    --render-preview preview.png
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path


PALETTE_PRESETS = {
    "hypno_study_present": {
        "key_color": (1.0, 0.86, 0.68),       # Warm mahogany/tungsten practical
        "key_energy": 260.0,
        "fill_color": (0.62, 0.78, 0.72),     # Subtle emerald-slate study bounce
        "fill_energy": 65.0,
        "rim_color": (1.0, 0.90, 0.74),       # Warm brass edge separation
        "rim_energy": 210.0,
        "world_color": (0.025, 0.028, 0.030),
        "sheen_tint": (0.85, 0.78, 0.68, 1.0),
    },
    "noir_1928": {
        "key_color": (0.76, 0.86, 1.0),       # Wet slate / moonlight key
        "key_energy": 250.0,
        "fill_color": (0.48, 0.56, 0.76),     # Midnight navy fill
        "fill_energy": 55.0,
        "rim_color": (1.0, 0.78, 0.50),       # Tarnished gold streetlamp rim
        "rim_energy": 240.0,
        "world_color": (0.018, 0.022, 0.034),
        "sheen_tint": (0.72, 0.80, 0.95, 1.0),
    },
}

LIPSYNC_SHAPE_KEYS = [
    "Blink_L",
    "Blink_R",
    "Brow_Up",
    "Brow_Furrow",
    "Smile_Subtle",
    "Jaw_Open",
    "Viseme_AA",
    "Viseme_EE",
    "Viseme_OH",
    "Viseme_OO",
    "Viseme_MBP",
    "Viseme_FV",
]


def parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="Blender Cycles AgX Film LookDev Prep")
    parser.add_argument("--mode", choices=["character", "scene01"], default="character")
    parser.add_argument("--input", help="Input rigged FBX or GLB path (character mode)")
    parser.add_argument("--out-blend", required=True, help="Output .blend path")
    parser.add_argument("--out-usd", default="", help="Optional output rigged .usdc/.usda path")
    parser.add_argument("--character-id", default="character", help="Asset ID")
    parser.add_argument("--height", type=float, default=1.80, help="Target metric height in meters")
    parser.add_argument("--palette", choices=list(PALETTE_PRESETS.keys()), default="hypno_study_present")
    parser.add_argument("--cloth-type", choices=["wool", "silk"], default="wool")
    parser.add_argument("--rotate-z-deg", type=float, default=0.0, help="Extra Z rotation in degrees to face -Y camera")
    parser.add_argument("--render-preview", default="", help="Optional Cycles AgX preview PNG path")
    parser.add_argument("--preview-samples", type=int, default=32, help="Cycles samples for preview render")
    parser.add_argument("--preview-res", type=int, default=768, help="Square/portrait preview height in px")
    # Scene 1 staging mode inputs
    parser.add_argument("--crane-blend", default="", help="Dr. Crane lookdev .blend for scene01 mode")
    parser.add_argument("--julian-blend", default="", help="Julian Vance lookdev .blend for scene01 mode")
    return parser.parse_args(argv)


def _set_input_safe(node, names: list[str], value) -> None:
    for name in names:
        sock = node.inputs.get(name)
        if sock is not None:
            sock.default_value = value
            return


def _configure_cycles_agx(scene, samples: int = 128, res_x: int = 1920, res_y: int = 1080) -> None:
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.015
    scene.cycles.use_denoising = True
    try:
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
        scene.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    except Exception:
        pass
    scene.cycles.max_bounces = 8
    scene.cycles.diffuse_bounces = 4
    scene.cycles.glossy_bounces = 4
    scene.cycles.transmission_bounces = 6
    scene.cycles.transparent_max_bounces = 8
    scene.cycles.sample_clamp_direct = 8.0
    scene.cycles.sample_clamp_indirect = 4.0

    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.resolution_percentage = 100
    scene.render.fps = 24
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = "OPEN_EXR_MULTILAYER"
    scene.render.image_settings.color_depth = "16"
    try:
        scene.render.image_settings.exr_codec = "DWAA"
    except Exception:
        pass

    # AgX filmic view transform (Blender 4.0+)
    scene.display_settings.display_device = "sRGB"
    for transform in ("AgX", "Filmic"):
        try:
            scene.view_settings.view_transform = transform
            break
        except Exception:
            continue
    for look in ("AgX - Medium High Contrast", "AgX - Base Contrast", "Medium High Contrast", "None"):
        try:
            scene.view_settings.look = look
            break
        except Exception:
            continue
    scene.view_settings.exposure = 0.15
    scene.view_settings.gamma = 1.0


def _upgrade_character_materials(meshes, palette_cfg: dict, cloth_type: str) -> None:
    import bpy  # type: ignore[import-not-found]

    primary_base_img = None
    primary_norm_img = None
    primary_rough_img = None

    for obj in meshes:
        for slot in obj.material_slots:
            mat = slot.material
            if not mat:
                continue
            mat.use_nodes = True
            nt = mat.node_tree
            nodes = nt.nodes
            links = nt.links

            bsdf = next((n for n in nodes if n.type == "BSDF_PRINCIPLED"), None)
            if not bsdf:
                continue

            # Fix image texture color spaces and record primary maps
            for node in nodes:
                if node.type == "TEX_IMAGE" and node.image is not None:
                    img = node.image
                    lname = (img.name or "").lower()
                    # Detect socket usage
                    out_links = list(node.outputs[0].links)
                    to_sockets = {lk.to_socket.name.lower() for lk in out_links}
                    is_color = "base color" in to_sockets or "albedo" in lname or "diffuse" in lname
                    if is_color:
                        img.colorspace_settings.name = "sRGB"
                        if primary_base_img is None:
                            primary_base_img = img
                    else:
                        try:
                            img.colorspace_settings.name = "Non-Color"
                        except Exception:
                            pass
                        if any("normal" in s for s in to_sockets) or "normal" in lname:
                            primary_norm_img = img
                        if any("rough" in s for s in to_sockets) or "rough" in lname:
                            primary_rough_img = img

            # Insert subtle HSV albedo lift before Base Color (helps remove baked neural ambient shadows)
            bc_input = bsdf.inputs.get("Base Color")
            if bc_input and bc_input.is_linked:
                src_socket = bc_input.links[0].from_socket
                hsv = nodes.new("ShaderNodeHueSaturation")
                hsv.label = "Film_Albedo_Delight"
                hsv.location = (bsdf.location.x - 220, bsdf.location.y + 180)
                hsv.inputs["Saturation"].default_value = 1.03
                hsv.inputs["Value"].default_value = 1.06
                links.remove(bc_input.links[0])
                links.new(src_socket, hsv.inputs["Color"])
                links.new(hsv.outputs["Color"], bc_input)

            # Clamp Roughness via Map Range so textiles never look glossy/plastic
            r_input = bsdf.inputs.get("Roughness")
            if r_input and r_input.is_linked:
                src_socket = r_input.links[0].from_socket
                mr = nodes.new("ShaderNodeMapRange")
                mr.label = "Film_Roughness_Clamp"
                mr.location = (bsdf.location.x - 220, bsdf.location.y - 40)
                mr.clamp = True
                mr.inputs["To Min"].default_value = 0.24 if cloth_type == "silk" else 0.36
                mr.inputs["To Max"].default_value = 0.88
                links.remove(r_input.links[0])
                links.new(src_socket, mr.inputs["Value"])
                links.new(mr.outputs["Result"], r_input)
            elif r_input:
                r_input.default_value = 0.35 if cloth_type == "silk" else 0.58

            # Blender 4.0 Principled BSDF v2 film sheen + gentle SSS baseline
            _set_input_safe(bsdf, ["Sheen Weight", "Sheen"], 0.28 if cloth_type == "silk" else 0.48)
            _set_input_safe(bsdf, ["Sheen Roughness"], 0.45 if cloth_type == "silk" else 0.62)
            try:
                sheen_tint = bsdf.inputs.get("Sheen Tint")
                if sheen_tint is not None:
                    if hasattr(sheen_tint.default_value, "__len__"):
                        sheen_tint.default_value = palette_cfg["sheen_tint"]
                    else:
                        sheen_tint.default_value = 0.45
            except Exception:
                pass
            _set_input_safe(bsdf, ["Subsurface Weight", "Subsurface"], 0.06)
            _set_input_safe(bsdf, ["Subsurface Scale"], 0.006)
            _set_input_safe(bsdf, ["Specular IOR Level", "Specular"], 0.45)

    # Create ready-to-assign film material presets sharing the character's UV textures
    def _make_preset(name: str, cfg: dict) -> None:
        if name in bpy.data.materials:
            return
        mat = bpy.data.materials.new(name=name)
        mat.use_nodes = True
        mat.use_fake_user = True
        nt = mat.node_tree
        nodes = nt.nodes
        links = nt.links
        bsdf = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
        if primary_base_img and cfg.get("use_base_map", True):
            tex = nodes.new("ShaderNodeTexImage")
            tex.image = primary_base_img
            tex.location = (-450, 220)
            links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        elif "base_color" in cfg:
            bsdf.inputs["Base Color"].default_value = cfg["base_color"]
        if primary_norm_img and cfg.get("use_normal_map", True):
            ntex = nodes.new("ShaderNodeTexImage")
            ntex.image = primary_norm_img
            ntex.location = (-680, -240)
            nmap = nodes.new("ShaderNodeNormalMap")
            nmap.location = (-360, -240)
            nmap.inputs["Strength"].default_value = cfg.get("normal_strength", 0.85)
            links.new(ntex.outputs["Color"], nmap.inputs["Color"])
            links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
        for sock_names, val in cfg.get("props", []):
            _set_input_safe(bsdf, sock_names, val)

    _make_preset(
        "PRESET_Skin_SSS_AgX",
        {
            "normal_strength": 0.65,
            "props": [
                (["Roughness"], 0.44),
                (["Metallic"], 0.0),
                (["Subsurface Weight", "Subsurface"], 0.24),
                (["Subsurface Scale"], 0.008),
                (["Coat Weight", "Clearcoat"], 0.08),
                (["Coat Roughness", "Clearcoat Roughness"], 0.35),
                (["Specular IOR Level", "Specular"], 0.52),
            ],
        },
    )
    _make_preset(
        "PRESET_Wool_Tweed_AgX",
        {
            "normal_strength": 1.10,
            "props": [
                (["Roughness"], 0.78),
                (["Metallic"], 0.0),
                (["Sheen Weight", "Sheen"], 0.72),
                (["Sheen Roughness"], 0.65),
                (["Specular IOR Level", "Specular"], 0.28),
            ],
        },
    )
    _make_preset(
        "PRESET_Silk_Velvet_AgX",
        {
            "normal_strength": 0.75,
            "props": [
                (["Roughness"], 0.28),
                (["Metallic"], 0.0),
                (["Anisotropic"], 0.35),
                (["Sheen Weight", "Sheen"], 0.42),
                (["Sheen Roughness"], 0.35),
            ],
        },
    )
    _make_preset(
        "PRESET_Patinated_Brass_AgX",
        {
            "use_base_map": False,
            "use_normal_map": False,
            "base_color": (0.72, 0.55, 0.26, 1.0),
            "props": [
                (["Metallic"], 1.0),
                (["Roughness"], 0.28),
            ],
        },
    )
    _make_preset(
        "PRESET_Eye_Cornea_Glass",
        {
            "use_base_map": False,
            "use_normal_map": False,
            "base_color": (1.0, 1.0, 1.0, 1.0),
            "props": [
                (["Roughness"], 0.02),
                (["IOR"], 1.38),
                (["Transmission Weight", "Transmission"], 1.0),
                (["Coat Weight", "Clearcoat"], 1.0),
                (["Coat Roughness", "Clearcoat Roughness"], 0.02),
            ],
        },
    )


def _add_lipsync_shape_keys(meshes) -> None:
    if not meshes:
        return
    # Add shape keys to the largest mesh (primary body/head mesh)
    hero = max(meshes, key=lambda m: len(m.data.vertices))
    if hero.data.shape_keys is None:
        hero.shape_key_add(name="Basis", from_mix=False)
    existing = {k.name for k in hero.data.shape_keys.key_blocks}
    for key_name in LIPSYNC_SHAPE_KEYS:
        if key_name not in existing:
            hero.shape_key_add(name=key_name, from_mix=False)


def _link_only_to_collection(obj, target_col) -> None:
    for col in list(obj.users_collection):
        col.objects.unlink(obj)
    target_col.objects.link(obj)


def _point_at(obj, target_vec) -> None:
    from mathutils import Vector  # type: ignore[import-not-found]

    direction = Vector(target_vec) - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def _create_area_light(name: str, location, target, energy: float, color, size: float, col):
    import bpy  # type: ignore[import-not-found]

    ldata = bpy.data.lights.new(name=name, type="AREA")
    ldata.energy = energy
    ldata.color = color
    ldata.size = size
    ldata.shape = "RECTANGLE"
    ldata.size_y = size * 1.35
    lobj = bpy.data.objects.new(name=name, object_data=ldata)
    lobj.location = location
    _point_at(lobj, target)
    col.objects.link(lobj)
    return lobj


def _setup_world(scene, world_color) -> None:
    import bpy  # type: ignore[import-not-found]

    world = bpy.data.worlds.new("World_Echoes1928")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (*world_color, 1.0)
        bg.inputs["Strength"].default_value = 0.75


def _setup_view_layers_and_compositor(scene, char_col, shadow_col, char_id: str) -> None:
    # Rename default View Layer to char_beauty
    vl_beauty = scene.view_layers[0]
    vl_beauty.name = "char_beauty"
    vl_beauty.use_pass_combined = True
    vl_beauty.use_pass_z = True
    vl_beauty.use_pass_ambient_occlusion = True

    def _find_lc(root_lc, col_name: str):
        if root_lc.collection.name == col_name:
            return root_lc
        for child in root_lc.children:
            hit = _find_lc(child, col_name)
            if hit:
                return hit
        return None

    # In char_beauty: hide shadow catcher plane so beauty is clean alpha
    lc_shadow_in_beauty = _find_lc(vl_beauty.layer_collection, shadow_col.name)
    if lc_shadow_in_beauty:
        lc_shadow_in_beauty.exclude = True

    # View Layer 2: char_matte (Cryptomatte Object + Material)
    vl_matte = scene.view_layers.new(name="char_matte")
    vl_matte.use_pass_cryptomatte_object = True
    vl_matte.use_pass_cryptomatte_material = True
    vl_matte.pass_cryptomatte_depth = 6
    lc_shadow_in_matte = _find_lc(vl_matte.layer_collection, shadow_col.name)
    if lc_shadow_in_matte:
        lc_shadow_in_matte.exclude = True

    # View Layer 3: char_shadow (Character indirect-only, shadow catcher active)
    vl_shadow = scene.view_layers.new(name="char_shadow")
    lc_char_in_shadow = _find_lc(vl_shadow.layer_collection, char_col.name)
    if lc_char_in_shadow:
        lc_char_in_shadow.indirect_only = True

    # Wire Multilayer EXR Compositor
    scene.use_nodes = True
    ct = scene.node_tree
    ct.nodes.clear()

    rl_beauty = ct.nodes.new("CompositorNodeRLayers")
    rl_beauty.layer = "char_beauty"
    rl_beauty.location = (-400, 260)

    rl_matte = ct.nodes.new("CompositorNodeRLayers")
    rl_matte.layer = "char_matte"
    rl_matte.location = (-400, -40)

    rl_shadow = ct.nodes.new("CompositorNodeRLayers")
    rl_shadow.layer = "char_shadow"
    rl_shadow.location = (-400, -340)

    comp_out = ct.nodes.new("CompositorNodeComposite")
    comp_out.location = (260, 260)
    ct.links.new(rl_beauty.outputs["Image"], comp_out.inputs["Image"])

    file_out = ct.nodes.new("CompositorNodeOutputFile")
    file_out.label = "Echoes1928_EXR_Passes"
    file_out.location = (260, -80)
    file_out.base_path = f"//renders/{char_id}/"
    file_out.format.file_format = "OPEN_EXR_MULTILAYER"
    file_out.format.color_depth = "16"
    file_out.file_slots.clear()
    slot_beauty = file_out.file_slots.new("char_beauty")
    slot_shadow = file_out.file_slots.new("char_shadow")
    slot_crypto = file_out.file_slots.new("char_matte_crypto")

    ct.links.new(rl_beauty.outputs["Image"], file_out.inputs[0])
    ct.links.new(rl_shadow.outputs["Image"], file_out.inputs[1])
    crypto_sock = rl_matte.outputs.get("CryptoObject00") or rl_matte.outputs["Image"]
    ct.links.new(crypto_sock, file_out.inputs[2])
    _ = (slot_beauty, slot_shadow, slot_crypto)


def _normalize_rigged_character(target_height: float, extra_rot_z_deg: float):
    import bpy  # type: ignore[import-not-found]
    from mathutils import Vector  # type: ignore[import-not-found]

    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    armatures = [o for o in bpy.context.scene.objects if o.type == "ARMATURE"]
    roots = [o for o in bpy.context.scene.objects if o.parent is None and o.type in {"ARMATURE", "MESH", "EMPTY"}]
    if not meshes:
        raise RuntimeError("No meshes found after FBX/GLB import.")

    # Compute evaluated world bounds
    world_pts = []
    for obj in meshes:
        eval_obj = obj.evaluated_get(depsgraph)
        me = eval_obj.to_mesh()
        try:
            mat = eval_obj.matrix_world
            for v in me.vertices:
                world_pts.append(mat @ v.co)
        finally:
            eval_obj.to_mesh_clear()

    min_x = min(p.x for p in world_pts)
    max_x = max(p.x for p in world_pts)
    min_y = min(p.y for p in world_pts)
    max_y = max(p.y for p in world_pts)
    min_z = min(p.z for p in world_pts)
    max_z = max(p.z for p in world_pts)

    cur_h = max(max_z - min_z, 1e-4)
    scale_factor = target_height / cur_h
    cx = 0.5 * (min_x + max_x)
    cy = 0.5 * (min_y + max_y)

    # Create a clean top-level character rig root so we never distort Mixamo rest pose transforms
    root_empty = bpy.data.objects.new(name="RIG_ROOT", object_data=None)
    root_empty.empty_display_type = "PLAIN_AXES"
    root_empty.empty_display_size = 0.25
    bpy.context.scene.collection.objects.link(root_empty)

    for r in roots:
        r.parent = root_empty
        r.matrix_parent_inverse = root_empty.matrix_world.inverted()

    # Center, ground, scale, and orient via root_empty
    root_empty.scale = (scale_factor, scale_factor, scale_factor)
    root_empty.location = (-cx * scale_factor, -cy * scale_factor, -min_z * scale_factor)

    # Tripo Mixamo FBX imports facing +Y in Blender; rotate 180 deg around Z to face standard -Y camera
    # (or -90 deg if an external asset arrived facing +X with depth_y > width_x)
    width_x = max_x - min_x
    depth_y = max_y - min_y
    auto_rot_z = -90.0 if depth_y > width_x * 1.15 else 180.0
    total_rot_z = auto_rot_z + extra_rot_z_deg
    if abs(total_rot_z) > 1e-3:
        root_empty.rotation_euler.z = math.radians(total_rot_z)
        bpy.context.view_layer.update()
        # Re-ground X/Y center after rotation
        depsgraph = bpy.context.evaluated_depsgraph_get()
        pts2 = []
        for obj in meshes:
            eval_obj = obj.evaluated_get(depsgraph)
            me = eval_obj.to_mesh()
            try:
                mat = eval_obj.matrix_world
                for v in me.vertices:
                    pts2.append(mat @ v.co)
            finally:
                eval_obj.to_mesh_clear()
        cx2 = 0.5 * (min(p.x for p in pts2) + max(p.x for p in pts2))
        cy2 = 0.5 * (min(p.y for p in pts2) + max(p.y for p in pts2))
        min_z2 = min(p.z for p in pts2)
        root_empty.location.x -= cx2
        root_empty.location.y -= cy2
        root_empty.location.z -= min_z2

    bpy.context.view_layer.update()
    return root_empty, armatures, meshes


def build_character_lookdev(args: argparse.Namespace) -> None:
    import bpy  # type: ignore[import-not-found]
    from mathutils import Vector  # type: ignore[import-not-found]

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    palette_cfg = PALETTE_PRESETS[args.palette]

    in_path = Path(args.input).resolve()
    if in_path.suffix.lower() == ".fbx":
        bpy.ops.import_scene.fbx(
            filepath=str(in_path),
            automatic_bone_orientation=True,
            use_anim=False,
        )
    else:
        bpy.ops.import_scene.gltf(filepath=str(in_path))

    root_empty, armatures, meshes = _normalize_rigged_character(args.height, args.rotate_z_deg)
    root_empty.name = f"RIG_ROOT_{args.character_id}"

    # Organize collections
    char_col = bpy.data.collections.new(f"CHAR_{args.character_id}")
    shadow_col = bpy.data.collections.new("SET_SHADOW_CATCHER")
    lights_col = bpy.data.collections.new(f"LIGHTS_{args.palette}")
    cams_col = bpy.data.collections.new("CAMERAS")
    for c in (char_col, shadow_col, lights_col, cams_col):
        scene.collection.children.link(c)

    for obj in [root_empty, *armatures, *meshes]:
        _link_only_to_collection(obj, char_col)

    # Set smooth shading & autosmooth-friendly normals on character meshes
    for m in meshes:
        for poly in m.data.polygons:
            poly.use_smooth = True

    # Upgrade PBR materials to Cycles AgX + add presets
    _upgrade_character_materials(meshes, palette_cfg, args.cloth_type)
    _add_lipsync_shape_keys(meshes)

    # Shadow Catcher floor plane (for char_shadow pass)
    bpy.ops.mesh.primitive_plane_add(size=6.0, location=(0.0, 0.0, 0.0))
    floor = bpy.context.active_object
    floor.name = "ShadowCatcher_Floor"
    floor.is_shadow_catcher = True
    _link_only_to_collection(floor, shadow_col)

    # 3-Point Cinema Lighting Rig (facing character along -Y)
    h = args.height
    _setup_world(scene, palette_cfg["world_color"])
    _create_area_light(
        "KEY_Main",
        location=(1.85, -2.15, h * 1.25),
        target=(0.0, 0.0, h * 0.62),
        energy=palette_cfg["key_energy"],
        color=palette_cfg["key_color"],
        size=1.15,
        col=lights_col,
    )
    _create_area_light(
        "FILL_Soft",
        location=(-2.25, -1.65, h * 0.85),
        target=(0.0, 0.0, h * 0.55),
        energy=palette_cfg["fill_energy"],
        color=palette_cfg["fill_color"],
        size=1.8,
        col=lights_col,
    )
    _create_area_light(
        "RIM_Edge",
        location=(-1.15, 2.05, h * 1.28),
        target=(0.0, 0.0, h * 0.72),
        energy=palette_cfg["rim_energy"],
        color=palette_cfg["rim_color"],
        size=0.9,
        col=lights_col,
    )

    # Hero 50mm Camera (full body) + Close-up 85mm Camera (f/2.8 DoF)
    cam_hero_data = bpy.data.cameras.new("CAM_Hero_50mm")
    cam_hero_data.lens = 50.0
    cam_hero_data.sensor_width = 36.0
    cam_hero = bpy.data.objects.new("CAM_Hero_50mm", cam_hero_data)
    cam_hero.location = (0.0, -3.55, h * 0.54)
    _point_at(cam_hero, (0.0, 0.0, h * 0.52))
    cams_col.objects.link(cam_hero)

    cam_cu_data = bpy.data.cameras.new("CAM_CloseUp_85mm")
    cam_cu_data.lens = 85.0
    cam_cu_data.sensor_width = 36.0
    cam_cu_data.dof.use_dof = True
    cam_cu_data.dof.focus_distance = 1.45
    cam_cu_data.dof.aperture_fstop = 2.8
    cam_cu = bpy.data.objects.new("CAM_CloseUp_85mm", cam_cu_data)
    cam_cu.location = (0.12, -1.45, h * 0.88)
    _point_at(cam_cu, (0.0, 0.0, h * 0.86))
    cams_col.objects.link(cam_cu)

    scene.camera = cam_hero

    # Cycles + AgX + 3 View Layers + Multilayer EXR Compositor
    _configure_cycles_agx(scene, samples=128, res_x=1920, res_y=1080)
    _setup_view_layers_and_compositor(scene, char_col, shadow_col, args.character_id)

    # Pack all textures so the .blend is 100% portable to Atlas
    try:
        bpy.ops.file.pack_all()
    except Exception:
        pass

    out_blend = Path(args.out_blend).resolve()
    out_blend.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(out_blend))

    if args.out_usd:
        out_usd = Path(args.out_usd).resolve()
        out_usd.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.wm.usd_export(
            filepath=str(out_usd),
            export_materials=True,
            export_uvmaps=True,
            export_normals=True,
            generate_preview_surface=True,
        )

    # Optional quick Cycles AgX portrait/full-body preview PNG
    if args.render_preview:
        prev_path = Path(args.render_preview).resolve()
        prev_path.parent.mkdir(parents=True, exist_ok=True)
        # Render on a dark studio backdrop (non-transparent) for easy visual review
        scene.render.film_transparent = False
        scene.render.use_single_layer = True
        scene.cycles.use_denoising = False
        scene.render.image_settings.file_format = "PNG"
        scene.render.image_settings.color_depth = "8"
        scene.render.resolution_x = int(args.preview_res * 0.72)
        scene.render.resolution_y = args.preview_res
        scene.cycles.samples = args.preview_samples
        scene.render.filepath = str(prev_path)
        bpy.context.window.view_layer = scene.view_layers["char_beauty"]
        # Disable file output node during single-PNG preview render
        for node in scene.node_tree.nodes:
            if node.type == "OUTPUT_FILE":
                node.mute = True
        bpy.ops.render.render(write_still=True)

    print(
        f"FILM_PREP_OK id={args.character_id} height={args.height}m "
        f"armatures={len(armatures)} meshes={len(meshes)} blend={out_blend}"
    )


def build_scene01_staging(args: argparse.Namespace) -> None:
    """Assemble Scene 1 (`m01_sh_010` — hypno_study_present) with Dr. Crane + Julian Vance."""
    import bpy  # type: ignore[import-not-found]

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    palette_cfg = PALETTE_PRESETS["hypno_study_present"]
    _configure_cycles_agx(scene, samples=128, res_x=1920, res_y=1080)
    _setup_world(scene, palette_cfg["world_color"])

    chars_col = bpy.data.collections.new("CHARS_m01_sh_010")
    set_col = bpy.data.collections.new("SET_hypno_study_proxy")
    lights_col = bpy.data.collections.new("LIGHTS_hypno_study_present")
    cams_col = bpy.data.collections.new("CAMERAS_m01_sh_010")
    for c in (chars_col, set_col, lights_col, cams_col):
        scene.collection.children.link(c)

    def _append_char_collection(blend_path: str, col_name: str, loc, rot_z_deg: float):
        with bpy.data.libraries.load(blend_path, link=False) as (data_from, data_to):
            data_to.collections = [c for c in data_from.collections if c == col_name]
        for col in data_to.collections:
            if col is not None:
                chars_col.children.link(col)
                for obj in col.objects:
                    if obj.parent is None:
                        obj.location = loc
                        obj.rotation_euler.z += math.radians(rot_z_deg)

    _append_char_collection(args.crane_blend, "CHAR_dr_arthur_crane", (-0.95, 0.55, 0.0), -25.0)
    _append_char_collection(args.julian_blend, "CHAR_julian_vance", (0.95, -0.35, 0.0), 150.0)

    # Proxy Holdout / Shadow Catcher Floor + Mahogany Desk + Leather Armchair volumes
    bpy.ops.mesh.primitive_plane_add(size=10.0, location=(0.0, 0.0, 0.0))
    floor = bpy.context.active_object
    floor.name = "Floor_ShadowCatcher"
    floor.is_shadow_catcher = True
    _link_only_to_collection(floor, set_col)

    def _proxy_prop(name: str, dims, loc, rot_z_deg: float, color):
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=loc)
        obj = bpy.context.active_object
        obj.name = name
        obj.scale = dims
        obj.rotation_euler.z = math.radians(rot_z_deg)
        mat = bpy.data.materials.new(name=f"MAT_{name}")
        mat.use_nodes = True
        bsdf = mat.node_tree.nodes["Principled BSDF"]
        bsdf.inputs["Base Color"].default_value = (*color, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.55
        obj.data.materials.append(mat)
        _link_only_to_collection(obj, set_col)
        return obj

    # Mahogany consultation desk in front of Dr. Crane
    _proxy_prop("PROXY_Mahogany_Desk", (1.55, 0.72, 0.76), (-0.70, -0.05, 0.38), -25.0, (0.14, 0.06, 0.04))
    # Reclining leather armchair behind Julian Vance
    _proxy_prop("PROXY_Leather_Armchair", (0.85, 0.90, 0.92), (1.15, -0.65, 0.46), 150.0, (0.11, 0.05, 0.03))

    # Study Noir Lighting
    _create_area_light("KEY_DeskLamp_Warm", (-0.15, -0.85, 1.85), (-0.4, 0.2, 1.1), 240.0, (1.0, 0.80, 0.56), 0.75, lights_col)
    _create_area_light("FILL_Window_Emerald", (2.6, 1.8, 2.2), (0.0, 0.0, 1.1), 95.0, (0.52, 0.74, 0.68), 2.1, lights_col)
    _create_area_light("RIM_Study_Back", (-1.8, 2.4, 2.3), (0.0, 0.1, 1.25), 220.0, (1.0, 0.88, 0.70), 1.1, lights_col)

    # Cameras: Master 35mm + Crane OTS 85mm + Julian OTS 85mm
    def _make_cam(name: str, lens: float, loc, target, fstop: float = 2.8):
        cdata = bpy.data.cameras.new(name)
        cdata.lens = lens
        cdata.dof.use_dof = True
        cdata.dof.aperture_fstop = fstop
        from mathutils import Vector  # type: ignore[import-not-found]
        cdata.dof.focus_distance = (Vector(target) - Vector(loc)).length
        cam = bpy.data.objects.new(name, cdata)
        cam.location = loc
        _point_at(cam, target)
        cams_col.objects.link(cam)
        return cam

    cam_master = _make_cam("CAM_m01_sh_010_Master_35mm", 35.0, (0.25, -3.55, 1.42), (0.0, 0.15, 1.15), fstop=4.0)
    _make_cam("CAM_m01_sh_010_Crane_85mm", 85.0, (0.55, -1.55, 1.52), (-0.95, 0.55, 1.54), fstop=2.8)
    _make_cam("CAM_m01_sh_010_Julian_85mm", 85.0, (-0.55, 1.35, 1.50), (0.95, -0.35, 1.52), fstop=2.8)
    scene.camera = cam_master

    _setup_view_layers_and_compositor(scene, chars_col, set_col, "m01_sh_010")
    try:
        bpy.ops.file.pack_all()
    except Exception:
        pass

    out_blend = Path(args.out_blend).resolve()
    out_blend.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(out_blend))

    if args.render_preview:
        prev_path = Path(args.render_preview).resolve()
        prev_path.parent.mkdir(parents=True, exist_ok=True)
        scene.render.film_transparent = False
        scene.render.use_single_layer = True
        scene.cycles.use_denoising = False
        scene.render.image_settings.file_format = "PNG"
        scene.render.image_settings.color_depth = "8"
        scene.render.resolution_x = 1280
        scene.render.resolution_y = 720
        scene.cycles.samples = args.preview_samples
        scene.render.filepath = str(prev_path)
        bpy.context.window.view_layer = scene.view_layers["char_beauty"]
        # Re-include proxy set so preview shows desk & armchair framing
        for child in scene.view_layers["char_beauty"].layer_collection.children:
            child.exclude = False
        for node in scene.node_tree.nodes:
            if node.type == "OUTPUT_FILE":
                node.mute = True
        bpy.ops.render.render(write_still=True)

    print(f"SCENE01_STAGING_OK blend={out_blend}")


def main() -> None:
    args = parse_args()
    if args.mode == "scene01":
        build_scene01_staging(args)
    else:
        build_character_lookdev(args)


if __name__ == "__main__":
    main()
