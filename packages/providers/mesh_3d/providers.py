"""Hybrid 2D-to-3D Mesh Synthesis Providers (Procedural + Live Meshy, Tripo, ComfyUI Hunyuan3D + Hybrid Kitbash)."""

from __future__ import annotations

import base64
import json
import os
import time
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import trimesh

from packages.core.registry import REGISTRY, ProviderMeta
from packages.core.schema import AssetManifest, GenerationMode
from packages.core.storage import FOUNDRY_ROOT
from packages.providers.procedural_bpy.generator import generate_procedural_scene


def _image_to_data_uri(image_path: Path) -> str:
    raw = image_path.read_bytes()
    b64 = base64.b64encode(raw).decode("ascii")
    mime = "image/jpeg" if image_path.suffix.lower() in (".jpg", ".jpeg") else "image/png"
    return f"data:{mime};base64,{b64}"


def _normalize_external_scene(scene: trimesh.Scene, manifest: AssetManifest) -> trimesh.Scene:
    """Normalizes any external AI-generated GLB to target_height_m and requested pivot."""
    bounds = scene.bounds
    if bounds is None:
        return scene
    bmin, bmax = bounds[0], bounds[1]
    cur_h = float(max(bmax[1] - bmin[1], 1e-4))
    scale = manifest.mesh_3d.target_height_m / cur_h
    cx = float((bmin[0] + bmax[0]) * 0.5)
    cz = float((bmin[2] + bmax[2]) * 0.5)
    py = float((bmin[1] + bmax[1]) * 0.5) if manifest.mesh_3d.pivot == "center" else float(bmin[1])

    out = trimesh.Scene()
    for name, geom in scene.geometry.items():
        if not isinstance(geom, trimesh.Trimesh):
            continue
        m = geom.copy()
        m.apply_translation((-cx, -py, -cz))
        m.apply_scale(scale)
        out.add_geometry(m, node_name=f"ai_{name}", geom_name=f"ai_{name}")
    return out


def assemble_hybrid_kitbash(
    ai_scene: trimesh.Scene,
    procedural_scene: trimesh.Scene,
    manifest: AssetManifest,
) -> trimesh.Scene:
    """Combines an AI organic base mesh with procedural hard-surface armor & emissive rune attachments."""
    normalized_ai = _normalize_external_scene(ai_scene, manifest)
    merged = trimesh.Scene()
    for name, geom in normalized_ai.geometry.items():
        merged.add_geometry(geom.copy(), node_name=name, geom_name=name)

    # Layer procedural hard-surface attachments (armor_secondary + emissive_runes) onto the AI mesh
    for attach_key in ("armor_secondary", "emissive_runes"):
        if attach_key in procedural_scene.geometry:
            merged.add_geometry(
                procedural_scene.geometry[attach_key].copy(),
                node_name=f"kitbash_{attach_key}",
                geom_name=f"kitbash_{attach_key}",
            )
    return merged


def call_meshy_image_to_3d(
    concept_image: Path,
    out_dir: Path,
    api_key: str,
    client: httpx.Client | None = None,
    poll_interval_s: float = 3.0,
    max_polls: int = 120,
) -> Path:
    """Calls Meshy Image-to-3D API v1, polls until SUCCEEDED, and downloads the resulting .glb."""
    out_dir.mkdir(parents=True, exist_ok=True)
    headers = {"Authorization": f"Bearer {api_key}"}
    payload = {
        "image_url": _image_to_data_uri(concept_image),
        "enable_pbr": True,
        "should_remesh": True,
        "should_texture": True,
    }
    own_client = client is None
    http = client or httpx.Client(timeout=90.0)
    try:
        create = http.post("https://api.meshy.ai/openapi/v1/image-to-3d", headers=headers, json=payload)
        create.raise_for_status()
        task_id = create.json()["result"]

        glb_url: str | None = None
        for _ in range(max_polls):
            poll = http.get(f"https://api.meshy.ai/openapi/v1/image-to-3d/{task_id}", headers=headers)
            poll.raise_for_status()
            body = poll.json()
            status = body.get("status")
            if status == "SUCCEEDED":
                glb_url = body.get("model_urls", {}).get("glb")
                break
            if status in ("FAILED", "CANCELED"):
                raise RuntimeError(f"Meshy task {task_id} failed: {body.get('task_error')}")
            time.sleep(poll_interval_s)

        if not glb_url:
            raise TimeoutError(f"Meshy task {task_id} timed out without a GLB URL.")

        dl = http.get(glb_url)
        dl.raise_for_status()
        out_path = out_dir / "meshy_raw.glb"
        out_path.write_bytes(dl.content)
        return out_path
    finally:
        if own_client:
            http.close()


