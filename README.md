# Asset Foundry — Hybrid 2D–3D Character & Asset Studio for Games & Film

**Asset Foundry** is a standalone, interactive, pipeline-driven 2D–3D character, weapon, and prop creation codebase designed to feed both **real-time game engines** (Godot, Unreal, Unity) and **offline film/VFX pipelines** (OpenUSD, Blender, Houdini, Maya) from a single declarative source of truth.

## Architecture Highlights

- **Declarative Asset-as-Code (`specs/assets/*.yaml`)**: Every asset defines its 2D concept prompt, hybrid AI/procedural parameters, real-world meter scale, pivot/facing conventions (`-Z`), LOD triangle budgets, PBR texture resolution/UDIM count, rig template, and export targets.
- **Canonical Master → Dual-Target Compiler**:
  - **Game Profile**: Binary glTF 2.0 (`.glb`) with LOD0–LOD2 decimation, `-Z` forward alignment, grounded pivot, 1K–2K PBR + packed ORM maps, and engine drop-in metadata (pre-configured for Godot 4.8 / `iron-breach`).
  - **Film/VFX Profile**: Valid **OpenUSD (`.usda`)** assemblies with `Catmull-Clark` subdivision schemes, `UsdPreviewSurface` PBR shader bindings, multi-tile `<UDIM>` support, `UsdSkel` skeleton metadata, and ARKit/FACS facial blendshape descriptors.
  - **3D → 2D Output**: Automated 4-view orthographic turnaround sheets, 8-direction 2D sprite sheets, matching tangent-space normal sprite sheets, and 512px UI hero portraits.
- **Hybrid Generation Engine**: Combines parametric procedural geometry + PBR synthesis (working 100% offline out of the box via Python `trimesh`/`numpy`/`scipy`, and automatically dispatching to headless Blender `bpy` when installed) with pluggable AI 2D/3D adapters (`ComfyUI`, `Gemini Image`, `Meshy`, `Tripo`).
- **Content-Addressed 8-Stage DAG**: Caches every stage by SHA-256 hash so changing textures, rigs, or exports reuses upstream geometry instantly, with click-to-rerun from any stage.
- **Interactive Studio Web UI (`apps/studio-web`)**: Live Three.js WebGL `.glb` viewport (PBR / Wireframe / Clay / Normal / UV Checker, LOD0–LOD2 switcher, Film vs. Gothic lighting rigs), 2D turnaround & PBR channel inspector, OpenUSD code viewer, live QA scorecard, and one-click registry publishing.
- **Versioned Downstream Sync (`foundry pull`)**: Downstream game and film repos pin versions in `foundry.lock.json` and pull only validated target files (keeping heavy sculpts, cache, and intermediates inside `asset-foundry`).

## Quick Start

```bash
# 1. Activate Python environment & build all starter assets
source .venv/bin/activate
foundry build all
foundry list

# 2. Launch the Interactive Studio UI + FastAPI backend
foundry dev --port 8420
# Open http://localhost:8420

# 3. Publish an asset & sync into a downstream game or film project
foundry publish shambler
foundry pull specs/example_iron_breach.lock.json
```

## Optional AI & Headless Blender Backends

Set any of the following environment variables to enable live external backends (the studio runs fully offline without them):
- `BLENDER_BIN` (or `blender` on `PATH`) — enables `packages/blender_workers/` headless Blender `bpy` retopo, Cycles baking, and USD/GLB export
- `COMFYUI_URL` — local/remote ComfyUI server for SDXL/Flux 2D turnarounds & Hunyuan3D/Trellis 2D→3D
- `GEMINI_API_KEY` — Gemini Image 2D concept generation
- `MESHY_API_KEY` / `TRIPO_API_KEY` — cloud 2D→3D mesh synthesis

## Running Tests

```bash
pytest -v
```

## Redwood Cinema pipeline

The procedural 100-acre redwood forest Cycles pipeline lives in `pipelines/redwood-cinema`. Run its render scripts from that folder.
