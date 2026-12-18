"""FastAPI control plane for Asset Foundry Interactive Studio."""

from __future__ import annotations

import asyncio
import json
import mimetypes
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from packages.blender_workers.runner import find_blender_binary
from packages.core.dag import PipelineRunner
from packages.core.registry import REGISTRY
from packages.core.schema import AssetManifest, StageName
from packages.core.storage import (
    FOUNDRY_ROOT,
    REGISTRY_DIR,
    ensure_workspace_dirs,
    list_manifests,
    load_manifest,
    publish_build,
    save_manifest,
)

ensure_workspace_dirs()

app = FastAPI(
    title="Asset Foundry Studio API",
    version="0.1.0",
    description="Hybrid AI + Procedural 2D-to-3D Asset Creation Engine for Games & Film",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

runner = PipelineRunner()


class ConnectionManager:
    def __init__(self) -> None:
        self.active: set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.active.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self.active.discard(ws)

    async def broadcast(self, message: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        payload = json.dumps(message)
        for ws in list(self.active):
            try:
                await ws.send_text(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.active.discard(ws)


ws_manager = ConnectionManager()


class BuildRequest(BaseModel):
    from_stage: StageName | None = None
    force_rebuild: bool = False


def _published_versions(asset_id: str) -> list[str]:
    base = REGISTRY_DIR / asset_id
    if not base.exists():
        return []
    return sorted(p.name for p in base.iterdir() if p.is_dir() and (p / "package.json").exists())


@app.get("/api/health")
def health() -> dict[str, Any]:
    blender = find_blender_binary()
    return {
        "status": "ok",
        "version": "0.1.0",
        "blender_available": blender is not None,
        "blender_path": blender,
        "providers": REGISTRY.list_by_kind(),
    }


@app.get("/api/assets")
def get_assets() -> list[dict[str, Any]]:
    items = []
    for manifest in list_manifests():
        latest = runner.get_latest_build(manifest.id)
        items.append(
            {
                "manifest": manifest.model_dump(),
                "latest_build": latest.model_dump() if latest else None,
                "published_versions": _published_versions(manifest.id),
            }
        )
    return items


@app.get("/api/assets/{asset_id}")
def get_asset(asset_id: str) -> dict[str, Any]:
    try:
        manifest = load_manifest(asset_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    latest = runner.get_latest_build(asset_id)
    return {
        "manifest": manifest.model_dump(),
        "latest_build": latest.model_dump() if latest else None,
        "published_versions": _published_versions(asset_id),
    }


@app.post("/api/assets")
def create_asset(manifest: AssetManifest) -> dict[str, Any]:
    save_manifest(manifest)
    return {"manifest": manifest.model_dump(), "saved": True}


@app.put("/api/assets/{asset_id}")
def update_asset(asset_id: str, manifest: AssetManifest) -> dict[str, Any]:
    if manifest.id != asset_id:
        raise HTTPException(status_code=400, detail="Manifest ID must match URL asset_id.")
    save_manifest(manifest)
    return {"manifest": manifest.model_dump(), "saved": True}


@app.post("/api/assets/{asset_id}/build")
async def build_asset(asset_id: str, req: BuildRequest) -> dict[str, Any]:
    try:
        manifest = load_manifest(asset_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    loop = asyncio.get_running_loop()

    def _on_progress(event: dict[str, Any]) -> None:
        asyncio.run_coroutine_threadsafe(ws_manager.broadcast(event), loop)

    record = await asyncio.to_thread(
        runner.run,
        manifest,
        req.from_stage,
        req.force_rebuild,
        _on_progress,
    )
    return record.model_dump()


@app.post("/api/assets/{asset_id}/publish")
def publish_asset(asset_id: str) -> dict[str, Any]:
    try:
        manifest = load_manifest(asset_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    latest = runner.get_latest_build(asset_id)
    if latest is None:
        raise HTTPException(status_code=400, detail="Asset has no completed build yet. Build it first.")
    meta = publish_build(manifest, latest.outputs)
    return {"published": True, "package": meta, "published_versions": _published_versions(asset_id)}


@app.post("/api/assets/{asset_id}/concept-upload")
async def upload_concept_image(asset_id: str, file: UploadFile = File(...)) -> dict[str, Any]:
    try:
        manifest = load_manifest(asset_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    suffix = Path(file.filename or "concept.png").suffix.lower()
    if suffix not in (".png", ".jpg", ".jpeg", ".webp"):
        raise HTTPException(status_code=400, detail="Only PNG, JPG, or WEBP concept images are supported.")

    uploads_dir = FOUNDRY_ROOT / "specs" / "uploads" / asset_id
    uploads_dir.mkdir(parents=True, exist_ok=True)
    dest = uploads_dir / f"concept_ref{suffix}"
    content = await file.read()
    dest.write_bytes(content)

    manifest.concept_2d.reference_image = str(dest)
    manifest.concept_2d.provider = "reference_upload"
    save_manifest(manifest)
    return {"uploaded": True, "path": str(dest), "manifest": manifest.model_dump()}


@app.get("/api/assets/{asset_id}/artifact/{artifact_key}")
def get_artifact(asset_id: str, artifact_key: str) -> FileResponse:
    latest = runner.get_latest_build(asset_id)
    if latest is None or artifact_key not in latest.outputs:
        raise HTTPException(status_code=404, detail=f"Artifact '{artifact_key}' not found for '{asset_id}'.")
    file_path = Path(latest.outputs[artifact_key])
    if not file_path.exists():
        raise HTTPException(status_code=404, detail=f"Artifact file missing on disk: {file_path.name}")

    media_type, _ = mimetypes.guess_type(str(file_path))
    if file_path.suffix == ".glb":
        media_type = "model/gltf-binary"
    elif file_path.suffix == ".usda":
        media_type = "text/plain"
    return FileResponse(file_path, media_type=media_type or "application/octet-stream", filename=file_path.name)


@app.get("/api/assets/{asset_id}/usd-preview")
def get_usd_preview(asset_id: str, max_lines: int = 120) -> PlainTextResponse:
    latest = runner.get_latest_build(asset_id)
    if latest is None or "film_usd" not in latest.outputs:
        raise HTTPException(status_code=404, detail="Film OpenUSD artifact not built yet.")
    usd_path = Path(latest.outputs["film_usd"])
    if not usd_path.exists():
        raise HTTPException(status_code=404, detail="USD file missing on disk.")
    lines = usd_path.read_text(encoding="utf-8").splitlines()
    preview_lines = [
        (ln[:160] + " ... ]" if len(ln) > 160 else ln)
        for ln in lines[:max_lines]
    ]
    snippet = "\n".join(preview_lines)
    if len(lines) > max_lines:
        snippet += f"\n\n# ... ({len(lines) - max_lines} more geometry/UV/normal lines omitted in preview)"
    return PlainTextResponse(snippet)


@app.websocket("/ws/events")
async def websocket_events(ws: WebSocket) -> None:
    await ws_manager.connect(ws)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(ws)


# Serve built Interactive Studio UI when apps/studio-web/dist exists
STUDIO_DIST = FOUNDRY_ROOT / "apps" / "studio-web" / "dist"
if STUDIO_DIST.exists():
    assets_dir = STUDIO_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="studio-assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str) -> FileResponse:
        if full_path.startswith("api/") or full_path.startswith("ws/"):
            raise HTTPException(status_code=404, detail="Not found")
        candidate = STUDIO_DIST / full_path
        if full_path and candidate.exists() and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(STUDIO_DIST / "index.html")
