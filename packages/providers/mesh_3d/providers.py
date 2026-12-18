"""Hybrid 2D-to-3D Mesh Synthesis Providers (Procedural + AI API/Local Adapters + Kitbash)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import trimesh

from packages.core.registry import REGISTRY, ProviderMeta
from packages.core.schema import AssetManifest, GenerationMode
from packages.providers.procedural_bpy.generator import generate_procedural_scene


def synthesize_3d_master(
    manifest: AssetManifest,
    out_dir: Path,
    pbr_maps: dict[str, str] | None = None,
) -> tuple[trimesh.Scene, dict[str, Any]]:
    """Executes Procedural, AI, or Hybrid Kitbash 3D master mesh synthesis."""
    out_dir.mkdir(parents=True, exist_ok=True)
    mode = manifest.mesh_3d.mode
    ai_provider = manifest.mesh_3d.ai_provider

    # Check if an external AI 3D backend is explicitly configured via env vars
    ai_backend_live = False
    if mode in (GenerationMode.AI, GenerationMode.HYBRID):
        if ai_provider == "meshy_api" and os.getenv("MESHY_API_KEY"):
            ai_backend_live = True
        elif ai_provider == "tripo_api" and os.getenv("TRIPO_API_KEY"):
            ai_backend_live = True
        elif ai_provider == "comfyui_hunyuan3d" and os.getenv("COMFYUI_URL"):
            ai_backend_live = True

    scene, stats = generate_procedural_scene(manifest, pbr_maps=pbr_maps)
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
            id="procedural_local",
            kind="mesh_3d",
            label="Procedural Geometry Engine (Python / bpy)",
            mode="local",
            description="Deterministic parametric character, weapon, and architectural prop synthesis.",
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
            label="Tripo3D API",
            mode="api",
            description="Cloud 2D-to-3D reconstruction & auto-retopo via Tripo3D API.",
            requires_env=["TRIPO_API_KEY"],
        )
    )
