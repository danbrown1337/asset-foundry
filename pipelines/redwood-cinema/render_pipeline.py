"""Main Blender Cycles 4K procedural cinema builder & resumable video render pipeline
for the 100-Acre Procedural Redwood Forest Estate.

Usage (executed inside Blender headless):
  blender --background --python render_pipeline.py -- --preset lookdev --frames 1,280,520,720
  blender --background --python render_pipeline.py -- --preset lookdev --wireframe --frames 1,280
  blender --background --python render_pipeline.py -- --preset 4k_master --full-video
  blender --background --python render_pipeline.py -- --preset 4k_master --with-character --full-video
"""

import argparse
import os
import subprocess
import sys
import time

# Ensure project root is importable inside Blender's bundled Python
PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)

import bpy

import config
from audio_synth import synthesize_forest_soundtrack
from scene.materials import (
    create_redwood_bark_material,
    create_forest_floor_material,
    create_foliage_material,
    create_mossy_rock_material,
    create_water_material,
    create_architecture_materials,
    create_electric_wireframe_material,
    create_character_materials,
)
from scene.terrain import build_terrain
from scene.buildings import build_estate_buildings
from scene.redwoods import build_redwood_forest
from scene.undergrowth import build_undergrowth
from scene.character import build_explorer_character
from scene.atmosphere import build_atmosphere
from scene.camera import build_cinema_camera


def parse_args() -> argparse.Namespace:
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = []

    p = argparse.ArgumentParser(description="Redwood Cinema 100-Acre procedural Cycles 4K render pipeline")
    p.add_argument("--preset", choices=list(config.PRESETS.keys()), default="lookdev")
    p.add_argument("--device", choices=["auto", "optix", "cuda", "cpu"], default="auto",
                   help="Compute device: auto prefers NVIDIA OptiX -> CUDA -> CPU")
    p.add_argument("--frames", type=str, default="", help="Comma-separated frames to render, e.g. 1,280,520,720")
    p.add_argument("--full-video", action="store_true", help="Render all frames and encode final MP4 with audio")
    p.add_argument("--wireframe", action="store_true", help="Render glowing electric-blue wireframe breakdown mode")
    p.add_argument("--with-character", action="store_true", help="Include optional rigged 3D outdoor explorer character")
    p.add_argument("--start-frame", type=int, default=1)
    p.add_argument("--end-frame", type=int, default=0, help="Override last frame (0 = preset full duration)")
    p.add_argument("--out-dir", type=str, default=os.path.join(PROJECT_DIR, "output"))
    p.add_argument("--save-blend", action="store_true", help="Save generated procedural scene as .blend")
    return p.parse_args(argv)


def reset_scene() -> bpy.types.Scene:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    return scene


def _configure_compute_device(scene: bpy.types.Scene, requested: str) -> str:
    """Auto-detect NVIDIA OptiX / CUDA GPUs (RTX 4070, 5080, RunPod A100/L4) or fall back to CPU."""
    scene.render.engine = "CYCLES"
    if requested == "cpu":
        scene.cycles.device = "CPU"
        return "CPU"

    prefs = bpy.context.preferences.addons.get("cycles")
    if prefs is None:
        scene.cycles.device = "CPU"
        return "CPU"

    cprefs = prefs.preferences
    backends = ["OPTIX", "CUDA"] if requested == "auto" else [requested.upper()]
    for backend in backends:
        try:
            cprefs.compute_device_type = backend
            cprefs.get_devices()
            gpu_devices = [d for d in cprefs.devices if d.type == backend]
            if gpu_devices:
                for d in cprefs.devices:
                    d.use = (d.type == backend)
                scene.cycles.device = "GPU"
                names = ", ".join(d.name for d in gpu_devices)
                print(f"[device] Enabled Cycles GPU ({backend}): {names}", flush=True)
                return f"GPU/{backend}"
        except Exception:
            continue

    scene.cycles.device = "CPU"
    print("[device] No OptiX/CUDA GPU detected -> using Cycles CPU", flush=True)
    return "CPU"


