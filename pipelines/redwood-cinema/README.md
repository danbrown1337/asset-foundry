# Redwood Cinema — 100-Acre Procedural Redwood Forest Estate (Cycles 4K Pipeline)

This pipeline lives in Asset Foundry at `pipelines/redwood-cinema`.

A 100% code-driven photorealistic 3D cinema pipeline built in Python + Blender 4.x Cycles + FFmpeg.
Zero external 3D models, zero texture images, zero stock audio—every square meter of the **100-acre (`636 m × 636 m`) Pacific-Northwest redwood valley**, 4,500 instanced trees, timber-frame buildings, reflective creek, volumetric Morning → Amber Sunset → Moonlit Twilight lighting cycle, glowing electric-blue wireframe breakdown mode, and stereo forest soundscape is generated from code.

## Architecture

- `config.py` — Render presets (`lookdev`, `motion_test`, `4k_still`, `4k_cpu_video`, `4k_master`) & 100-acre estate constants (`636 m × 636 m`, 4,500 trees, landmark coordinates, lighting cycle)
- `scene/math_utils.py` — Deterministic PRNG, 2D FBM rolling valley/ridge topography, meandering valley creek (`creek_center_y`), winding trail & gravel access road, leveled pads for Lodge, Barn & Ridge Watchtower
- `scene/materials.py` — 100% procedural Cycles PBR shaders: furrowed redwood bark, damp moss/dirt floor, translucent backlit needles & ferns, mossy granite, rippled creek water, oiled cedar timber, weathered wood, charcoal cedar shingles, standing-seam metal roof, river-stone masonry, animated glowing warm windows, dark iron, and glowing electric-blue wireframe (`Mat_ElectricWireframe`)
- `scene/terrain.py` — Non-uniform high-center-density `210×210` 100-acre (`636 m × 636 m`) terrain with `TrailMask`, 636 m reflective creek water ribbon, 160 mossy river/trail boulders & fallen nurse logs
- `scene/buildings.py` — 4 procedural `bmesh` Pacific-Northwest landmarks + animated warm practical lighting:
  - **Timber-Frame Redwood Lodge** (river-stone plinth & chimney, wrap-around porch, cedar shingle gable roof, vaulted mullioned panoramic windows, glowing porch & hearth lights)
  - **Weathered Timber Workshop Barn** (board-and-batten timber, cross-braced sliding barn doors, standing-seam metal roof, cupola & glowing hayloft window)
  - **15 m Ridge Fire-Lookout Watchtower** (battered X-braced timber stilts on the +22 m ridge peak, wrap-around catwalk, 360° glass lookout cab & twilight beacon)
  - **Arched Timber Creek Footbridge** (stone abutments, arched plank deck, timber handrails & glowing entrance lanterns)
- `scene/redwoods.py` — 4,500 instanced full-3D coastal redwoods, Douglas firs & saplings merged into 10 multi-material trunk+bough archetypes placed via O(1) 2D spatial-hash Poisson sampling + curated cathedral trail framing
- `scene/undergrowth.py` — 340 wind-animated arching 3D sword-fern clumps along the trail, creek banks & clearing perimeter
- `scene/atmosphere.py` — 100-acre physical Nishita sky + animated **Golden Morning (`30°`) → Blazing Amber Sunset (`13.5°`) → Sapphire Moonlit Twilight (`-4°`)** cycle, diagonal volumetric canopy god-ray shafts & bounded `644 m × 644 m × 74 m` valley mist domain (plus obsidian void in `--wireframe` mode)
- `scene/camera.py` — 30-second (720-frame @ 24 fps) Catmull-Rom cinema camera: high 100-acre aerial vista → ground cathedral trail & creek footbridge → hero 3/4 sunset Lodge portrait → elevated moonlit twilight estate pullback
- `scene/character.py` — Preserved zone-skinned 1.78 m 3D outdoor explorer (opt-in via `--with-character`)
- `audio_synth.py` — Pure-Python 48 kHz stereo forest soundscape WAV synthesizer
- `render_pipeline.py` — Auto-detecting OptiX/CUDA GPU + OpenImageDenoise (or albedo-preserving CPU fallback with `Emit` pass) resumable headless renderer + FFmpeg H.264 4K MP4 muxer
- `render_local_gpu.sh` / `render_runpod.sh` — One-command native 4K 30s GPU render scripts

## Rendering Native 4K (3840×2160, 30s @ 24fps)

### Local NVIDIA RTX 4070 / RTX 5080 (~15–25 min total)
Install official Blender 4.2+ and `ffmpeg`, then run:
```bash
chmod +x render_local_gpu.sh
./render_local_gpu.sh 4k_master

# Optional: also render the glowing electric-blue wireframe breakdown video!
./render_local_gpu.sh 4k_master --wireframe

# Optional: include the rigged 3D outdoor explorer character
./render_local_gpu.sh 4k_master --with-character
```
On Windows PowerShell:
```powershell
& "C:\Program Files\Blender Foundation\Blender 4.2\blender.exe" --background --python render_pipeline.py -- --preset 4k_master --device optix --full-video --save-blend
```

### RunPod NVIDIA GPU Pod (~10–20 min on RTX 4090 / L40S / A100)
```bash
git clone https://github.com/danbrown1337/redwood-cinema.git
cd redwood-cinema
bash render_runpod.sh 4k_master
```

### Fast Look-Dev Keyframes & Wireframe Breakdown (CPU or GPU)
```bash
# Render all 4 lighting & camera beats (Aerial Morning, Bridge/Trail, Sunset Lodge, Moonlit Twilight)
blender --background --python render_pipeline.py -- --preset lookdev --frames 1,280,520,720 --save-blend

# Render glowing electric-blue wireframe geometry breakdown frames
blender --background --python render_pipeline.py -- --preset lookdev --wireframe --frames 1,280
```