def call_tripo_image_to_3d(
    concept_image: Path,
    out_dir: Path,
    api_key: str,
    side_image: Path | None = None,
    back_image: Path | None = None,
    quad: bool = True,
    client: httpx.Client | None = None,
    poll_interval_s: float = 3.0,
    max_polls: int = 120,
) -> Path:
    """Calls Tripo3D OpenAPI v2 (multiview_to_model when front+side+back plates exist, else image_to_model)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    headers = {"Authorization": f"Bearer {api_key}"}
    own_client = client is None
    http = client or httpx.Client(timeout=120.0)

    def _upload(img_path: Path) -> str:
        up = http.post(
            "https://api.tripo3d.ai/v2/openapi/upload",
            headers=headers,
            files={"file": (img_path.name, img_path.read_bytes(), "image/png")},
        )
        if up.is_error:
            raise RuntimeError(f"Tripo upload failed ({up.status_code}): {up.text}")
        return up.json()["data"]["image_token"]

    try:
        front_tok = _upload(concept_image)
        use_multiview = (
            side_image is not None
            and back_image is not None
            and side_image.exists()
            and back_image.exists()
        )
        if use_multiview:
            side_tok = _upload(side_image)  # type: ignore[arg-type]
            back_tok = _upload(back_image)  # type: ignore[arg-type]
            # Tripo multiview_to_model expects [front, left, back, right]
            mv_payload: dict[str, Any] = {
                "type": "multiview_to_model",
                "files": [
                    {"type": "png", "file_token": front_tok},
                    {"type": "png", "file_token": side_tok},
                    {"type": "png", "file_token": back_tok},
                    {},
                ],
                "pbr": True,
                "texture": True,
                "quad": quad,
            }
            create = http.post("https://api.tripo3d.ai/v2/openapi/task", headers=headers, json=mv_payload)
            if create.is_error:
                # Fallback to single-view image_to_model if account/model rejects multiview parameters
                single_payload: dict[str, Any] = {
                    "type": "image_to_model",
                    "file": {"type": "png", "file_token": front_tok},
                    "pbr": True,
                    "texture": True,
                    "quad": quad,
                }
                create = http.post("https://api.tripo3d.ai/v2/openapi/task", headers=headers, json=single_payload)
        else:
            single_payload = {
                "type": "image_to_model",
                "file": {"type": "png", "file_token": front_tok},
                "pbr": True,
                "texture": True,
                "quad": quad,
            }
            create = http.post("https://api.tripo3d.ai/v2/openapi/task", headers=headers, json=single_payload)

        if create.is_error:
            raise RuntimeError(f"Tripo task creation failed ({create.status_code}): {create.text}")
        task_id = create.json()["data"]["task_id"]

        glb_url: str | None = None
        for _ in range(max_polls):
            poll = http.get(f"https://api.tripo3d.ai/v2/openapi/task/{task_id}", headers=headers)
            if poll.is_error:
                raise RuntimeError(f"Tripo poll failed ({poll.status_code}): {poll.text}")
            data = poll.json().get("data", {})
            status = data.get("status")
            if status == "success":
                out = data.get("output", {})
                glb_url = out.get("pbr_model") or out.get("model") or out.get("base_model")
                break
            if status in ("failed", "cancelled", "unknown"):
                raise RuntimeError(f"Tripo task {task_id} failed: {data}")
            time.sleep(poll_interval_s)

        if not glb_url:
            raise TimeoutError(f"Tripo task {task_id} timed out.")

        dl = http.get(glb_url, follow_redirects=True)
        if dl.is_error:
            raise RuntimeError(f"Tripo GLB download failed ({dl.status_code}) from {glb_url.split('?')[0]}")
        out_path = out_dir / "tripo_raw.glb"
        out_path.write_bytes(dl.content)
        return out_path
    finally:
        if own_client:
            http.close()


def call_comfyui_hunyuan3d(
    concept_image: Path,
    out_dir: Path,
    comfy_url: str,
    client: httpx.Client | None = None,
    poll_interval_s: float = 2.0,
    max_polls: int = 150,
) -> Path:
    """Uploads 2D turnaround to ComfyUI, submits specs/workflows/comfyui_hunyuan3d.json, and downloads GLB."""
    out_dir.mkdir(parents=True, exist_ok=True)
    wf_path = FOUNDRY_ROOT / "specs" / "workflows" / "comfyui_hunyuan3d.json"
    workflow = json.loads(wf_path.read_text(encoding="utf-8"))
    base = comfy_url.rstrip("/")

    own_client = client is None
    http = client or httpx.Client(timeout=90.0)
    try:
        up = http.post(
            f"{base}/upload/image",
            files={"image": (concept_image.name, concept_image.read_bytes(), "image/png")},
        )
        up.raise_for_status()
        uploaded_name = up.json()["name"]
        if "1" in workflow and "inputs" in workflow["1"]:
            workflow["1"]["inputs"]["image"] = uploaded_name

        sub = http.post(f"{base}/prompt", json={"prompt": workflow})
        sub.raise_for_status()
        prompt_id = sub.json()["prompt_id"]

        mesh_info = None
        for _ in range(max_polls):
            hist = http.get(f"{base}/history/{prompt_id}")
            hist.raise_for_status()
            item = hist.json().get(prompt_id)
            if item and item.get("outputs"):
                for node_out in item["outputs"].values():
                    candidates = node_out.get("3d") or node_out.get("meshes") or node_out.get("files") or []
                    if candidates:
                        mesh_info = candidates[0]
                        break
                if mesh_info:
                    break
            time.sleep(poll_interval_s)

        if not mesh_info:
            raise TimeoutError(f"ComfyUI Hunyuan3D prompt {prompt_id} produced no 3D mesh output.")

        dl = http.get(
            f"{base}/view",
            params={
                "filename": mesh_info["filename"],
                "subfolder": mesh_info.get("subfolder", ""),
                "type": mesh_info.get("type", "output"),
            },
        )
        dl.raise_for_status()
        out_path = out_dir / "hunyuan3d_raw.glb"
        out_path.write_bytes(dl.content)
        return out_path
    finally:
        if own_client:
            http.close()


def synthesize_3d_master(
    manifest: AssetManifest,
    out_dir: Path,
    pbr_maps: dict[str, str] | None = None,
    concept_image: Path | None = None,
    side_image: Path | None = None,
    back_image: Path | None = None,
) -> tuple[trimesh.Scene, dict[str, Any]]:
    """Executes Procedural, live AI 2D-to-3D, or Hybrid Kitbash 3D master mesh synthesis."""
    out_dir.mkdir(parents=True, exist_ok=True)
    mode = manifest.mesh_3d.mode
    ai_provider = manifest.mesh_3d.ai_provider

    proc_scene, proc_stats = generate_procedural_scene(manifest, pbr_maps=pbr_maps)
    ai_glb_path: Path | None = None
    ai_backend_live = False

    if mode in (GenerationMode.AI, GenerationMode.HYBRID) and concept_image and concept_image.exists():
        if ai_provider == "meshy_api" and os.getenv("MESHY_API_KEY"):
            ai_glb_path = call_meshy_image_to_3d(concept_image, out_dir, os.environ["MESHY_API_KEY"])
            ai_backend_live = True
        elif ai_provider == "tripo_api" and os.getenv("TRIPO_API_KEY"):
            ai_glb_path = call_tripo_image_to_3d(
                concept_image,
                out_dir,
                os.environ["TRIPO_API_KEY"],
                side_image=side_image,
                back_image=back_image,
                quad=manifest.mesh_3d.film_subdiv_ready,
            )
            ai_backend_live = True
        elif ai_provider == "comfyui_hunyuan3d" and os.getenv("COMFYUI_URL"):
            ai_glb_path = call_comfyui_hunyuan3d(concept_image, out_dir, os.environ["COMFYUI_URL"])
            ai_backend_live = True

    if ai_glb_path is not None and ai_glb_path.exists():
        loaded = trimesh.load(ai_glb_path, force="scene")
        ai_scene = loaded if isinstance(loaded, trimesh.Scene) else trimesh.Scene(loaded)
        if mode == GenerationMode.HYBRID:
            scene = assemble_hybrid_kitbash(ai_scene, proc_scene, manifest)
            # Also attach detached rigid character props (spectacles, watch chain, wristwatch, locket)
            for k, g in proc_scene.geometry.items():
                if k.startswith("prop_") and k not in scene.geometry:
                    scene.add_geometry(g.copy(), node_name=k, geom_name=k)
        else:
            scene = _normalize_external_scene(ai_scene, manifest)
        verts = sum(len(g.vertices) for g in scene.geometry.values() if isinstance(g, trimesh.Trimesh))
        tris = sum(len(g.faces) for g in scene.geometry.values() if isinstance(g, trimesh.Trimesh))
        stats = {
            **proc_stats,
            "vertices": verts,
            "triangles": tris,
            "parts": list(scene.geometry.keys()),
        }
    else:
        scene = proc_scene
        stats = proc_stats

    master_glb = out_dir / f"{manifest.id}_master.glb"
    scene.export(master_glb)

    stats["generation_mode"] = mode.value
    stats["ai_provider"] = ai_provider
    stats["ai_backend_live"] = ai_backend_live
    stats["master_glb"] = str(master_glb)
    return scene, stats


def register_mesh_providers() -> None:
    REGISTRY.register(
        ProviderMeta(
            id="local_stub",
            kind="mesh_3d",
            label="Offline Procedural / Hybrid Engine",
            mode="local",
            description="Deterministic parametric character, weapon, and architectural prop synthesis (zero API keys).",
        )
    )
    REGISTRY.register(
        ProviderMeta(
            id="comfyui_hunyuan3d",
            kind="mesh_3d",
            label="ComfyUI Hunyuan3D / Trellis (Local GPU)",
            mode="local",
            description="Open-weights multi-view 2D-to-3D organic mesh synthesis via ComfyUI.",
            requires_env=["COMFYUI_URL"],
        )
    )
    REGISTRY.register(
        ProviderMeta(
            id="meshy_api",
            kind="mesh_3d",
            label="Meshy Image-to-3D API",
            mode="api",
            description="Cloud 2D-to-3D mesh + PBR generation via Meshy REST API.",
            requires_env=["MESHY_API_KEY"],
        )
    )
    REGISTRY.register(
        ProviderMeta(
            id="tripo_api",
            kind="mesh_3d",
            label="Tripo3D Multi-View & Quad API",
            mode="api",
            description="Cloud multi-view 2D-to-3D neural sculpting, quad retopo & PBR baking via Tripo3D API.",
            requires_env=["TRIPO_API_KEY"],
        )
    )