def configure_cycles(
    scene: bpy.types.Scene,
    preset: config.RenderPreset,
    device_arg: str = "auto",
    wireframe_mode: bool = False,
) -> bool:
    """Configure Cycles, compute device, OIDN or CPU albedo-preserving denoiser. Returns True if OIDN active."""
    active_dev = _configure_compute_device(scene, device_arg)
    scene.cycles.samples = min(12, preset.samples) if wireframe_mode else preset.samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.02 if active_dev.startswith("GPU") else 0.035

    # Enable OpenImageDenoise (or OptiX AI denoiser on RTX GPUs!) whenever compiled into Blender
    denoiser_items = [i.identifier for i in scene.cycles.bl_rna.properties["denoiser"].enum_items]
    has_native_denoiser = False
    if preset.use_denoising and not wireframe_mode:
        if "OPENIMAGEDENOISE" in denoiser_items:
            scene.cycles.use_denoising = True
            scene.cycles.denoiser = "OPENIMAGEDENOISE"
            if hasattr(scene.cycles, "denoising_input_passes"):
                scene.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
            has_native_denoiser = True
            print("[denoise] Using native OpenImageDenoise (RGB + Albedo + Normal)", flush=True)
        elif active_dev == "GPU/OPTIX" and "OPTIX" in denoiser_items:
            scene.cycles.use_denoising = True
            scene.cycles.denoiser = "OPTIX"
            has_native_denoiser = True
            print("[denoise] Using hardware NVIDIA OptiX Denoiser", flush=True)
        else:
            scene.cycles.use_denoising = False
            print("[denoise] Native OIDN absent in this build -> using albedo-preserving Compositor Bilateral Denoiser", flush=True)
    else:
        scene.cycles.use_denoising = False

    # Physically-based path tracing bounce & volume optimization
    if wireframe_mode:
        scene.cycles.max_bounces = 2
        scene.cycles.diffuse_bounces = 1
        scene.cycles.glossy_bounces = 1
        scene.cycles.transmission_bounces = 0
        scene.cycles.transparent_max_bounces = 2
        scene.cycles.volume_bounces = 0
    else:
        scene.cycles.max_bounces = preset.max_bounces
        scene.cycles.diffuse_bounces = min(3, preset.max_bounces)
        scene.cycles.glossy_bounces = min(2, preset.max_bounces)
        scene.cycles.transmission_bounces = 2
        scene.cycles.transparent_max_bounces = 4
        scene.cycles.volume_bounces = preset.volume_bounces if active_dev.startswith("GPU") else 0
        scene.cycles.volume_step_rate = preset.volume_step_rate
        scene.cycles.volume_max_steps = 96 if active_dev.startswith("GPU") else 64

    scene.cycles.sample_clamp_direct = 12.0
    scene.cycles.sample_clamp_indirect = 4.0

    # Resolution & frame rate
    scene.render.resolution_x = preset.width
    scene.render.resolution_y = preset.height
    scene.render.resolution_percentage = 100
    scene.render.fps = preset.fps
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"

    # Cinematic color management (AgX if available, else Filmic / Standard)
    views = [i.identifier for i in scene.view_settings.bl_rna.properties["view_transform"].enum_items]
    if "AgX" in views:
        scene.view_settings.view_transform = "AgX"
        try:
            scene.view_settings.look = "AgX - Medium High Contrast"
        except Exception:
            pass
    elif "Filmic" in views:
        scene.view_settings.view_transform = "Filmic"
        try:
            scene.view_settings.look = "Medium High Contrast"
        except Exception:
            pass
    scene.view_settings.exposure = 0.0 if wireframe_mode else 0.58

    # --- Compositor ---
    scene.use_nodes = True
    cnt = scene.node_tree
    cnt.nodes.clear()
    rl = cnt.nodes.new("CompositorNodeRLayers")
    comp_out = cnt.nodes.new("CompositorNodeComposite")

    if wireframe_mode:
        # Pixel-sharp glowing electric-blue wireframe + subtle neon optical bloom
        glare = cnt.nodes.new("CompositorNodeGlare")
        glare.glare_type = "FOG_GLOW"
        glare.quality = "HIGH"
        glare.threshold = 0.65
        glare.mix = -0.15
        glare.size = 7
        cnt.links.new(rl.outputs["Image"], glare.inputs["Image"])
        cnt.links.new(glare.outputs["Image"], comp_out.inputs["Image"])
    elif has_native_denoiser:
        # Pure native OIDN/OptiX image + subtle optical lens Fog Glow bloom
        glare = cnt.nodes.new("CompositorNodeGlare")
        glare.glare_type = "FOG_GLOW"
        glare.quality = "HIGH"
        glare.threshold = 1.05
        glare.mix = -0.30
        glare.size = 7
        cnt.links.new(rl.outputs["Image"], glare.inputs["Image"])
        cnt.links.new(glare.outputs["Image"], comp_out.inputs["Image"])
    else:
        vl = scene.view_layers[0]
        vl.use_pass_normal = True
        vl.use_pass_diffuse_direct = True
        vl.use_pass_diffuse_indirect = True
        vl.use_pass_diffuse_color = True
        vl.use_pass_glossy_direct = True
        vl.use_pass_glossy_indirect = True
        vl.use_pass_glossy_color = True
        vl.use_pass_emit = True
        vl.cycles.use_pass_volume_direct = True
        vl.use_pass_environment = True

        add_diff = cnt.nodes.new("CompositorNodeMixRGB"); add_diff.blend_type = "ADD"
        cnt.links.new(rl.outputs["DiffDir"], add_diff.inputs[1])
        cnt.links.new(rl.outputs["DiffInd"], add_diff.inputs[2])

        blur_diff = cnt.nodes.new("CompositorNodeBilateralblur")
        blur_diff.iterations = 3
        blur_diff.sigma_color = 0.28
        blur_diff.sigma_space = 3.2
        cnt.links.new(add_diff.outputs["Image"], blur_diff.inputs["Image"])
        cnt.links.new(rl.outputs["Normal"], blur_diff.inputs["Determinator"])

        mul_diff = cnt.nodes.new("CompositorNodeMixRGB"); mul_diff.blend_type = "MULTIPLY"
        cnt.links.new(blur_diff.outputs["Image"], mul_diff.inputs[1])
        cnt.links.new(rl.outputs["DiffCol"], mul_diff.inputs[2])

        add_gloss = cnt.nodes.new("CompositorNodeMixRGB"); add_gloss.blend_type = "ADD"
        cnt.links.new(rl.outputs["GlossDir"], add_gloss.inputs[1])
        cnt.links.new(rl.outputs["GlossInd"], add_gloss.inputs[2])

        blur_gloss = cnt.nodes.new("CompositorNodeBilateralblur")
        blur_gloss.iterations = 2
        blur_gloss.sigma_color = 0.30
        blur_gloss.sigma_space = 3.0
        cnt.links.new(add_gloss.outputs["Image"], blur_gloss.inputs["Image"])
        cnt.links.new(rl.outputs["Normal"], blur_gloss.inputs["Determinator"])

        mul_gloss = cnt.nodes.new("CompositorNodeMixRGB"); mul_gloss.blend_type = "MULTIPLY"
        cnt.links.new(blur_gloss.outputs["Image"], mul_gloss.inputs[1])
        cnt.links.new(rl.outputs["GlossCol"], mul_gloss.inputs[2])

        blur_vol = cnt.nodes.new("CompositorNodeBlur")
        blur_vol.filter_type = "GAUSS"
        blur_vol.size_x = 18
        blur_vol.size_y = 18
        cnt.links.new(rl.outputs["VolumeDir"], blur_vol.inputs["Image"])

        boost_vol = cnt.nodes.new("CompositorNodeMixRGB"); boost_vol.blend_type = "MULTIPLY"
        boost_vol.inputs[2].default_value = (1.15, 1.12, 1.08, 1.0)
        cnt.links.new(blur_vol.outputs["Image"], boost_vol.inputs[1])

        s1 = cnt.nodes.new("CompositorNodeMixRGB"); s1.blend_type = "ADD"
        cnt.links.new(mul_diff.outputs["Image"], s1.inputs[1])
        cnt.links.new(mul_gloss.outputs["Image"], s1.inputs[2])

        s2 = cnt.nodes.new("CompositorNodeMixRGB"); s2.blend_type = "ADD"
        cnt.links.new(s1.outputs["Image"], s2.inputs[1])
        cnt.links.new(rl.outputs["Env"], s2.inputs[2])

        s3 = cnt.nodes.new("CompositorNodeMixRGB"); s3.blend_type = "ADD"
        cnt.links.new(s2.outputs["Image"], s3.inputs[1])
        cnt.links.new(boost_vol.outputs["Image"], s3.inputs[2])

        s4 = cnt.nodes.new("CompositorNodeMixRGB"); s4.blend_type = "ADD"
        cnt.links.new(s3.outputs["Image"], s4.inputs[1])
        cnt.links.new(rl.outputs["Emit"], s4.inputs[2])

        glare = cnt.nodes.new("CompositorNodeGlare")
        glare.glare_type = "FOG_GLOW"
        glare.quality = "HIGH"
        glare.threshold = 0.92
        glare.mix = -0.25
        glare.size = 7
        cnt.links.new(s4.outputs["Image"], glare.inputs["Image"])
        cnt.links.new(glare.outputs["Image"], comp_out.inputs["Image"])

    return has_native_denoiser


