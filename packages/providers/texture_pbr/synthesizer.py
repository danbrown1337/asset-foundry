"""Procedural PBR texture synthesis (Albedo, Normal, Roughness, Metallic, AO, Height, Emissive) & delighting."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter, sobel

from packages.core.schema import AssetManifest


def hex_to_rgb(hex_color: str) -> tuple[float, float, float]:
    h = hex_color.lstrip("#")
    if len(h) != 6:
        return (0.65, 0.62, 0.58)
    return tuple(int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4))  # type: ignore[return-value]


def _tileable_fbm(size: int, seed: int, octaves: int = 4, base_sigma: float = 18.0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    acc = np.zeros((size, size), dtype=np.float32)
    amp = 1.0
    total_amp = 0.0
    for i in range(octaves):
        noise = rng.random((size, size), dtype=np.float32)
        sigma = max(1.0, base_sigma / (2**i))
        smooth = gaussian_filter(noise, sigma=sigma, mode="wrap")
        smooth = (smooth - smooth.min()) / (smooth.max() - smooth.min() + 1e-6)
        acc += smooth * amp
        total_amp += amp
        amp *= 0.5
    return np.clip(acc / total_amp, 0.0, 1.0)


def delight_albedo_array(rgb: np.ndarray, strength: float = 0.65) -> np.ndarray:
    """Removes low-frequency baked shading/lighting while preserving local albedo hue & micro-contrast."""
    luma = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
    low_freq = gaussian_filter(luma, sigma=max(4.0, rgb.shape[0] / 24.0), mode="wrap")
    mean_luma = float(np.mean(luma))
    correction = np.clip((mean_luma + 1e-4) / (low_freq + 1e-4), 0.55, 1.65)
    blended = 1.0 * (1.0 - strength) + correction * strength
    return np.clip(rgb * blended[..., None], 0.03, 0.92)


def synthesize_pbr_maps(
    manifest: AssetManifest,
    out_dir: Path,
    resolution: int | None = None,
    prefix: str = "",
) -> dict[str, str]:
    """Synthesizes a complete PBR texture set on disk and returns map_name -> filepath."""
    out_dir.mkdir(parents=True, exist_ok=True)
    res = resolution or manifest.textures.game_resolution
    # Keep generation crisp & snappy in-memory while respecting requested resolution up to 2048 for fast local builds
    gen_res = min(res, 2048)

    p = manifest.mesh_3d.procedural
    seed = p.seed
    style = manifest.textures.style_preset

    fbm_macro = _tileable_fbm(gen_res, seed=seed, octaves=4, base_sigma=gen_res / 28.0)
    fbm_micro = _tileable_fbm(gen_res, seed=seed + 71, octaves=3, base_sigma=gen_res / 96.0)

    # Style-specific structural height modulation
    yy, xx = np.mgrid[0:gen_res, 0:gen_res].astype(np.float32) / float(gen_res)
    if style == "brushed_steel":
        brushed = gaussian_filter(np.random.default_rng(seed + 13).random((gen_res, gen_res), dtype=np.float32), sigma=(1.0, gen_res / 36.0), mode="wrap")
        brushed = (brushed - brushed.min()) / (brushed.max() - brushed.min() + 1e-6)
        panel_seams = ((np.abs(np.sin(xx * np.pi * 6.0)) < 0.035) | (np.abs(np.sin(yy * np.pi * 6.0)) < 0.035)).astype(np.float32)
        height = np.clip(0.55 * brushed + 0.30 * fbm_micro + 0.15 * fbm_macro - 0.32 * panel_seams, 0.0, 1.0)
    elif style == "organic_chitin":
        scales = 0.5 + 0.5 * np.sin(xx * np.pi * 16.0 + fbm_macro * 3.0) * np.cos(yy * np.pi * 16.0)
        height = np.clip(0.45 * scales + 0.35 * fbm_macro + 0.20 * fbm_micro, 0.0, 1.0)
    else:  # gothic_pbr / painted_film
        masonry = ((np.abs(np.sin(xx * np.pi * 8.0 + 0.25 * fbm_macro)) < 0.04) | (np.abs(np.sin(yy * np.pi * 8.0)) < 0.04)).astype(np.float32)
        height = np.clip(0.55 * fbm_macro + 0.35 * fbm_micro + 0.10 * (1.0 - masonry) - 0.28 * masonry, 0.0, 1.0)

    # Tangent-space normal map from height derivatives
    gx = sobel(height, axis=1, mode="wrap") * 3.8
    gy = sobel(height, axis=0, mode="wrap") * 3.8
    nx, ny, nz = -gx, -gy, np.ones_like(height)
    norm_len = np.sqrt(nx * nx + ny * ny + nz * nz) + 1e-6
    normal_rgb = np.stack(
        [
            (nx / norm_len) * 0.5 + 0.5,
            (ny / norm_len) * 0.5 + 0.5,
            (nz / norm_len) * 0.5 + 0.5,
        ],
        axis=-1,
    )

    # Cavity AO from inverted local concavity
    blurred_h = gaussian_filter(height, sigma=max(2.0, gen_res / 80.0), mode="wrap")
    ao = np.clip(0.72 + (height - blurred_h) * 2.2 + 0.25 * height, 0.18, 1.0)

    # Albedo blending primary & secondary colors with wear/edge highlights
    c1 = np.array(hex_to_rgb(p.primary_color), dtype=np.float32)
    c2 = np.array(hex_to_rgb(p.secondary_color), dtype=np.float32)
    mask = np.clip((fbm_macro - 0.35) * 2.2 + (p.wear_amount - 0.3) * 0.6, 0.0, 1.0)
    albedo = c1 * (1.0 - mask[..., None]) + c2 * mask[..., None]
    albedo = np.clip(albedo * (0.78 + 0.34 * ao[..., None]), 0.04, 0.90)
    if manifest.textures.delight_albedo:
        albedo = delight_albedo_array(albedo, strength=0.45)

    # Roughness & Metallic
    base_rough = 0.35 + 0.5 * p.wear_amount if style != "brushed_steel" else 0.22 + 0.38 * p.wear_amount
    roughness = np.clip(base_rough + (1.0 - height) * 0.28 + (fbm_micro - 0.5) * 0.18, 0.12, 0.96)
    metallic_mask = np.clip((height - (1.0 - p.metallic_level)) * 3.5 + p.metallic_level * 0.5, 0.0, 1.0)
    metallic = np.clip(metallic_mask * p.metallic_level, 0.0, 1.0)

    # Emissive arcane veins / rune bands
    em_col = np.array(hex_to_rgb(p.emissive_color), dtype=np.float32)
    veins = np.exp(-((np.abs(fbm_macro - 0.5) / 0.025) ** 2)) * np.clip(p.detail_density, 0.2, 1.0)
    rune_ring = np.exp(-(((np.hypot(xx - 0.5, yy - 0.5) - 0.28) / 0.018) ** 2))
    emissive_mask = np.clip(np.maximum(veins * 0.8, rune_ring * 0.95), 0.0, 1.0)
    emissive = em_col * emissive_mask[..., None]

    def _save(arr: np.ndarray, name: str, mode: str) -> str:
        img_u8 = np.clip(arr * 255.0, 0, 255).astype(np.uint8)
        img = Image.fromarray(img_u8, mode=mode)
        if gen_res != res and res <= 4096:
            img = img.resize((res, res), Image.Resampling.BILINEAR)
        fname = f"{prefix}{name}.png"
        fpath = out_dir / fname
        img.save(fpath, format="PNG")
        return str(fpath)

    maps_requested = set(manifest.textures.maps)
    saved: dict[str, str] = {}
    if "albedo" in maps_requested:
        saved["albedo"] = _save(albedo, "albedo", "RGB")
    if "normal" in maps_requested:
        saved["normal"] = _save(normal_rgb, "normal", "RGB")
    if "roughness" in maps_requested:
        saved["roughness"] = _save(roughness, "roughness", "L")
    if "metallic" in maps_requested:
        saved["metallic"] = _save(metallic, "metallic", "L")
    if "ao" in maps_requested:
        saved["ao"] = _save(ao, "ao", "L")
    if "height" in maps_requested:
        saved["height"] = _save(height, "height", "L")
    if "emissive" in maps_requested:
        saved["emissive"] = _save(emissive, "emissive", "RGB")

    # Packed ORM (Occlusion=R, Roughness=G, Metallic=B) for Unreal/Godot efficiency
    orm = np.stack([ao, roughness, metallic], axis=-1)
    saved["orm"] = _save(orm, "orm", "RGB")

    return saved
