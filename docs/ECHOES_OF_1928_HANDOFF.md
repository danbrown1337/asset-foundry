# Echoes of 1928 — 3D Character & Film Production Handoff Manifest

**Status:** All 5 lead characters sculpted (Tripo3D `v3.1-20260211` Ultra, ~94K all-quad meshes, 2K PBR), auto-rigged (`23`-bone `mixamorig:*` Mixamo skeletons), prepped into self-contained **Blender 4.0+ Cycles AgX** `.blend` film templates, staged for Scene 1 (`m01_sh_010`), and verified with an animated Cycles AgX cinema reel (`dr_arthur_crane_cinema_reel.mp4`).

---

## 1. Shared Storage Locations

| Resource | Location / ID |
| :--- | :--- |
| **Parent Pipeline Drive Folder** (`Echoes of 1928 - 2D to 3D Pipeline`) | `1hVasqedAx0g_wqNqE17B4CxnLKs1ZgQh` |
| **3D Rigged Deliverables Drive Folder** (`3D_Characters_v31_Ultra_Rigged`) | `1a1Bwztgkq_UaW4k718VNfNvvAZXbjy_u` (`https://drive.google.com/drive/folders/1a1Bwztgkq_UaW4k718VNfNvvAZXbjy_u`) |
| **Film Staging & Scripts Subfolder** (`Film_Staging_Blender_and_UE5`) | `1YLsXvOYYswE9gzqMlxXhKybcG7e-at49` |
| **Full Atlas Archive (`.tar.gz`, 318 MB)** | `1ANV6qOh295cYQG0LngJdneJt8KiNzBo9` (`echoes_of_1928_v31_ultra_rigged_for_atlas.tar.gz`) |
| **GitHub Pipeline Repo (`asset-foundry`)** | `https://github.com/danbrown1337/asset-foundry` (`main`) |
| **Source Pipeline Guide Doc** | `1oWpuKmzpgkmWBmTcDgMcQO8wP-2td8gH4Og5kgr6_W4` |

---

## 2. Character Cast Inventory (All Ready for Animation & Cycles AgX)

Each character folder inside `3D_Characters_v31_Ultra_Rigged` (`1a1Bwztgkq_UaW4k718VNfNvvAZXbjy_u`) contains:
- `<id>_film_lookdev.blend` — Self-contained Blender 4.0+ Cycles AgX file (textures packed, exact metric height, `-Y` front, `Z = 0` grounded, 23-bone `mixamorig:*` rig, 12 lip-sync Shape Keys, 5 Assign-ready film material presets, `char_beauty` / `char_matte` / `char_shadow` View Layers, 16-bit Half-Float Multilayer OpenEXR Compositor, `CAM_Hero_50mm` + `CAM_CloseUp_85mm`)
- `rigged_mixamo.fbx` — 23-bone Mixamo-rigged FBX (also UE5/Mixamo/Rokoko compatible)
- `rigged_mixamo.glb` — Rigged glTF 2.0 binary
- `source_quad.fbx` — All-quad unrigged sculpt (~94K faces, 2K PBR)
- `<id>.usda` — OpenUSD character package
- `tripo_render.webp` — Reference render

| Character | Asset ID | Height | Palette | Drive Folder ID | LookDev `.blend` File ID |
| :--- | :--- | :---: | :--- | :--- | :--- |
| **Dr. Arthur Crane** | `dr_arthur_crane` | `1.82m` | `hypno_study_present` | `12EVWNnKLVA4HTMjkKzSJ70dgDDJ4F6sn` | `1xrVoEI1BIXr-ZvDvvEEc-YGP-WNZly_I` |
| **Julian Vance** | `julian_vance` | `1.80m` | `hypno_study_present` | `1byVeMVJIkhHUSVVPeefbmPv32GfrUeb5` | `1-QGVMauD45ISmrfO0GrR4ZjndvKmBiXa` |
| **Clara Voss** | `clara_voss` | `1.68m` | `noir_1928` | `1rppvs73E-lgJExrVl79a5VdCKArGNfcC` | `14i7dBydBn921jJpPEO97Lmx4UKhNSD86` |
| **Thomas Hale** | `thomas_hale` | `1.83m` | `noir_1928` | `1D7gKnxNGKFZq4tJytM8GBnQe_kIGj1f7` | `1-x2pUEMEmCpQ8diyGzwGT6zM8dLbuEGl` |
| **Victor Hale** | `victor_hale` | `1.83m` | `noir_1928` | `1qsXMeABcyS2JzpkvWFEAaSG7iuZahMAu` | `123fXzPL-Ili3vtStpmD3xFdmx0ycVQBE` |

