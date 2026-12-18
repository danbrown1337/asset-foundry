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


def _remove_floating_islands(mesh: trimesh.Trimesh, min_face_ratio: float = 0.008) -> trimesh.Trimesh:
    """Removes truly spatially disconnected neural floating debris while preserving all UV seams intact."""
    if len(mesh.faces) < 100:
        return mesh
    # Weld vertices spatially (ignoring UV seam splits) to find true 3D connected components
    welded = trimesh.Trimesh(vertices=mesh.vertices.copy(), faces=mesh.faces.copy(), process=True)
    # Build face adjacency on the spatially welded mesh
    from scipy.sparse import csr_matrix
    from scipy.sparse.csgraph import connected_components

    n_faces = len(mesh.faces)
    # Map original vertex positions to quantized spatial IDs (tolerance 1e-4)
    q = np.round(mesh.vertices * 10000.0).astype(np.int64)
    _, spatial_vid = np.unique(q, axis=0, return_inverse=True)
    sf = spatial_vid[mesh.faces]  # (F, 3)

    # Connect faces that share at least one spatially identical vertex
    n_sverts = int(spatial_vid.max()) + 1
    rows = np.repeat(np.arange(n_faces), 3)
    cols = sf.reshape(-1)
    fv = csr_matrix((np.ones(len(rows), dtype=np.int8), (rows, cols)), shape=(n_faces, n_sverts))
    adj = fv @ fv.T
    n_comp, labels = connected_components(adj, directed=False)
    if n_comp <= 1:
        return mesh

    counts = np.bincount(labels)
    thresh = max(24, int(n_faces * min_face_ratio))
    keep_comp = np.where(counts >= thresh)[0]
    if len(keep_comp) == 0:
        keep_comp = np.array([int(np.argmax(counts))])
    if len(keep_comp) == n_comp:
        return mesh

    keep_mask = np.isin(labels, keep_comp)
    sub = mesh.submesh([np.where(keep_mask)[0]], append=True, repair=False)
    return sub if isinstance(sub, trimesh.Trimesh) else mesh


def _normalize_external_scene(
    scene: trimesh.Scene,
    manifest: AssetManifest,
    from_tripo_fbx: bool = False,
) -> trimesh.Scene:
    """Cleans floating debris, aligns to Y-up / -Z forward, and clamps to exact target_height_m & pivot."""
    import math

    # Tripo FBX -> assimp GLB outputs Z-up with front facing +X; rotate to Y-up, -Z forward
    pre_rot = np.eye(4)
    if from_tripo_fbx:
        rx = trimesh.transformations.rotation_matrix(math.radians(-90.0), [1, 0, 0])
        ry = trimesh.transformations.rotation_matrix(math.radians(90.0), [0, 1, 0])
        pre_rot = ry @ rx

    cleaned_geoms: list[tuple[str, trimesh.Trimesh]] = []
    for name, geom in scene.geometry.items():
        if not isinstance(geom, trimesh.Trimesh) or len(geom.faces) == 0:
            continue
        m = _remove_floating_islands(geom.copy())
        if from_tripo_fbx:
            m.apply_transform(pre_rot)
        cleaned_geoms.append((name, m))

    if not cleaned_geoms:
        return scene

    all_v = np.vstack([m.vertices for _, m in cleaned_geoms])
    bmin, bmax = all_v.min(axis=0), all_v.max(axis=0)
    cur_h = float(max(bmax[1] - bmin[1], 1e-4))
    scale = manifest.mesh_3d.target_height_m / cur_h
    cx = float((bmin[0] + bmax[0]) * 0.5)
    cz = float((bmin[2] + bmax[2]) * 0.5)
    py = float((bmin[1] + bmax[1]) * 0.5) if manifest.mesh_3d.pivot == "center" else float(bmin[1])

    out = trimesh.Scene()
    for name, m in cleaned_geoms:
        m.apply_translation((-cx, -py, -cz))
        m.apply_scale(scale)
        out.add_geometry(m, node_name=f"ai_{name}", geom_name=f"ai_{name}")
    return out


def _detect_side_plate_facing(side_image: Path) -> str:
    """Estimates whether a side profile plate faces 'left' or 'right' using lower-foot toe protrusion."""
    from PIL import Image

    arr = np.asarray(Image.open(side_image).convert("RGB"), dtype=np.float32)
    h, w, _ = arr.shape
    bg = np.median(arr[:12, :12].reshape(-1, 3), axis=0)
    mask = np.linalg.norm(arr - bg[None, None, :], axis=-1) > 18.0
    # Compare horizontal center-of-mass of feet (bottom 12%) vs torso (middle 40-70%)
    torso_xs = np.where(mask[int(h * 0.30) : int(h * 0.65), :])[1]
    feet_xs = np.where(mask[int(h * 0.86) :, :])[1]
    if len(torso_xs) > 10 and len(feet_xs) > 10:
        return "right" if float(np.mean(feet_xs)) >= float(np.mean(torso_xs)) else "left"
    return "right"


