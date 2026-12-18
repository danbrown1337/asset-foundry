"""2D Concept & Orthographic Turnaround Providers (Local Procedural, Reference Upload, ComfyUI, Gemini Image)."""

from __future__ import annotations

import base64
import json
import math
import os
import shutil
import time
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import trimesh
from PIL import Image, ImageDraw

from packages.core.registry import REGISTRY, ProviderMeta
from packages.core.schema import AssetManifest
from packages.core.storage import FOUNDRY_ROOT


def _project_mesh_view(
    scene: trimesh.Scene,
    yaw_deg: float,
    pitch_deg: float,
    panel_w: int,
    panel_h: int,
    bg_rgb: tuple[int, int, int] = (18, 21, 28),
    emissive_hex: str = "#38bdf8",
    normal_mode: bool = False,
) -> Image.Image:
    """Fast software orthographic shaded/normal rasterizer for 2D turnarounds & sprite sheets."""
    img = Image.new("RGBA", (panel_w, panel_h), (*bg_rgb, 255))
    draw = ImageDraw.Draw(img)

    if not normal_mode and bg_rgb != (0, 0, 0):
        step = max(24, panel_w // 8)
        for gx in range(0, panel_w, step):
            draw.line([(gx, 0), (gx, panel_h)], fill=(28, 33, 44, 255), width=1)
        for gy in range(0, panel_h, step):
            draw.line([(0, gy), (panel_w, gy)], fill=(28, 33, 44, 255), width=1)

    rot_y = trimesh.transformations.rotation_matrix(math.radians(yaw_deg), [0, 1, 0])
    rot_x = trimesh.transformations.rotation_matrix(math.radians(pitch_deg), [1, 0, 0])
    view_mat = rot_x @ rot_y

    all_v = []
    geom_items: list[tuple[str, np.ndarray, np.ndarray, np.ndarray, tuple[int, int, int]]] = []
    for name, geom in scene.geometry.items():
        if not isinstance(geom, trimesh.Trimesh) or len(geom.faces) == 0:
            continue
        v_h = np.hstack([geom.vertices, np.ones((len(geom.vertices), 1))])
        v_rot = (v_h @ view_mat.T)[:, :3]
        n_rot = geom.face_normals @ view_mat[:3, :3].T
        all_v.append(v_rot)

        mat = getattr(geom.visual, "material", None)
        col = (185, 180, 172)
        if mat is not None and getattr(mat, "baseColorFactor", None) is not None:
            bcf = mat.baseColorFactor
            if np.max(bcf) <= 1.0:
                col = tuple(int(np.clip(c * 255, 0, 255)) for c in bcf[:3])  # type: ignore[assignment]
            else:
                col = tuple(int(np.clip(c, 0, 255)) for c in bcf[:3])  # type: ignore[assignment]
        geom_items.append((name, v_rot, geom.faces, n_rot, col))

    if not all_v:
        return img

    stacked = np.vstack(all_v)
    min_x, min_y = stacked[:, 0].min(), stacked[:, 1].min()
    max_x, max_y = stacked[:, 0].max(), stacked[:, 1].max()
    span = max(max_x - min_x, max_y - min_y, 1e-4)
    margin = 0.14
    scale = min(panel_w, panel_h) * (1.0 - 2 * margin) / span
    cx = (min_x + max_x) * 0.5
    cy = (min_y + max_y) * 0.5

    light_dir = np.array([0.42, 0.65, 0.63], dtype=np.float64)
    light_dir /= np.linalg.norm(light_dir)
    rim_dir = np.array([-0.55, 0.35, -0.75], dtype=np.float64)
    rim_dir /= np.linalg.norm(rim_dir)

    h = emissive_hex.lstrip("#")
    em_rgb = tuple(int(h[i : i + 2], 16) for i in (0, 2, 4)) if len(h) == 6 else (56, 189, 248)

    tris_to_draw: list[tuple[float, list[tuple[float, float]], tuple[int, int, int, int]]] = []
    for name, v_rot, faces, n_rot, base_col in geom_items:
        tri_v = v_rot[faces]
        z_depth = tri_v[:, :, 2].mean(axis=1)
        px = (tri_v[:, :, 0] - cx) * scale + panel_w * 0.5
        py = panel_h * 0.5 - (tri_v[:, :, 1] - cy) * scale

        is_emissive = "emissive" in name.lower()
        for i in range(len(faces)):
            n = n_rot[i]
            if n[2] < -0.18:
                continue
            if normal_mode:
                r = int(np.clip((n[0] * 0.5 + 0.5) * 255, 0, 255))
                g = int(np.clip((n[1] * 0.5 + 0.5) * 255, 0, 255))
                b = int(np.clip((max(0.0, n[2]) * 0.5 + 0.5) * 255, 0, 255))
                rgba = (r, g, b, 255)
            elif is_emissive:
                rgba = (em_rgb[0], em_rgb[1], em_rgb[2], 255)
            else:
                diff = max(0.0, float(np.dot(n, light_dir)))
                rim = max(0.0, float(np.dot(n, rim_dir))) ** 2 * 0.32
                shade = 0.24 + 0.76 * diff
                r = int(np.clip(base_col[0] * shade + em_rgb[0] * rim * 0.45, 0, 255))
                g = int(np.clip(base_col[1] * shade + em_rgb[1] * rim * 0.45, 0, 255))
                b = int(np.clip(base_col[2] * shade + em_rgb[2] * rim * 0.45, 0, 255))
                rgba = (r, g, b, 255)

            pts = [
                (float(px[i, 0]), float(py[i, 0])),
                (float(px[i, 1]), float(py[i, 1])),
                (float(px[i, 2]), float(py[i, 2])),
            ]
            tris_to_draw.append((float(z_depth[i]), pts, rgba))

    tris_to_draw.sort(key=lambda t: t[0])
    for _, pts, rgba in tris_to_draw:
        draw.polygon(pts, fill=rgba)

    return img


def generate_turnaround_sheet(
    manifest: AssetManifest,
    scene: trimesh.Scene,
    out_dir: Path,
) -> dict[str, str]:
    """Generates a 4-view orthographic 2D concept & turnaround sheet + palette bar."""
    out_dir.mkdir(parents=True, exist_ok=True)
    panel_w, panel_h = 360, 420
    header_h = 68
    footer_h = 44
    view_angles = [
        ("FRONT (-Z)", 180.0, 0.0),
        ("SIDE (+X)", 90.0, 0.0),
        ("BACK (+Z)", 0.0, 0.0),
        ("3/4 HERO", 142.0, -12.0),
    ]

    sheet = Image.new("RGB", (panel_w * 4, header_h + panel_h + footer_h), (12, 14, 20))
    draw = ImageDraw.Draw(sheet)

    draw.rectangle([(0, 0), (sheet.width, header_h)], fill=(17, 20, 29))
    draw.text(
        (20, 14),
        f"ASSET FOUNDRY // 2D TURNAROUND SHEET — {manifest.name.upper()} ({manifest.id} v{manifest.version})",
        fill=(226, 232, 240),
    )
    draw.text(
        (20, 38),
        f"MODE: {manifest.mesh_3d.mode.value.upper()}  |  HEIGHT: {manifest.mesh_3d.target_height_m:.2f}m  |  FACING: {manifest.mesh_3d.facing}  |  SEED: {manifest.concept_2d.seed}",
        fill=(148, 163, 184),
    )

    artifacts: dict[str, str] = {}
    for idx, (label, yaw, pitch) in enumerate(view_angles):
        panel = _project_mesh_view(
            scene,
            yaw_deg=yaw,
            pitch_deg=pitch,
            panel_w=panel_w,
            panel_h=panel_h,
            emissive_hex=manifest.mesh_3d.procedural.emissive_color,
        ).convert("RGB")
        pdraw = ImageDraw.Draw(panel)
        pdraw.rectangle([(10, 10), (132, 34)], fill=(15, 23, 42))
        pdraw.text((18, 16), label, fill=(241, 245, 249))
        pdraw.rectangle([(0, 0), (panel_w - 1, panel_h - 1)], outline=(42, 49, 64), width=1)

        sheet.paste(panel, (idx * panel_w, header_h))
        slug = label.split()[0].lower().replace("/", "_")
        view_path = out_dir / f"view_{idx}_{slug}.png"
        panel.save(view_path)
        artifacts[f"view_{idx}"] = str(view_path)

    fy = header_h + panel_h
    draw.rectangle([(0, fy), (sheet.width, fy + footer_h)], fill=(15, 18, 26))
    swatches = [
        ("PRIMARY", manifest.mesh_3d.procedural.primary_color),
        ("SECONDARY", manifest.mesh_3d.procedural.secondary_color),
        ("EMISSIVE", manifest.mesh_3d.procedural.emissive_color),
    ]
    sx = 20
    for s_label, hex_c in swatches:
        draw.rectangle([(sx, fy + 10), (sx + 24, fy + 34)], fill=hex_c, outline=(100, 116, 139))
        draw.text((sx + 32, fy + 15), f"{s_label} {hex_c}", fill=(203, 213, 225))
        sx += 185

    prompt_short = manifest.concept_2d.prompt[:110] + ("..." if len(manifest.concept_2d.prompt) > 110 else "")
    draw.text((sx + 10, fy + 15), f"PROMPT: {prompt_short}", fill=(148, 163, 184))

    sheet_path = out_dir / "turnaround_sheet.png"
    sheet.save(sheet_path)
    artifacts["turnaround_sheet"] = str(sheet_path)
    return artifacts


def call_gemini_image_concept(
    manifest: AssetManifest,
    out_dir: Path,
    api_key: str,
    client: httpx.Client | None = None,
) -> dict[str, str]:
    """Calls Google Gemini Image Generation API to synthesize a 2D turnaround concept sheet."""
    out_dir.mkdir(parents=True, exist_ok=True)
    model = os.getenv("GEMINI_IMAGE_MODEL", "gemini-2.5-flash-image")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    prompt = (
        f"Orthographic 4-view character/asset turnaround sheet (front, side, back, 3/4 view) on clean neutral dark studio "
        f"background, A-pose, consistent proportions, no text overlays: {manifest.concept_2d.prompt}. "
        f"Avoid: {manifest.concept_2d.negative_prompt}."
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseModalities": ["IMAGE", "TEXT"]},
    }
    own_client = client is None
    http = client or httpx.Client(timeout=90.0)
    try:
        resp = http.post(url, params={"key": api_key}, json=payload)
        resp.raise_for_status()
        data = resp.json()
    finally:
        if own_client:
            http.close()

    img_bytes: bytes | None = None
    for cand in data.get("candidates", []):
        for part in cand.get("content", {}).get("parts", []):
            inline = part.get("inlineData") or part.get("inline_data")
            if inline and inline.get("data"):
                img_bytes = base64.b64decode(inline["data"])
                break
        if img_bytes:
            break

    if not img_bytes:
        raise RuntimeError("Gemini Image API returned no inline image data.")

    sheet_path = out_dir / "turnaround_sheet.png"
    sheet_path.write_bytes(img_bytes)
    return {"turnaround_sheet": str(sheet_path), "concept_source": str(sheet_path)}


def call_comfyui_turnaround(
    manifest: AssetManifest,
    out_dir: Path,
    comfy_url: str,
    client: httpx.Client | None = None,
    poll_interval_s: float = 1.0,
    max_polls: int = 120,
) -> dict[str, str]:
    """Submits the bundled SDXL/Flux turnaround workflow to a ComfyUI server and downloads the output PNG."""
    out_dir.mkdir(parents=True, exist_ok=True)
    wf_path = FOUNDRY_ROOT / "specs" / "workflows" / "comfyui_turnaround_sdxl.json"
    workflow = json.loads(wf_path.read_text(encoding="utf-8"))

    # Inject prompt, negative prompt, seed, and resolution into templated nodes
    if "6" in workflow and "inputs" in workflow["6"]:
        workflow["6"]["inputs"]["text"] = f"orthographic 4-view turnaround sheet, {manifest.concept_2d.prompt}"
    if "7" in workflow and "inputs" in workflow["7"]:
        workflow["7"]["inputs"]["text"] = manifest.concept_2d.negative_prompt
    if "3" in workflow and "inputs" in workflow["3"]:
        workflow["3"]["inputs"]["seed"] = manifest.concept_2d.seed

    base = comfy_url.rstrip("/")
    own_client = client is None
    http = client or httpx.Client(timeout=60.0)
    try:
        sub = http.post(f"{base}/prompt", json={"prompt": workflow})
        sub.raise_for_status()
        prompt_id = sub.json()["prompt_id"]

        img_info = None
        for _ in range(max_polls):
            hist = http.get(f"{base}/history/{prompt_id}")
            hist.raise_for_status()
            item = hist.json().get(prompt_id)
            if item and item.get("outputs"):
                for node_out in item["outputs"].values():
                    if node_out.get("images"):
                        img_info = node_out["images"][0]
                        break
                if img_info:
                    break
            time.sleep(poll_interval_s)

        if not img_info:
            raise TimeoutError(f"ComfyUI prompt {prompt_id} did not produce an image within timeout.")

        view = http.get(
            f"{base}/view",
            params={
                "filename": img_info["filename"],
                "subfolder": img_info.get("subfolder", ""),
                "type": img_info.get("type", "output"),
            },
        )
        view.raise_for_status()
        sheet_path = out_dir / "turnaround_sheet.png"
        sheet_path.write_bytes(view.content)
        return {"turnaround_sheet": str(sheet_path), "concept_source": str(sheet_path)}
    finally:
        if own_client:
            http.close()


def run_concept_2d_provider(manifest: AssetManifest, preview_scene: trimesh.Scene, out_dir: Path) -> dict[str, Any]:
    """Dispatches to Reference Upload, ComfyUI, Gemini Image, or Local Orthographic Turnaround."""
    provider_id = manifest.concept_2d.provider

    # 1. Explicit uploaded 2D reference image (auto-slices 4-view sheets into frontal_plate + RGBA cutout)
    if provider_id == "reference_upload" and manifest.concept_2d.reference_image:
        src = Path(manifest.concept_2d.reference_image)
        if not src.is_absolute():
            src = FOUNDRY_ROOT / src
        if src.exists():
            from packages.providers.concept_2d.sheet_slicer import slice_turnaround_sheet

            out_dir.mkdir(parents=True, exist_ok=True)
            dst = out_dir / "turnaround_sheet.png"
            Image.open(src).convert("RGB").save(dst, format="PNG")
            sliced = slice_turnaround_sheet(dst, out_dir)
            artifacts = {"turnaround_sheet": str(dst), **sliced["artifacts"]}
            # Point 2D-to-3D concept_source at the clean single frontal cutout (prevents multi-view fusion!)
            artifacts["concept_source"] = artifacts.get("frontal_plate_rgba") or artifacts.get("frontal_plate") or str(dst)
            return {
                "provider": "reference_upload",
                "note": f"Ingested {src.name} and auto-sliced {sliced['panel_count']} orthographic plates + frontal RGBA cutout.",
                "artifacts": artifacts,
            }

    # 2. Live ComfyUI SDXL / Flux
    if provider_id == "comfyui_sdxl" and os.getenv("COMFYUI_URL"):
        artifacts = call_comfyui_turnaround(manifest, out_dir, os.environ["COMFYUI_URL"])
        return {
            "provider": "comfyui_sdxl",
            "note": f"Rendered live 2D turnaround via ComfyUI ({os.environ['COMFYUI_URL']}).",
            "artifacts": artifacts,
        }

    # 3. Live Gemini Image API
    if provider_id == "gemini_image" and os.getenv("GEMINI_API_KEY"):
        artifacts = call_gemini_image_concept(manifest, out_dir, os.environ["GEMINI_API_KEY"])
        return {
            "provider": "gemini_image",
            "note": "Synthesized live 2D turnaround sheet via Gemini Image API.",
            "artifacts": artifacts,
        }

    # 4. Offline-ready local orthographic turnaround fallback
    fallback_reason = ""
    if provider_id == "comfyui_sdxl":
        fallback_reason = " (COMFYUI_URL unset — fell back to local orthographic turnaround)"
    elif provider_id == "gemini_image":
        fallback_reason = " (GEMINI_API_KEY unset — fell back to local orthographic turnaround)"
    elif provider_id == "reference_upload":
        fallback_reason = " (no uploaded image yet — fell back to local orthographic turnaround)"

    artifacts = generate_turnaround_sheet(manifest, preview_scene, out_dir)
    return {
        "provider": "procedural_turnaround",
        "note": f"Generated orthographic 4-view turnaround sheet locally{fallback_reason}.",
        "artifacts": artifacts,
    }


def register_concept_providers() -> None:
    REGISTRY.register(
        ProviderMeta(
            id="procedural_turnaround",
            kind="concept_2d",
            label="Local Orthographic Turnaround",
            mode="local",
            description="Offline 4-view orthographic concept & silhouette sheet generator.",
        )
    )
    REGISTRY.register(
        ProviderMeta(
            id="reference_upload",
            kind="concept_2d",
            label="Uploaded 2D Concept Image",
            mode="local",
            description="Uses a user-uploaded PNG/JPG concept sketch or turnaround sheet.",
        )
    )
    REGISTRY.register(
        ProviderMeta(
            id="comfyui_sdxl",
            kind="concept_2d",
            label="ComfyUI Multi-View SDXL / Flux",
            mode="local",
            description="Submits specs/workflows/comfyui_turnaround_sdxl.json to a live ComfyUI server.",
            requires_env=["COMFYUI_URL"],
        )
    )
    REGISTRY.register(
        ProviderMeta(
            id="gemini_image",
            kind="concept_2d",
            label="Gemini Image Concept Generator",
            mode="api",
            description="Generates 2D concept turnaround sheets via Google Gemini Image API.",
            requires_env=["GEMINI_API_KEY"],
        )
    )