def _apply_wireframe_override() -> None:
    """Replace all mesh materials across the 100-acre estate with glowing electric-blue wireframe shader."""
    wf_mat = create_electric_wireframe_material()
    for mesh in bpy.data.meshes:
        mesh.materials.clear()
        mesh.materials.append(wf_mat)
    # Remove scene lamps so glowing wireframe edges pop starkly against the obsidian studio void
    for obj in list(bpy.data.objects):
        if obj.type == "LIGHT":
            bpy.data.objects.remove(obj, do_unlink=True)


def build_entire_scene(
    scene: bpy.types.Scene,
    preset: config.RenderPreset,
    wireframe_mode: bool = False,
    with_character: bool = False,
) -> int:
    total_frames = int(round(preset.duration_sec * preset.fps))
    scene.frame_start = 1
    scene.frame_end = total_frames

    col = bpy.data.collections.new("RedwoodEstate100A_Scene")
    scene.collection.children.link(col)

    t0 = time.time()
    print("[scene] Creating 100% procedural PBR materials (forest, creek water & timber architecture)...", flush=True)
    bark_mat = create_redwood_bark_material()
    floor_mat = create_forest_floor_material()
    needle_mat = create_foliage_material("Mat_RedwoodNeedles", (0.010, 0.030, 0.010), (0.048, 0.105, 0.025), sss_weight=0.35)
    fern_mat = create_foliage_material("Mat_SwordFerns", (0.012, 0.048, 0.012), (0.068, 0.175, 0.032), sss_weight=0.45)
    rock_mat = create_mossy_rock_material()
    water_mat = create_water_material()
    arch_mats = create_architecture_materials(total_frames=total_frames)

    print(f"[scene] Generating {config.PLOT_ACRES:.0f}-acre ({config.PLOT_SIZE_M:.0f}m x {config.PLOT_SIZE_M:.0f}m) valley terrain, meandering creek, boulders & nurse logs...", flush=True)
    build_terrain(col, floor_mat, rock_mat, bark_mat, water_mat, seed=config.SEED, rock_count=config.ROCK_COUNT)

    print("[scene] Building procedural Redwood Lodge, Workshop Barn, Ridge Fire-Lookout Tower & Creek Footbridge...", flush=True)
    build_estate_buildings(col, arch_mats, total_frames=total_frames)

    print(f"[scene] Growing {config.TREE_COUNT} instanced coastal redwoods, firs & saplings across 100 acres...", flush=True)
    build_redwood_forest(col, bark_mat, needle_mat, seed=config.SEED, tree_count=config.TREE_COUNT)

    print(f"[scene] Populating {config.FERN_CLUSTERS} wind-animated 3D sword-fern clumps...", flush=True)
    build_undergrowth(col, fern_mat, seed=config.SEED, fern_clusters=config.FERN_CLUSTERS, total_frames=total_frames, fps=preset.fps)

    rig = None
    if with_character:
        print("[scene] Building optional rigged 3D outdoor explorer character (--with-character)...", flush=True)
        char_mats = create_character_materials()
        rig = build_explorer_character(col, char_mats, total_frames=total_frames, fps=preset.fps)

    print("[scene] Configuring 100-acre physical Nishita sky, Morning->Sunset->Twilight arc & mist domain...", flush=True)
    build_atmosphere(
        scene,
        col,
        sun_elev_start_deg=config.SUN_ELEVATION_START_DEG,
        sun_elev_mid_deg=config.SUN_ELEVATION_MID_DEG,
        sun_elev_end_deg=config.SUN_ELEVATION_END_DEG,
        sun_azimuth_deg=config.SUN_AZIMUTH_DEG,
        fog_density=config.FOG_DENSITY,
        fog_anisotropy=config.FOG_ANISOTROPY,
        total_frames=total_frames,
        wireframe_mode=wireframe_mode,
    )

    if wireframe_mode:
        print("[scene] Applying electric-blue procedural wireframe override across all 100-acre geometry...", flush=True)
        _apply_wireframe_override()

    print("[scene] Choreographing 30s 100-acre aerial-to-trail-to-twilight cinema camera...", flush=True)
    build_cinema_camera(scene, col, rig, total_frames=total_frames, fps=preset.fps)

    print(
        f"[scene] 100-acre scene built in {time.time() - t0:.2f}s "
        f"({len(bpy.data.objects)} objects, {len(bpy.data.meshes)} unique meshes, 0 external assets).",
        flush=True,
    )
    return total_frames