def _convert_fbx_to_glb_if_needed(raw_bytes: bytes, out_dir: Path) -> tuple[Path, bool]:
    """Saves native Tripo output (FBX 7.4 quad or GLB) and converts FBX -> GLB via assimp when needed."""
    import shutil
    import subprocess

    if raw_bytes[:4] == b"glTF":
        glb_path = out_dir / "tripo_raw.glb"
        glb_path.write_bytes(raw_bytes)
        return glb_path, False

    if raw_bytes[:4] == b"Kayd":
        fbx_path = out_dir / "tripo_quad.fbx"
        fbx_path.write_bytes(raw_bytes)
        glb_path = out_dir / "tripo_raw.glb"
        assimp_bin = shutil.which("assimp")
        if not assimp_bin:
            raise RuntimeError("Tripo returned Kaydara FBX (quad=True) but `assimp` is not installed.")
        subprocess.run([assimp_bin, "export", str(fbx_path), str(glb_path), "-fglb2"], check=True, capture_output=True)
        return glb_path, True

    # Unknown binary: write as glb and let trimesh try
    glb_path = out_dir / "tripo_raw.glb"
    glb_path.write_bytes(raw_bytes)
    return glb_path, False


def assemble_hybrid_kitbash(
    ai_scene: trimesh.Scene,
    procedural_scene: trimesh.Scene,
    manifest: AssetManifest,
    from_tripo_fbx: bool = False,
) -> trimesh.Scene:
    """Combines an AI organic base mesh with procedural hard-surface armor & emissive rune attachments."""
    normalized_ai = _normalize_external_scene(ai_scene, manifest, from_tripo_fbx=from_tripo_fbx)
    merged = trimesh.Scene()
    for name, geom in normalized_ai.geometry.items():
        merged.add_geometry(geom.copy(), node_name=name, geom_name=name)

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
    model_version: str = "v3.1-20260211",
    geometry_quality: str = "detailed",
    texture_quality: str = "detailed",
    force_refresh: bool = False,
    client: httpx.Client | None = None,
    poll_interval_s: float = 3.0,
    max_polls: int = 160,
) -> Path:
    """Calls Tripo3D OpenAPI v2 with v3.1 Ultra (detailed geo + detailed PBR + Front+Back multiview + quad)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    cached_raw = out_dir / "tripo_raw.glb"
    meta_file = out_dir / "tripo_task_meta.json"
    if not force_refresh and cached_raw.exists() and cached_raw.stat().st_size > 10240 and cached_raw.read_bytes()[:4] == b"glTF":
        # Reuse cached file only if it already matches requested model_version (or was created offline/mocked)
        if not meta_file.exists():
            return cached_raw
        try:
            prev_meta = json.loads(meta_file.read_text(encoding="utf-8"))
            if prev_meta.get("requested_model_version") == model_version:
                return cached_raw
        except Exception:
            return cached_raw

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
        use_multiview = back_image is not None and back_image.exists()
        quality_opts: dict[str, Any] = {
            "model_version": model_version,
            "pbr": True,
            "texture": True,
            "quad": quad,
            "geometry_quality": geometry_quality,
            "texture_quality": texture_quality,
            "texture_alignment": "original_image",
        }
        if use_multiview:
            back_tok = _upload(back_image)  # type: ignore[arg-type]
            # Use clean Front + Back [front, {}, back, {}] to lock back silhouette with zero side-profile distortion
            mv_payload: dict[str, Any] = {
                "type": "multiview_to_model",
                "files": [
                    {"type": "png", "file_token": front_tok},
                    {},
                    {"type": "png", "file_token": back_tok},
                    {},
                ],
                **quality_opts,
            }
            create = http.post("https://api.tripo3d.ai/v2/openapi/task", headers=headers, json=mv_payload)
            if create.is_error:
                single_payload: dict[str, Any] = {
                    "type": "image_to_model",
                    "file": {"type": "png", "file_token": front_tok},
                    **quality_opts,
                }
                create = http.post("https://api.tripo3d.ai/v2/openapi/task", headers=headers, json=single_payload)
        else:
            single_payload = {
                "type": "image_to_model",
                "file": {"type": "png", "file_token": front_tok},
                **quality_opts,
            }
            create = http.post("https://api.tripo3d.ai/v2/openapi/task", headers=headers, json=single_payload)

        if create.is_error:
            raise RuntimeError(f"Tripo task creation failed ({create.status_code}): {create.text}")
        task_id = create.json()["data"]["task_id"]

        glb_url: str | None = None
        render_url: str | None = None
        data: dict[str, Any] = {}
        for _ in range(max_polls):
            poll = http.get(f"https://api.tripo3d.ai/v2/openapi/task/{task_id}", headers=headers)
            if poll.is_error:
                raise RuntimeError(f"Tripo poll failed ({poll.status_code}): {poll.text}")
            data = poll.json().get("data", {})
            status = data.get("status")
            if status == "success":
                out = data.get("output", {})
                glb_url = out.get("pbr_model") or out.get("model") or out.get("base_model")
                render_url = out.get("rendered_image")
                break
            if status in ("failed", "cancelled", "unknown"):
                raise RuntimeError(f"Tripo task {task_id} failed: {data}")
            time.sleep(poll_interval_s)

        if not glb_url:
            raise TimeoutError(f"Tripo task {task_id} timed out.")

        dl = http.get(glb_url, follow_redirects=True)
        if dl.is_error:
            raise RuntimeError(f"Tripo GLB download failed ({dl.status_code}) from {glb_url.split('?')[0]}")
        out_path, converted_fbx = _convert_fbx_to_glb_if_needed(dl.content, out_dir)

        render_path_str = None
        if render_url:
            try:
                r_img = http.get(render_url, follow_redirects=True)
                if not r_img.is_error:
                    rp = out_dir / "tripo_render.webp"
                    rp.write_bytes(r_img.content)
                    render_path_str = str(rp)
            except Exception:
                pass

        meta_file.write_text(
            json.dumps(
                {
                    "task_id": task_id,
                    "requested_model_version": model_version,
                    "actual_model_version": data.get("input", {}).get("model_version"),
                    "geometry_quality": geometry_quality,
                    "texture_quality": texture_quality,
                    "used_multiview": use_multiview,
                    "quad": quad,
                    "converted_from_fbx": converted_fbx,
                    "task_type": data.get("type"),
                    "output_keys": list(data.get("output", {}).keys()),
                    "rendered_image": render_path_str,
                    "download_bytes": len(dl.content),
                },
                indent=2,
                default=str,
            ),
            encoding="utf-8",
        )
        return out_path
    finally:
        if own_client:
            http.close()


def call_tripo_rig_model(
    original_model_task_id: str,
    out_dir: Path,
    api_key: str,
    spec: str = "mixamo",
    out_format: str = "fbx",
    model_version: str = "v3.0-20260909",
    rig_type: str = "biped",
    client: httpx.Client | None = None,
    poll_interval_s: float = 3.0,
    max_polls: int = 120,
) -> dict[str, Any]:
    """Calls Tripo3D OpenAPI v2 animate_rig (Mixamo/Blender humanoid skeleton) on an existing Tripo task_id."""
    out_dir.mkdir(parents=True, exist_ok=True)
    ext = "fbx" if out_format == "fbx" else "glb"
    cached_rig = out_dir / f"rigged_{spec}.{ext}"
    rig_meta_path = out_dir / f"rigged_{spec}_meta.json"
    if cached_rig.exists() and cached_rig.stat().st_size > 10240 and rig_meta_path.exists():
        return json.loads(rig_meta_path.read_text(encoding="utf-8"))

    headers = {"Authorization": f"Bearer {api_key}"}
    own_client = client is None
    http = client or httpx.Client(timeout=120.0)
    try:
        payload: dict[str, Any] = {
            "type": "animate_rig",
            "original_model_task_id": original_model_task_id,
            "model_version": model_version,
            "rig_type": rig_type,
            "spec": spec,
            "out_format": out_format,
        }
        create = http.post("https://api.tripo3d.ai/v2/openapi/task", headers=headers, json=payload)
        if create.is_error:
            # Retry without model_version if v2 endpoint expects default rig model
            payload.pop("model_version", None)
            create = http.post("https://api.tripo3d.ai/v2/openapi/task", headers=headers, json=payload)
        if create.is_error:
            raise RuntimeError(f"Tripo animate_rig creation failed ({create.status_code}): {create.text}")
        rig_task_id = create.json()["data"]["task_id"]

        model_url: str | None = None
        data: dict[str, Any] = {}
        for _ in range(max_polls):
            poll = http.get(f"https://api.tripo3d.ai/v2/openapi/task/{rig_task_id}", headers=headers)
            if poll.is_error:
                raise RuntimeError(f"Tripo rig poll failed ({poll.status_code}): {poll.text}")
            data = poll.json().get("data", {})
            status = data.get("status")
            if status == "success":
                out = data.get("output", {})
                model_url = out.get("model") or out.get("model_url") or out.get("pbr_model")
                break
            if status in ("failed", "cancelled", "unknown"):
                raise RuntimeError(f"Tripo rig task {rig_task_id} failed: {data}")
            time.sleep(poll_interval_s)

        if not model_url:
            raise TimeoutError(f"Tripo rig task {rig_task_id} timed out.")

        dl = http.get(model_url, follow_redirects=True)
        if dl.is_error:
            raise RuntimeError(f"Tripo rigged model download failed ({dl.status_code})")

        cached_rig.write_bytes(dl.content)
        glb_path_str = str(cached_rig) if ext == "glb" else None
        if ext == "fbx":
            import shutil
            import subprocess

            assimp_bin = shutil.which("assimp")
            if assimp_bin:
                glb_out = out_dir / f"rigged_{spec}.glb"
                subprocess.run([assimp_bin, "export", str(cached_rig), str(glb_out), "-fglb2"], check=True, capture_output=True)
                glb_path_str = str(glb_out)

        meta = {
            "rig_task_id": rig_task_id,
            "original_model_task_id": original_model_task_id,
            "spec": spec,
            "rig_type": rig_type,
            "model_version": data.get("input", {}).get("model_version") or model_version,
            "rigged_path": str(cached_rig),
            "rigged_glb_path": glb_path_str,
            "bytes": len(dl.content),
        }
        rig_meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
        return meta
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


def call_local_gpu_worker(
    concept_image: Path,
    out_dir: Path,
    worker_url: str,
    side_image: Path | None = None,
    back_image: Path | None = None,
    quad: bool = True,
    client: httpx.Client | None = None,
) -> Path:
    """Calls a self-hosted Asset Foundry local GPU worker (TRELLIS.2 / Hunyuan3D 2.0/2.1)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    files: dict[str, Any] = {"front": (concept_image.name, concept_image.read_bytes(), "image/png")}
    if side_image and side_image.exists():
        files["side"] = (side_image.name, side_image.read_bytes(), "image/png")
    if back_image and back_image.exists():
        files["back"] = (back_image.name, back_image.read_bytes(), "image/png")
    own_client = client is None
    http = client or httpx.Client(timeout=300.0)
    try:
        resp = http.post(f"{worker_url.rstrip('/')}/generate", files=files, data={"quad": str(quad).lower()})
        resp.raise_for_status()
        out_path = out_dir / "local_gpu_raw.glb"
        out_path.write_bytes(resp.content)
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
        elif ai_provider == "local_gpu_worker" and os.getenv("LOCAL_GPU_URL"):
            ai_glb_path = call_local_gpu_worker(
                concept_image,
                out_dir,
                os.environ["LOCAL_GPU_URL"],
                side_image=side_image,
                back_image=back_image,
                quad=manifest.mesh_3d.film_subdiv_ready,
            )
            ai_backend_live = True

    if ai_glb_path is not None and ai_glb_path.exists():
        loaded = trimesh.load(ai_glb_path, force="scene")
        ai_scene = loaded if isinstance(loaded, trimesh.Scene) else trimesh.Scene(loaded)
        from_tripo_fbx = (out_dir / "tripo_quad.fbx").exists()
        # Keep cinematic_1928 neural sculpts clean (export rigid procedural props as sidecars instead of overlapping)
        if mode == GenerationMode.HYBRID and manifest.mesh_3d.procedural.archetype != "cinematic_1928":
            scene = assemble_hybrid_kitbash(ai_scene, proc_scene, manifest, from_tripo_fbx=from_tripo_fbx)
        else:
            scene = _normalize_external_scene(ai_scene, manifest, from_tripo_fbx=from_tripo_fbx)
        verts = sum(len(g.vertices) for g in scene.geometry.values() if isinstance(g, trimesh.Trimesh))
        tris = sum(len(g.faces) for g in scene.geometry.values() if isinstance(g, trimesh.Trimesh))
        stats = {
            **proc_stats,
            "vertices": verts,
            "triangles": tris,
            "parts": list(scene.geometry.keys()),
            "raw_ai_glb": str(ai_glb_path),
            "tripo_quad_fbx": str(out_dir / "tripo_quad.fbx") if from_tripo_fbx else None,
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
            id="local_gpu_worker",
            kind="mesh_3d",
            label="Local Home GPU (TRELLIS.2 / Hunyuan3D)",
            mode="local",
            description="Self-hosted 16GB/24GB+ NVIDIA GPU worker (workers/local_gpu/server.py) for $0/asset generation.",
            requires_env=["LOCAL_GPU_URL"],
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
