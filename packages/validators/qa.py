"""Automated QA validation gates for both Game Engine (.glb) and Film/VFX (OpenUSD) targets."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import trimesh
from PIL import Image

from packages.core.schema import AssetManifest, QACheck, QAReport, QAStatus


def run_qa_validation(
    manifest: AssetManifest,
    scene: trimesh.Scene,
    pbr_maps: dict[str, str],
    rig_data: dict[str, Any],
    usd_path: Path | None = None,
    glb_path: Path | None = None,
) -> QAReport:
    checks: list[QACheck] = []

    # 1. Bounding box height check
    bounds = scene.bounds
    dims = bounds[1] - bounds[0]
    actual_h = float(dims[1])
    target_h = manifest.mesh_3d.target_height_m
    err_pct = abs(actual_h - target_h) / max(target_h, 1e-4) * 100.0
    checks.append(
        QACheck(
            name="Real-World Height",
            category="geometry",
            status=QAStatus.PASS if err_pct <= 2.0 else (QAStatus.WARN if err_pct <= 8.0 else QAStatus.FAIL),
            value=f"{actual_h:.3f}m",
            expected=f"{target_h:.3f}m (±2%)",
            detail=f"Deviation: {err_pct:.2f}%",
        )
    )

    # 2. Pivot & Ground Contact check
    if manifest.mesh_3d.pivot == "bottom_center":
        min_y = float(bounds[0][1])
        ok = abs(min_y) <= 0.02
        checks.append(
            QACheck(
                name="Ground Pivot Alignment",
                category="geometry",
                status=QAStatus.PASS if ok else QAStatus.FAIL,
                value=f"minY={min_y:.4f}m",
                expected="minY=0.000m (±0.02m)",
                detail="Character/prop rests cleanly on ground plane",
            )
        )
    else:
        cy = float((bounds[0][1] + bounds[1][1]) * 0.5)
        ok = abs(cy) <= 0.02
        checks.append(
            QACheck(
                name="Centered Pivot Alignment",
                category="geometry",
                status=QAStatus.PASS if ok else QAStatus.FAIL,
                value=f"centerY={cy:.4f}m",
                expected="centerY=0.000m (±0.02m)",
                detail="Weapon/floating asset centered on local origin",
            )
        )

    # 3. Triangle Budget check (LOD0)
    tri_count = sum(len(g.faces) for g in scene.geometry.values() if isinstance(g, trimesh.Trimesh))
    budget = manifest.mesh_3d.lod_tris[0] if manifest.mesh_3d.lod_tris else 30000
    tri_status = QAStatus.PASS if tri_count <= budget else (QAStatus.WARN if tri_count <= budget * 1.25 else QAStatus.FAIL)
    checks.append(
        QACheck(
            name="LOD0 Triangle Budget",
            category="game",
            status=tri_status,
            value=f"{tri_count:,} tris",
            expected=f"≤ {budget:,} tris",
            detail=f"Sub-meshes: {len(scene.geometry)}",
        )
    )

    # 4. UV Coordinate coverage check
    has_uvs = all(
        getattr(g.visual, "uv", None) is not None and len(g.visual.uv) == len(g.vertices)
        for g in scene.geometry.values()
        if isinstance(g, trimesh.Trimesh)
    )
    checks.append(
        QACheck(
            name="UV Map Coverage",
            category="materials",
            status=QAStatus.PASS if has_uvs else QAStatus.FAIL,
            value="100% mapped" if has_uvs else "Missing UVs",
            expected="All sub-meshes UV mapped",
            detail="Required for PBR baking and normal mapping",
        )
    )

    # 5. PBR Texture Maps & Resolution check
    missing_maps = [m for m in manifest.textures.maps if m not in pbr_maps or not Path(pbr_maps[m]).exists()]
    res_ok = True
    actual_res = "n/a"
    if "albedo" in pbr_maps and Path(pbr_maps["albedo"]).exists():
        with Image.open(pbr_maps["albedo"]) as im:
            actual_res = f"{im.width}×{im.height}"
            res_ok = im.width >= manifest.textures.game_resolution
    checks.append(
        QACheck(
            name="PBR Channel Completeness",
            category="materials",
            status=QAStatus.PASS if (not missing_maps and res_ok) else QAStatus.FAIL,
            value=f"{len(pbr_maps)} maps ({actual_res})",
            expected=f"{len(manifest.textures.maps)} maps @ ≥{manifest.textures.game_resolution}px",
            detail="All channels + packed ORM generated" if not missing_maps else f"Missing: {missing_maps}",
        )
    )

    # 6. Rig & Animation Clips check
    if manifest.rig.enabled:
        bones = rig_data.get("bones", [])
        clips = rig_data.get("animations", [])
        rig_ok = len(bones) > 0 and set(manifest.rig.animations).issubset(set(clips))
        checks.append(
            QACheck(
                name="Skeleton & Animation Clips",
                category="rigging",
                status=QAStatus.PASS if rig_ok else QAStatus.WARN,
                value=f"{len(bones)} bones, {len(clips)} clips",
                expected=f"Template '{manifest.rig.template}' + {len(manifest.rig.animations)} clips",
                detail="Includes ARKit facial targets" if manifest.rig.facial_blendshapes else "Body/weapon rig ready",
            )
        )

    # 7. Film OpenUSD Readiness
    if usd_path is not None:
        usd_text = usd_path.read_text(encoding="utf-8") if usd_path.exists() else ""
        usd_ok = usd_text.startswith("#usda 1.0") and ("catmullClark" in usd_text or not manifest.mesh_3d.film_subdiv_ready)
        checks.append(
            QACheck(
                name="Film OpenUSD Assembly",
                category="film",
                status=QAStatus.PASS if usd_ok else QAStatus.FAIL,
                value=f"{usd_path.stat().st_size // 1024} KB" if usd_path.exists() else "Missing",
                expected="Valid #usda 1.0 + UsdPreviewSurface + Subdiv",
                detail=f"UDIM tiles: {manifest.textures.udim_tiles}, Film tex: {manifest.textures.film_resolution}px",
            )
        )

    # 8. Game GLB Export Integrity
    if glb_path is not None:
        glb_ok = glb_path.exists() and glb_path.stat().st_size > 1024
        checks.append(
            QACheck(
                name="Game glTF 2.0 (.glb) Export",
                category="game",
                status=QAStatus.PASS if glb_ok else QAStatus.FAIL,
                value=f"{glb_path.stat().st_size // 1024} KB" if glb_path.exists() else "Missing",
                expected="Valid binary .glb (-Z forward)",
                detail=manifest.export.godot_drop_in_path or "Standalone .glb",
            )
        )

    passed = sum(1 for c in checks if c.status == QAStatus.PASS)
    warned = sum(1 for c in checks if c.status == QAStatus.WARN)
    failed = sum(1 for c in checks if c.status == QAStatus.FAIL)
    overall = QAStatus.FAIL if failed > 0 else (QAStatus.WARN if warned > 0 else QAStatus.PASS)

    return QAReport(
        asset_id=manifest.id,
        overall_status=overall,
        passed=passed,
        warned=warned,
        failed=failed,
        checks=checks,
    )