---

## 3. Scene 1 Staging, Video Proof & Scripts (`Film_Staging_Blender_and_UE5`)

| File | Drive File ID | Purpose |
| :--- | :--- | :--- |
| `m01_sh_010_staging.blend` (`52 MB`) | `15wjHby0ZQWbems6zugXBdaKSsZ7K2UfY` | Scene 1 (`hypno_study_present`) with Dr. Crane behind proxy mahogany desk + Julian Vance at proxy armchair, 3 cameras (`Master 35mm`, `Crane 85mm`, `Julian 85mm`), and EXR pass View Layers |
| `dr_arthur_crane_cinema_reel.mp4` (`1.4 MB`) | `1eI-EBx5EF5lFNOjjNN2bfjcCE4QbR3rZ` | Verified 4s 24fps H.264 Cycles AgX acting test reel driven on the Mixamo skeleton |
| `echoes_cycles_agx_lineup.png` | `1VOW3hYc9OmHvfGIqM2q79GmFtZ4ZNvXf` | Full 5-character Cycles AgX LookDev lineup render |
| `m01_sh_010_preview.png` | `1YB6h2IQLMVkJ6190i8E5JB9C-FQtZghc` | Scene 1 framing preview |
| `film_lookdev_prep.py` | `1RpzpW5HZnBywFs7kOUEsULQopYPU7s1i` | Headless Blender 4.x Cycles AgX prep & Scene 1 builder |
| `unreal_sequencer_import.py` | `1j9LejLDjcznrjSXGVjHTAhWb2eqZdMWP` | UE5.4+ Editor Python batch importer + 24fps `SEQ_m01_sh_010` Sequence creator |

---

## 4. Quick Pull Commands for the Film Production Chat

```bash
# 1. Clone the pipeline & Blender animation scripts
git clone https://github.com/danbrown1337/asset-foundry.git

# 2. Download any character LookDev .blend directly from Google Drive
gdrive readonly download 1xrVoEI1BIXr-ZvDvvEEc-YGP-WNZly_I -o dr_arthur_crane_film_lookdev.blend
gdrive readonly download 1-QGVMauD45ISmrfO0GrR4ZjndvKmBiXa -o julian_vance_film_lookdev.blend
gdrive readonly download 14i7dBydBn921jJpPEO97Lmx4UKhNSD86 -o clara_voss_film_lookdev.blend
gdrive readonly download 1-x2pUEMEmCpQ8diyGzwGT6zM8dLbuEGl -o thomas_hale_film_lookdev.blend
gdrive readonly download 123fXzPL-Ili3vtStpmD3xFdmx0ycVQBE -o victor_hale_film_lookdev.blend

# 3. Download Scene 1 staging .blend
gdrive readonly download 15wjHby0ZQWbems6zugXBdaKSsZ7K2UfY -o m01_sh_010_staging.blend
```

---

## 5. Rigging & Animation Notes for Shot Production
- **Coordinate Space (inside `.blend`):** `+X` = character's left, `-Y` = front (facing camera), `+Z` = up, feet at `Z = 0.0`.
- **Armature:** 23-bone `mixamorig:*` hierarchy (`Root` -> `mixamorig:Hips` -> `Spine`/`Spine1`/`Spine2`/`Neck`/`Head`, `Left/RightShoulder` -> `Arm` -> `ForeArm` -> `Hand`, `Left/RightUpLeg` -> `Leg` -> `Foot` -> `ToeBase`).
- **A-Pose Relaxation:** Arms start at ~35° A-pose; rotating `LeftArm` `+21°` and `RightArm` `-20°` around world `+Y` drops them naturally to the sides (see `packages/blender_workers/render_cinema_reel.py`).
- **Facial Lip-Sync:** Each primary mesh already has 12 initialized Shape Keys (`Blink_L/R`, `Brow_Up/Furrow`, `Smile_Subtle`, `Jaw_Open`, `Viseme_AA/EE/OH/OO/MBP/FV`) ready to sculpt and drive from `Qwen3-TTS` audio via Rhubarb Lip Sync.
- **Render Passes:** Saved `.blend` files output `char_beauty`, `char_matte` (Cryptomatte Object+Material), and `char_shadow` (Shadow Catcher) to 16-bit Half-Float Multilayer OpenEXR under **Cycles AgX**.
