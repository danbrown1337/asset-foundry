"""Central configuration and render quality presets for Redwood Cinema (100-Acre Procedural Estate)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class RenderPreset:
    name: str
    width: int
    height: int
    fps: int
    duration_sec: float
    samples: int
    max_bounces: int
    volume_bounces: int
    volume_step_rate: float
    use_denoising: bool
    upscale_to_4k: bool = False


PRESETS = {
    # Fast look-dev keyframe check on CPU/GPU
    "lookdev": RenderPreset(
        name="lookdev",
        width=1280,
        height=720,
        fps=24,
        duration_sec=30.0,
        samples=16,
        max_bounces=4,
        volume_bounces=0,
        volume_step_rate=4.5,
        use_denoising=True,
    ),
    # Native 4K photorealistic still / keyframe check
    "4k_still": RenderPreset(
        name="4k_still",
        width=3840,
        height=2160,
        fps=24,
        duration_sec=30.0,
        samples=32,
        max_bounces=6,
        volume_bounces=1,
        volume_step_rate=2.5,
        use_denoising=True,
    ),
    # Quick motion verification clip
    "motion_test": RenderPreset(
        name="motion_test",
        width=960,
        height=540,
        fps=24,
        duration_sec=30.0,
        samples=12,
        max_bounces=4,
        volume_bounces=0,
        volume_step_rate=5.0,
        use_denoising=True,
    ),
    # Practical 4K 30-second CPU video preset (720p Cycles + Lanczos 4K encode)
    "4k_cpu_video": RenderPreset(
        name="4k_cpu_video",
        width=1280,
        height=720,
        fps=24,
        duration_sec=30.0,
        samples=16,
        max_bounces=4,
        volume_bounces=0,
        volume_step_rate=4.5,
        use_denoising=True,
        upscale_to_4k=True,
    ),
    # Full native 3840x2160 Cycles GPU master (RTX 4070 / 5080 / RunPod OptiX + OIDN)
    "4k_master": RenderPreset(
        name="4k_master",
        width=3840,
        height=2160,
        fps=24,
        duration_sec=30.0,
        samples=96,
        max_bounces=8,
        volume_bounces=1,
        volume_step_rate=1.8,
        use_denoising=True,
    ),
}

# 100-Acre Plot Geometry: 100 acres = 404,686 m^2 -> 636m x 636m exact!
PLOT_ACRES = 100.0
PLOT_SIZE_M = 636.0
HALF_PLOT = PLOT_SIZE_M * 0.5  # [-318m, +318m] in X and Y

SEED = 20261223
TREE_COUNT = 4500              # 4,500 instanced full-3D coastal redwoods, firs & saplings across 100 acres
FERN_CLUSTERS = 340            # Arching 3D sword-fern clumps lining the trail, creek & lodge clearing
ROCK_COUNT = 160               # Mossy granite boulders along creek, trail & clearing

# Architectural landmark coordinates (X, Y) within the 100-acre estate
LODGE_POS = (0.0, 12.0)        # Main Timber-Frame Redwood Lodge in sunlit central clearing
BARN_POS = (-24.0, 26.0)       # Weathered Timber Workshop / Barn along the gravel forest road
TOWER_POS = (52.0, 78.0)       # Ridge Fire-Lookout Watchtower overlooking the 100-acre canopy
BRIDGE_POS = (0.0, -24.0)      # Timber Footbridge crossing the misty valley creek

# Reel-style Lighting Cycle: Golden Morning (30°) -> Rich Amber Sunset (13°) -> Moonlit Twilight (-4°)
SUN_ELEVATION_START_DEG = 30.0
SUN_ELEVATION_MID_DEG = 13.5
SUN_ELEVATION_END_DEG = -4.0
SUN_AZIMUTH_DEG = 32.0
FOG_DENSITY = 0.0055           # Tuned for 636m vista clarity + vivid golden volumetric shafts
FOG_ANISOTROPY = 0.78          # Strong forward Mie scattering for diagonal crepuscular god rays