def encode_mp4(
    frames_dir: str,
    wav_path: str,
    out_mp4: str,
    preset: config.RenderPreset,
    has_native_denoiser: bool = False,
    wireframe_mode: bool = False,
    start_frame: int = 1,
    num_frames: int = 0,
) -> None:
    vf_filters = []
    # Only apply subtle temporal denoise when Blender lacked native OIDN/OptiX (never blur crisp wireframe!)
    if preset.use_denoising and not has_native_denoiser and not wireframe_mode:
        vf_filters.append("hqdn3d=1.6:1.2:3.5:2.5")
    if preset.upscale_to_4k:
        vf_filters.append("scale=3840:2160:flags=lanczos+accurate_rnd")
    vf_filters.append("format=yuv420p")

    start_sec = (start_frame - 1) / float(preset.fps)
    cmd = [
        "ffmpeg", "-y",
        "-framerate", str(preset.fps),
        "-start_number", str(start_frame),
        "-i", os.path.join(frames_dir, "frame_%04d.png"),
        "-ss", f"{start_sec:.3f}",
        "-i", wav_path,
    ]
    if num_frames > 0:
        cmd += ["-frames:v", str(num_frames)]
    cmd += [
        "-vf", ",".join(vf_filters),
        "-c:v", "libx264",
        "-preset", "slow",
        "-crf", "15",
        "-profile:v", "high",
        "-c:a", "aac",
        "-b:a", "256k",
        "-movflags", "+faststart",
        "-shortest",
        out_mp4,
    ]
    print(f"[encode] Running FFmpeg -> {out_mp4}", flush=True)
    subprocess.run(cmd, check=True)
    size_mb = os.path.getsize(out_mp4) / (1024 * 1024)
    print(f"[encode] Finished {out_mp4} ({size_mb:.2f} MB)", flush=True)


