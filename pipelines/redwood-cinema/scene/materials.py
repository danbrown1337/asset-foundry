"""100% Procedural PBR materials for Cycles photorealism (zero external image textures)."""

import bpy


def _new_material(name: str):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (600, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (260, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat, nt, bsdf, out


def create_redwood_bark_material() -> bpy.types.Material:
    """Deeply furrowed, fibrous reddish-brown coastal redwood bark with damp mossy roots."""
    mat, nt, bsdf, _ = _new_material("Mat_RedwoodBark")

    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    obj_info = nt.nodes.new("ShaderNodeObjectInfo")

    # Stretch coordinates vertically for crisp fibrous coastal redwood bark ridges & fissures
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (7.2, 7.2, 0.42)
    nt.links.new(tex_coord.outputs["Object"], mapping.inputs["Vector"])

    # Primary deep furrows
    noise_big = nt.nodes.new("ShaderNodeTexNoise")
    noise_big.inputs["Scale"].default_value = 3.8
    noise_big.inputs["Detail"].default_value = 12.0
    noise_big.inputs["Roughness"].default_value = 0.72
    noise_big.inputs["Distortion"].default_value = 0.35
    nt.links.new(mapping.outputs["Vector"], noise_big.inputs["Vector"])

    # Fine fibrous bark grain
    noise_fine = nt.nodes.new("ShaderNodeTexNoise")
    noise_fine.inputs["Scale"].default_value = 28.0
    noise_fine.inputs["Detail"].default_value = 10.0
    noise_fine.inputs["Roughness"].default_value = 0.75
    nt.links.new(mapping.outputs["Vector"], noise_fine.inputs["Vector"])

    # Blend furrow macro + micro grain
    mix_h = nt.nodes.new("ShaderNodeMix")
    mix_h.data_type = "FLOAT"
    mix_h.inputs["Factor"].default_value = 0.32
    nt.links.new(noise_big.outputs["Fac"], mix_h.inputs["A"])
    nt.links.new(noise_fine.outputs["Fac"], mix_h.inputs["B"])

    # Bark color ramp: deep dark espresso crevices -> rich cinnamon redwood ridges
    ramp_bark = nt.nodes.new("ShaderNodeValToRGB")
    elems = ramp_bark.color_ramp.elements
    elems[0].position = 0.25
    elems[0].color = (0.022, 0.011, 0.007, 1.0)
    elems[1].position = 0.76
    elems[1].color = (0.165, 0.072, 0.036, 1.0)
    mid = ramp_bark.color_ramp.elements.new(0.52)
    mid.color = (0.095, 0.042, 0.022, 1.0)
    nt.links.new(mix_h.outputs["Result"], ramp_bark.inputs["Fac"])

    # Per-tree slight warm/cool hue variation from Object Info Random
    hue_var = nt.nodes.new("ShaderNodeHueSaturation")
    hue_var.inputs["Saturation"].default_value = 1.05
    nt.links.new(ramp_bark.outputs["Color"], hue_var.inputs["Color"])
    map_val = nt.nodes.new("ShaderNodeMapRange")
    map_val.inputs["To Min"].default_value = 0.78
    map_val.inputs["To Max"].default_value = 1.24
    nt.links.new(obj_info.outputs["Random"], map_val.inputs["Value"])
    nt.links.new(map_val.outputs["Result"], hue_var.inputs["Value"])

    # Moss climbing the lower 2.5m of each trunk (Object Z coordinate)
    sep_xyz = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tex_coord.outputs["Object"], sep_xyz.inputs["Vector"])

    moss_height = nt.nodes.new("ShaderNodeMapRange")
    moss_height.inputs["From Min"].default_value = 0.2
    moss_height.inputs["From Max"].default_value = 3.2
    moss_height.inputs["To Min"].default_value = 1.0
    moss_height.inputs["To Max"].default_value = 0.0
    moss_height.clamp = True
    nt.links.new(sep_xyz.outputs["Z"], moss_height.inputs["Value"])

    moss_noise = nt.nodes.new("ShaderNodeTexNoise")
    moss_noise.inputs["Scale"].default_value = 2.4
    moss_noise.inputs["Detail"].default_value = 6.0
    nt.links.new(tex_coord.outputs["Object"], moss_noise.inputs["Vector"])

    moss_mult = nt.nodes.new("ShaderNodeMath")
    moss_mult.operation = "MULTIPLY"
    nt.links.new(moss_height.outputs["Result"], moss_mult.inputs[0])
    nt.links.new(moss_noise.outputs["Fac"], moss_mult.inputs[1])

    moss_ramp = nt.nodes.new("ShaderNodeValToRGB")
    moss_ramp.color_ramp.elements[0].position = 0.30
    moss_ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    moss_ramp.color_ramp.elements[1].position = 0.58
    moss_ramp.color_ramp.elements[1].color = (0.78, 0.78, 0.78, 1.0)
    nt.links.new(moss_mult.outputs["Value"], moss_ramp.inputs["Fac"])

    mix_moss = nt.nodes.new("ShaderNodeMix")
    mix_moss.data_type = "RGBA"
    mix_moss.inputs["B"].default_value = (0.036, 0.075, 0.018, 1.0)
    nt.links.new(moss_ramp.outputs["Color"], mix_moss.inputs["Factor"])
    nt.links.new(hue_var.outputs["Color"], mix_moss.inputs["A"])
    nt.links.new(mix_moss.outputs["Result"], bsdf.inputs["Base Color"])

    # Roughness (matte fibrous bark, slightly damper in crevices)
    rough_map = nt.nodes.new("ShaderNodeMapRange")
    rough_map.inputs["From Min"].default_value = 0.2
    rough_map.inputs["From Max"].default_value = 0.8
    rough_map.inputs["To Min"].default_value = 0.78
    rough_map.inputs["To Max"].default_value = 0.96
    nt.links.new(mix_h.outputs["Result"], rough_map.inputs["Value"])
    nt.links.new(rough_map.outputs["Result"], bsdf.inputs["Roughness"])

    # Strong multi-scale bump for crisp raking sunlight across vertical fissures
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.88
    bump.inputs["Distance"].default_value = 0.14
    nt.links.new(mix_h.outputs["Result"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    return mat


def create_forest_floor_material() -> bpy.types.Material:
    """Damp forest floor blending worn trail earth, redwood needle duff, and velvety green moss."""
    mat, nt, bsdf, _ = _new_material("Mat_ForestFloor")

    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    # Vertex color attribute "TrailMask" (1.0 on trail center, 0.0 off-trail)
    attr_trail = nt.nodes.new("ShaderNodeAttribute")
    attr_trail.attribute_name = "TrailMask"

    noise_macro = nt.nodes.new("ShaderNodeTexNoise")
    noise_macro.inputs["Scale"].default_value = 0.38
    noise_macro.inputs["Detail"].default_value = 8.0
    noise_macro.inputs["Roughness"].default_value = 0.65
    nt.links.new(tex_coord.outputs["Object"], noise_macro.inputs["Vector"])

    noise_micro = nt.nodes.new("ShaderNodeTexNoise")
    noise_micro.inputs["Scale"].default_value = 6.5
    noise_micro.inputs["Detail"].default_value = 10.0
    noise_micro.inputs["Roughness"].default_value = 0.72
    nt.links.new(tex_coord.outputs["Object"], noise_micro.inputs["Vector"])

    # Off-trail: rich dark forest moss + redwood needle litter
    ramp_woodland = nt.nodes.new("ShaderNodeValToRGB")
    e = ramp_woodland.color_ramp.elements
    e[0].position = 0.30
    e[0].color = (0.022, 0.048, 0.012, 1.0)  # Deep damp moss
    e[1].position = 0.72
    e[1].color = (0.075, 0.042, 0.018, 1.0)  # Fallen redwood needles / duff
    m = ramp_woodland.color_ramp.elements.new(0.52)
    m.color = (0.045, 0.062, 0.020, 1.0)
    nt.links.new(noise_macro.outputs["Fac"], ramp_woodland.inputs["Fac"])

    # On-trail: damp compacted earthy soil with tiny pebbles/twigs
    ramp_dirt = nt.nodes.new("ShaderNodeValToRGB")
    de = ramp_dirt.color_ramp.elements
    de[0].position = 0.25
    de[0].color = (0.055, 0.034, 0.019, 1.0)
    de[1].position = 0.78
    de[1].color = (0.145, 0.095, 0.052, 1.0)
    nt.links.new(noise_micro.outputs["Fac"], ramp_dirt.inputs["Fac"])

    # Break up trail edges organically with noise
    edge_add = nt.nodes.new("ShaderNodeMath")
    edge_add.operation = "MULTIPLY_ADD"
    edge_add.inputs[1].default_value = 0.32
    nt.links.new(noise_macro.outputs["Fac"], edge_add.inputs[0])
    nt.links.new(attr_trail.outputs["Fac"], edge_add.inputs[2])

    trail_ramp = nt.nodes.new("ShaderNodeValToRGB")
    trail_ramp.color_ramp.elements[0].position = 0.42
    trail_ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    trail_ramp.color_ramp.elements[1].position = 0.76
    trail_ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
    nt.links.new(edge_add.outputs["Value"], trail_ramp.inputs["Fac"])

    mix_col = nt.nodes.new("ShaderNodeMix")
    mix_col.data_type = "RGBA"
    nt.links.new(trail_ramp.outputs["Color"], mix_col.inputs["Factor"])
    nt.links.new(ramp_woodland.outputs["Color"], mix_col.inputs["A"])
    nt.links.new(ramp_dirt.outputs["Color"], mix_col.inputs["B"])
    nt.links.new(mix_col.outputs["Result"], bsdf.inputs["Base Color"])

    # Slightly damp sheen on compacted trail dirt, rougher on moss
    rough_map = nt.nodes.new("ShaderNodeMapRange")
    rough_map.inputs["From Min"].default_value = 0.0
    rough_map.inputs["From Max"].default_value = 1.0
    rough_map.inputs["To Min"].default_value = 0.72
    rough_map.inputs["To Max"].default_value = 0.94
    nt.links.new(noise_micro.outputs["Fac"], rough_map.inputs["Value"])
    nt.links.new(rough_map.outputs["Result"], bsdf.inputs["Roughness"])

    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.55
    bump.inputs["Distance"].default_value = 0.06
    nt.links.new(noise_micro.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    return mat


def create_foliage_material(name: str, dark_rgb: tuple, light_rgb: tuple, sss_weight: float = 0.35) -> bpy.types.Material:
    """Translucent organic conifer needle / sword-fern shader with backlit subsurface scattering."""
    mat, nt, bsdf, _ = _new_material(name)

    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    obj_info = nt.nodes.new("ShaderNodeObjectInfo")

    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 4.5
    noise.inputs["Detail"].default_value = 6.0
    nt.links.new(tex_coord.outputs["Object"], noise.inputs["Vector"])

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.25
    ramp.color_ramp.elements[0].color = (*dark_rgb, 1.0)
    ramp.color_ramp.elements[1].position = 0.78
    ramp.color_ramp.elements[1].color = (*light_rgb, 1.0)
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])

    hue_var = nt.nodes.new("ShaderNodeHueSaturation")
    nt.links.new(ramp.outputs["Color"], hue_var.inputs["Color"])
    val_rng = nt.nodes.new("ShaderNodeMapRange")
    val_rng.inputs["To Min"].default_value = 0.75
    val_rng.inputs["To Max"].default_value = 1.28
    nt.links.new(obj_info.outputs["Random"], val_rng.inputs["Value"])
    nt.links.new(val_rng.outputs["Result"], hue_var.inputs["Value"])

    nt.links.new(hue_var.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.42
    bsdf.inputs["Specular IOR Level"].default_value = 0.45
    if "Subsurface Weight" in bsdf.inputs:
        bsdf.inputs["Subsurface Weight"].default_value = sss_weight
    if "Subsurface Scale" in bsdf.inputs:
        bsdf.inputs["Subsurface Scale"].default_value = 0.04

    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.25
    bump.inputs["Distance"].default_value = 0.015
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    return mat


def create_mossy_rock_material() -> bpy.types.Material:
    """Weathered granite boulder shader with green Pacific-Northwest moss cap on top faces."""
    mat, nt, bsdf, _ = _new_material("Mat_MossyRock")

    geom = nt.nodes.new("ShaderNodeNewGeometry")
    tex_coord = nt.nodes.new("ShaderNodeTexCoord")

    vor = nt.nodes.new("ShaderNodeTexVoronoi")
    vor.inputs["Scale"].default_value = 3.5
    nt.links.new(tex_coord.outputs["Object"], vor.inputs["Vector"])

    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 7.0
    noise.inputs["Detail"].default_value = 9.0
    noise.inputs["Roughness"].default_value = 0.7
    nt.links.new(tex_coord.outputs["Object"], noise.inputs["Vector"])

    rock_ramp = nt.nodes.new("ShaderNodeValToRGB")
    rock_ramp.color_ramp.elements[0].position = 0.25
    rock_ramp.color_ramp.elements[0].color = (0.045, 0.046, 0.048, 1.0)
    rock_ramp.color_ramp.elements[1].position = 0.78
    rock_ramp.color_ramp.elements[1].color = (0.14, 0.145, 0.135, 1.0)
    nt.links.new(noise.outputs["Fac"], rock_ramp.inputs["Fac"])

    # Upward-facing normal mask for moss
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geom.outputs["Normal"], sep.inputs["Vector"])
    moss_ramp = nt.nodes.new("ShaderNodeValToRGB")
    moss_ramp.color_ramp.elements[0].position = 0.55
    moss_ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    moss_ramp.color_ramp.elements[1].position = 0.82
    moss_ramp.color_ramp.elements[1].color = (0.85, 0.85, 0.85, 1.0)
    nt.links.new(sep.outputs["Z"], moss_ramp.inputs["Fac"])

    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.inputs["B"].default_value = (0.032, 0.072, 0.018, 1.0)
    nt.links.new(moss_ramp.outputs["Color"], mix.inputs["Factor"])
    nt.links.new(rock_ramp.outputs["Color"], mix.inputs["A"])
    nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.84

    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.65
    bump.inputs["Distance"].default_value = 0.05
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    return mat


def create_character_materials() -> dict[str, bpy.types.Material]:
    """Photorealistic PBR materials for the outdoor explorer 3D character."""
    mats = {}

    # 1. Realistic human skin with subtle warm subsurface scattering and micro-pore roughness
    m, nt, bsdf, _ = _new_material("Mat_CharSkin")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    n = nt.nodes.new("ShaderNodeTexNoise")
    n.inputs["Scale"].default_value = 45.0
    n.inputs["Detail"].default_value = 6.0
    nt.links.new(tc.outputs["Object"], n.inputs["Vector"])
    bsdf.inputs["Base Color"].default_value = (0.42, 0.25, 0.175, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.44
    if "Subsurface Weight" in bsdf.inputs:
        bsdf.inputs["Subsurface Weight"].default_value = 0.28
    if "Subsurface Scale" in bsdf.inputs:
        bsdf.inputs["Subsurface Scale"].default_value = 0.015
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.06
    bump.inputs["Distance"].default_value = 0.004
    nt.links.new(n.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    mats["skin"] = m

    # 2. Weathered waxed-canvas expedition jacket (warm rust/ochre pops naturally against deep green redwoods!)
    m, nt, bsdf, _ = _new_material("Mat_CharJacket")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    weave = nt.nodes.new("ShaderNodeTexNoise")
    weave.inputs["Scale"].default_value = 85.0
    weave.inputs["Detail"].default_value = 8.0
    nt.links.new(tc.outputs["Object"], weave.inputs["Vector"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.25
    ramp.color_ramp.elements[0].color = (0.28, 0.095, 0.032, 1.0)
    ramp.color_ramp.elements[1].position = 0.78
    ramp.color_ramp.elements[1].color = (0.44, 0.165, 0.055, 1.0)
    nt.links.new(weave.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.78
    if "Sheen Weight" in bsdf.inputs:
        bsdf.inputs["Sheen Weight"].default_value = 0.35
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.24
    bump.inputs["Distance"].default_value = 0.008
    nt.links.new(weave.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    mats["jacket"] = m

    # 3. Dark charcoal technical hiking trousers
    m, nt, bsdf, _ = _new_material("Mat_CharPants")
    bsdf.inputs["Base Color"].default_value = (0.042, 0.048, 0.055, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.85
    if "Sheen Weight" in bsdf.inputs:
        bsdf.inputs["Sheen Weight"].default_value = 0.25
    mats["pants"] = m

    # 4. Distressed dark brown leather hiking boots & pack straps
    m, nt, bsdf, _ = _new_material("Mat_CharLeather")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    n = nt.nodes.new("ShaderNodeTexNoise")
    n.inputs["Scale"].default_value = 28.0
    n.inputs["Detail"].default_value = 7.0
    nt.links.new(tc.outputs["Object"], n.inputs["Vector"])
    bsdf.inputs["Base Color"].default_value = (0.068, 0.035, 0.018, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.52
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.18
    bump.inputs["Distance"].default_value = 0.006
    nt.links.new(n.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    mats["leather"] = m

    # 5. Olive canvas hiking backpack
    m, nt, bsdf, _ = _new_material("Mat_CharPack")
    bsdf.inputs["Base Color"].default_value = (0.085, 0.105, 0.062, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.82
    mats["pack"] = m

    # 6. Dark brown hair / beanie
    m, nt, bsdf, _ = _new_material("Mat_CharHair")
    bsdf.inputs["Base Color"].default_value = (0.035, 0.024, 0.016, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.58
    mats["hair"] = m

    # 7. Brushed brass buckles / hardware
    m, nt, bsdf, _ = _new_material("Mat_CharMetal")
    bsdf.inputs["Base Color"].default_value = (0.68, 0.52, 0.24, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.92
    bsdf.inputs["Roughness"].default_value = 0.28
    mats["metal"] = m

    return mats


def create_water_material() -> bpy.types.Material:
    """Clear dark reflective forest creek water with procedural gentle current ripples."""
    mat, nt, bsdf, _ = _new_material("Mat_CreekWater")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (0.85, 2.6, 1.0)
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])

    n = nt.nodes.new("ShaderNodeTexNoise")
    n.inputs["Scale"].default_value = 1.6
    n.inputs["Detail"].default_value = 6.0
    n.inputs["Roughness"].default_value = 0.55
    nt.links.new(mp.outputs["Vector"], n.inputs["Vector"])

    bsdf.inputs["Base Color"].default_value = (0.015, 0.032, 0.028, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.045
    bsdf.inputs["IOR"].default_value = 1.333
    bsdf.inputs["Specular IOR Level"].default_value = 0.65

    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.10
    bump.inputs["Distance"].default_value = 0.02
    nt.links.new(n.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def create_architecture_materials(total_frames: int = 720) -> dict[str, bpy.types.Material]:
    """100% procedural PBR materials for Pacific-Northwest timber-frame forest buildings."""
    mats = {}

    # 1. Warm Oiled Cedar / Redwood Timber Siding & Exposed Beams
    m, nt, bsdf, _ = _new_material("Mat_CedarTimber")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (1.2, 8.5, 1.8)
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    grain = nt.nodes.new("ShaderNodeTexNoise")
    grain.inputs["Scale"].default_value = 3.2
    grain.inputs["Detail"].default_value = 9.0
    grain.inputs["Distortion"].default_value = 0.35
    nt.links.new(mp.outputs["Vector"], grain.inputs["Vector"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.22
    ramp.color_ramp.elements[0].color = (0.095, 0.044, 0.018, 1.0)
    ramp.color_ramp.elements[1].position = 0.78
    ramp.color_ramp.elements[1].color = (0.28, 0.135, 0.052, 1.0)
    nt.links.new(grain.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.62
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.32
    bump.inputs["Distance"].default_value = 0.025
    nt.links.new(grain.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    mats["cedar"] = m

    # 2. Weathered Silver-Brown Timber (Barn, Footbridge Deck, Watchtower Stilts)
    m, nt, bsdf, _ = _new_material("Mat_WeatheredTimber")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (1.5, 9.0, 2.0)
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    grain = nt.nodes.new("ShaderNodeTexNoise")
    grain.inputs["Scale"].default_value = 4.0
    grain.inputs["Detail"].default_value = 9.0
    nt.links.new(mp.outputs["Vector"], grain.inputs["Vector"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.25
    ramp.color_ramp.elements[0].color = (0.048, 0.036, 0.026, 1.0)
    ramp.color_ramp.elements[1].position = 0.78
    ramp.color_ramp.elements[1].color = (0.145, 0.112, 0.082, 1.0)
    nt.links.new(grain.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.84
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.42
    bump.inputs["Distance"].default_value = 0.03
    nt.links.new(grain.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    mats["weathered_wood"] = m

    # 3. Dark Charcoal Cedar Shingle Roof
    m, nt, bsdf, _ = _new_material("Mat_CedarShingles")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    brick = nt.nodes.new("ShaderNodeTexBrick")
    brick.inputs["Scale"].default_value = 6.5
    brick.inputs["Mortar Size"].default_value = 0.025
    brick.inputs["Color1"].default_value = (0.035, 0.030, 0.026, 1.0)
    brick.inputs["Color2"].default_value = (0.068, 0.056, 0.045, 1.0)
    brick.inputs["Mortar"].default_value = (0.012, 0.010, 0.008, 1.0)
    nt.links.new(tc.outputs["Object"], brick.inputs["Vector"])
    nt.links.new(brick.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.82
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.55
    bump.inputs["Distance"].default_value = 0.035
    nt.links.new(brick.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    mats["shingles"] = m

    # 4. Dark Standing-Seam Weathered Metal Roof (Barn & Lookout Tower Cab)
    m, nt, bsdf, _ = _new_material("Mat_MetalRoof")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.wave_type = "BANDS"
    wave.bands_direction = "X"
    wave.inputs["Scale"].default_value = 14.0
    nt.links.new(tc.outputs["Object"], wave.inputs["Vector"])
    bsdf.inputs["Base Color"].default_value = (0.055, 0.068, 0.064, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.72
    bsdf.inputs["Roughness"].default_value = 0.42
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.30
    bump.inputs["Distance"].default_value = 0.02
    nt.links.new(wave.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    mats["metal_roof"] = m

    # 5. Stacked River-Stone Masonry (Lodge Foundation & Fireplace Chimney)
    m, nt, bsdf, _ = _new_material("Mat_RiverStone")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (1.6, 1.6, 2.8)
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    vor = nt.nodes.new("ShaderNodeTexVoronoi")
    vor.feature = "DISTANCE_TO_EDGE"
    vor.inputs["Scale"].default_value = 3.2
    nt.links.new(mp.outputs["Vector"], vor.inputs["Vector"])
    vor_col = nt.nodes.new("ShaderNodeTexVoronoi")
    vor_col.inputs["Scale"].default_value = 3.2
    nt.links.new(mp.outputs["Vector"], vor_col.inputs["Vector"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.15
    ramp.color_ramp.elements[0].color = (0.055, 0.052, 0.048, 1.0)
    ramp.color_ramp.elements[1].position = 0.85
    ramp.color_ramp.elements[1].color = (0.19, 0.175, 0.155, 1.0)
    nt.links.new(vor_col.outputs["Color"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.86
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.75
    bump.inputs["Distance"].default_value = 0.055
    nt.links.new(vor.outputs["Distance"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    mats["stone"] = m

    # 6. Warm Glowing Interior Window Glass (subtle golden reflection by day, cozy amber hearth glow at sunset/twilight!)
    m, nt, bsdf, _ = _new_material("Mat_WarmWindow")
    bsdf.inputs["Base Color"].default_value = (0.04, 0.035, 0.03, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.06
    bsdf.inputs["IOR"].default_value = 1.52
    if "Emission Color" in bsdf.inputs:
        bsdf.inputs["Emission Color"].default_value = (1.0, 0.56, 0.16, 1.0)
    if "Emission Strength" in bsdf.inputs:
        em = bsdf.inputs["Emission Strength"]
        em.default_value = 0.65
        em.keyframe_insert(data_path="default_value", frame=1)
        em.default_value = 2.6
        em.keyframe_insert(data_path="default_value", frame=int(total_frames * 0.72))
        em.default_value = 7.5
        em.keyframe_insert(data_path="default_value", frame=total_frames)
    mats["window"] = m

    # 7. Dark Architectural Iron / Window Mullions
    m, nt, bsdf, _ = _new_material("Mat_DarkIron")
    bsdf.inputs["Base Color"].default_value = (0.028, 0.030, 0.034, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.85
    bsdf.inputs["Roughness"].default_value = 0.38
    mats["iron"] = m

    return mats


def create_electric_wireframe_material() -> bpy.types.Material:
    """Glowing electric-blue procedural wireframe shader mimicking the Instagram reel's geometry breakdown."""
    mat = bpy.data.materials.new("Mat_ElectricWireframe")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    mix = nt.nodes.new("ShaderNodeMixShader")

    dark = nt.nodes.new("ShaderNodeBsdfDiffuse")
    dark.inputs["Color"].default_value = (0.004, 0.012, 0.032, 1.0)

    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (0.06, 0.56, 1.0, 1.0)
    em.inputs["Strength"].default_value = 2.8

    wf = nt.nodes.new("ShaderNodeWireframe")
    wf.use_pixel_size = True
    wf.inputs["Size"].default_value = 0.88

    nt.links.new(wf.outputs["Fac"], mix.inputs["Fac"])
    nt.links.new(dark.outputs["BSDF"], mix.inputs[1])
    nt.links.new(em.outputs["Emission"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    return mat

