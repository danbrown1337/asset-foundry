# Replicating Tripo3D Locally at Home (16 GB & 24 GB+ GPU Blueprint)

Everything below is derived directly from inspecting Tripo3D's live multi-view output on *Echoes of 1928* (`dr_arthur_crane`, 35 credits / ~\$0.07 per character).

---

## 1. Exact Anatomy of Tripo3D's Output (What We Observed)

Inspecting `tripo_quad.fbx` (`3.17 MB`, Kaydara FBX 7.4) and its `assimp`-converted `.glb` (`3.0 MB`):

| Property | Tripo3D Actual Output | How We Replicate Locally |
|---|---|---|
| **Mesh Density** | `14,307` verts / `18,650` tris (clean quad-remeshed) | Shape diffusion (`Hunyuan3D 2.0/2.1` or `TRELLIS.2`) → QuadriFlow / Blender Remesh to ~15–20K faces |
| **Multi-View Conditioning** | `[front, left, back, right]` plates; **wrong side slot causes floating slivers** | Our [`slice_turnaround_sheet`](../packages/providers/concept_2d/sheet_slicer.py) + `_detect_side_plate_facing` + `_remove_floating_islands` |
| **UV Layout** | Single `0–1` UV tile packed with multi-island dilation (xatlas-style) | `xatlas` or Blender Smart UV Project (`island_margin=0.02`) + 8px edge dilation |
| **PBR Textures** | 4 embedded `2048×2048` maps: `Color`, `Normal`, `Roughness`, `Metallic` | `TRELLIS.2` native PBR (24 GB+) or `Hunyuan3D 2.0/2.1` multi-view paint (16–24 GB) |
| **Axis & Scale** | FBX is `100 cm` tall Y-up; after `assimp` -> GLB it becomes Z-up, `+X` forward | Rotate `-90° X` then `+90° Y` → Y-up, `-Z` forward, clamp to `target_height_m`, `minY = 0` |
| **Dual Film + Game Delivery** | Native `.fbx` (quad) + `.glb` (real-time) | `asset-foundry` emits `source_quad.fbx`, `source.glb` (LOD0–2), and `v001/<id>.usda` |

---

## 2. Home Hardware Tiers & Exact Local Stack

### Tier A — Your Current 16 GB NVIDIA GPU (Works Today, \$0/asset)
- **Geometry Stage (~6–8 GB VRAM)**: **Hunyuan3D 2.0** (Turbo / Mini) or **TripoSG** (MIT, 1.5B — open-sourced by Tripo's own team).
- **Texture Paint Stage (~14–16 GB VRAM with CPU offload)**: **Hunyuan3D 2.0 Paint** (`enable_model_cpu_offload()` + `enable_vae_slicing()`).
- **Post-Processing (CPU / Blender headless)**: QuadriFlow remesh to 18K faces, floating-island cleanup, `xatlas` UV pack, 2K PBR baking, Y-up / `-Z` normalization.
- **Expected Speed**: ~1.5–3 minutes per character on a 16 GB card.

### Tier B — Used RTX 3090 / 4090 / 5090 (24 GB+ VRAM, Film-Studio Grade)
- **All-in-One PBR Model (~20–24 GB VRAM)**: **Microsoft TRELLIS.2** (4B params, **MIT license**) — single-pass geometry + native 2K PBR (`Albedo`, `Roughness`, `Metallic`, `Normal`) in **~30–60 seconds/character**.
- **Alternative High-Detail Paint (~24 GB w/ offload)**: **Hunyuan3D 2.1** (dedicated multi-view PBR painter).
- **Cost**: **\$0 per character**, unlimited retries, 100% private on your LAN.

---

## 3. Running the Local GPU Worker at Home

On your home GPU PC:

```bash
cd asset-foundry/workers/local_gpu
python3 -m venv .venv && source .venv/bin/activate
pip install fastapi uvicorn python-multipart pillow trimesh httpx

# Choose your VRAM tier:
# 16 GB card: install Hunyuan3D-2 or TripoSG
# 24 GB+ card: install TRELLIS.2 (MIT) or Hunyuan3D-2.1
LOCAL_GPU_BACKEND=hunyuan3d_20 uvicorn server:app --host 0.0.0.0 --port 8500
```

Then point `asset-foundry` at your home GPU box:
```bash
export LOCAL_GPU_URL=http://<your-gpu-pc-ip>:8500
foundry build clara_voss --from-stage synthesize_3d
```

Every post-processing step we built for Tripo3D (4-view sheet slicing, left/right profile detection, floating-island debris removal, Y-up / `-Z` alignment, exact metric height clamping, 2K PBR extraction, QA gates, and OpenUSD `v001/<id>.usda` packaging) runs identically on your local GPU outputs!