def main() -> None:
    args = parse_args()
    preset = config.PRESETS[args.preset]
    os.makedirs(args.out_dir, exist_ok=True)
    mode_suffix = "_wireframe" if args.wireframe else ""
    frames_dir = os.path.join(args.out_dir, f"frames_{preset.name}{mode_suffix}")
    os.makedirs(frames_dir, exist_ok=True)

    scene = reset_scene()
    has_native_denoiser = configure_cycles(scene, preset, args.device, wireframe_mode=args.wireframe)
    total_frames = build_entire_scene(
        scene,
        preset,
        wireframe_mode=args.wireframe,
        with_character=args.with_character,
    )

    if args.save_blend:
        blend_path = os.path.join(args.out_dir, f"redwood_cinema_100acres{mode_suffix}.blend")
        bpy.ops.wm.save_as_mainfile(filepath=blend_path)
        print(f"[blend] Saved {blend_path}", flush=True)

    if args.frames:
        frame_list = [int(f.strip()) for f in args.frames.split(",") if f.strip()]
    elif args.full_video:
        end_f = args.end_frame if args.end_frame > 0 else total_frames
        frame_list = list(range(args.start_frame, end_f + 1))
    else:
        frame_list = [1]

    print(
        f"[render] Preset={preset.name}{mode_suffix} | {preset.width}x{preset.height} | "
        f"{scene.cycles.samples} spp | rendering {len(frame_list)} frame(s)...",
        flush=True,
    )

    t_start = time.time()
    rendered_now = 0
    for idx, fr in enumerate(frame_list, 1):
        out_png = os.path.join(frames_dir, f"frame_{fr:04d}.png")
        if args.full_video and os.path.exists(out_png) and os.path.getsize(out_png) > 4096:
            continue
        f_t0 = time.time()
        scene.frame_set(fr)
        scene.render.filepath = out_png
        bpy.ops.render.render(write_still=True)
        rendered_now += 1
        dt = time.time() - f_t0
        avg = (time.time() - t_start) / rendered_now
        eta = avg * (len(frame_list) - idx)
        print(f"[render] Frame {fr:04d}/{frame_list[-1]:04d} done in {dt:.1f}s (avg {avg:.1f}s/f, ETA {eta/60:.1f}m)", flush=True)

    if args.full_video:
        wav_path = os.path.join(args.out_dir, "soundtrack.wav")
        print(f"[audio] Synthesizing {preset.duration_sec:.1f}s stereo procedural forest WAV...", flush=True)
        synthesize_forest_soundtrack(wav_path, duration_sec=preset.duration_sec, seed=config.SEED)
        out_mp4 = os.path.join(args.out_dir, f"redwood_cinema_100acres_{preset.name}{mode_suffix}.mp4")
        encode_mp4(
            frames_dir,
            wav_path,
            out_mp4,
            preset,
            has_native_denoiser=has_native_denoiser,
            wireframe_mode=args.wireframe,
            start_frame=frame_list[0],
            num_frames=len(frame_list),
        )


if __name__ == "__main__":
    main()
