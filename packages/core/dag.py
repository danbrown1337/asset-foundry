"""Deterministic DAG pipeline orchestrator with content-addressed caching & live event streaming."""

from __future__ import annotations

import json
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import trimesh
import yaml

from packages.core.cache import ArtifactCache
from packages.core.schema import (
    PIPELINE_STAGE_ORDER,
    AssetManifest,
    BuildRecord,
    ExportProfile,
    QAReport,
    StageName,
    StageResult,
    StageStatus,
)
from packages.core.storage import BUILDS_DIR, CACHE_DIR, FOUNDRY_ROOT
from packages.exporters.cpp_oneshot import export_cpp_oneshot
from packages.exporters.film_usd import export_film_usd
from packages.exporters.game_godot import export_game_glb
from packages.exporters.sprite_2d import export_sprite_2d
from packages.providers.concept_2d.providers import register_concept_providers, run_concept_2d_provider
from packages.providers.mesh_3d.providers import register_mesh_providers, synthesize_3d_master
from packages.providers.procedural_bpy.generator import generate_procedural_scene
from packages.providers.texture_pbr.synthesizer import synthesize_pbr_maps
from packages.validators.qa import run_qa_validation

# Register all built-in providers at module import
register_concept_providers()
register_mesh_providers()

ProgressCallback = Callable[[dict[str, Any]], None]


def _load_rig_template(template_name: str, height_m: float, animations: list[str], facial: bool) -> dict[str, Any]:
    tpl_path = FOUNDRY_ROOT / "specs" / "rig_templates" / f"{template_name}.yaml"
    if tpl_path.exists():
        raw = yaml.safe_load(tpl_path.read_text(encoding="utf-8"))
        bones = []
        for b in raw.get("bones", []):
            bones.append(
                {
                    "name": b["name"],
                    "parent": b["parent"],
                    "head": [round(float(v) * height_m, 4) for v in b["head"]],
                    "tail": [round(float(v) * height_m, 4) for v in b["tail"]],
                }
            )
    elif template_name == "fps_weapon":
        bones = [
            {"name": "weapon_root", "parent": None, "head": [0, 0, 0], "tail": [0, 0, -0.15]},
            {"name": "barrel_hinge", "parent": "weapon_root", "head": [0, 0.02, -0.15], "tail": [0, 0.02, -0.45]},
            {"name": "trigger", "parent": "weapon_root", "head": [0, -0.04, 0.05], "tail": [0, -0.08, 0.05]},
        ]
    else:
        # Default hero biped rig scaled to exact asset height
        bones = [
            {"name": "root", "parent": None, "head": [0, 0, 0], "tail": [0, 0.1 * height_m, 0]},
            {"name": "pelvis", "parent": "root", "head": [0, 0.50 * height_m, 0], "tail": [0, 0.56 * height_m, 0]},
            {"name": "spine", "parent": "pelvis", "head": [0, 0.56 * height_m, 0], "tail": [0, 0.72 * height_m, 0]},
            {"name": "chest", "parent": "spine", "head": [0, 0.72 * height_m, 0], "tail": [0, 0.84 * height_m, 0]},
            {"name": "head", "parent": "chest", "head": [0, 0.86 * height_m, 0], "tail": [0, 1.0 * height_m, 0]},
            {"name": "arm_L", "parent": "chest", "head": [0.16 * height_m, 0.80 * height_m, 0], "tail": [0.22 * height_m, 0.50 * height_m, 0]},
            {"name": "arm_R", "parent": "chest", "head": [-0.16 * height_m, 0.80 * height_m, 0], "tail": [-0.22 * height_m, 0.50 * height_m, 0]},
            {"name": "leg_L", "parent": "pelvis", "head": [0.08 * height_m, 0.50 * height_m, 0], "tail": [0.08 * height_m, 0.0, 0]},
            {"name": "leg_R", "parent": "pelvis", "head": [-0.08 * height_m, 0.50 * height_m, 0], "tail": [-0.08 * height_m, 0.0, 0]},
        ]

    return {
        "template": template_name,
        "bones": bones,
        "animations": animations,
        "facial_blendshapes": facial,
    }


class PipelineRunner:
    """Runs the 8-stage 2D-to-3D + Film/Game dual-export DAG with stage-level caching."""

    def __init__(self, cache_dir: Path = CACHE_DIR, builds_dir: Path = BUILDS_DIR) -> None:
        self.cache = ArtifactCache(cache_dir)
        self.builds_dir = builds_dir
        self.builds_dir.mkdir(parents=True, exist_ok=True)

    def _emit(self, cb: ProgressCallback | None, event: dict[str, Any]) -> None:
        if cb is not None:
            cb(event)

    def run(
        self,
        manifest: AssetManifest,
        from_stage: StageName | None = None,
        force_rebuild: bool = False,
        on_progress: ProgressCallback | None = None,
    ) -> BuildRecord:
        build_id = f"{manifest.id}-{uuid.uuid4().hex[:8]}"
        record = BuildRecord(
            build_id=build_id,
            asset_id=manifest.id,
            version=manifest.version,
            status=StageStatus.RUNNING,
        )
        self._emit(on_progress, {"type": "build_started", "build_id": build_id, "asset_id": manifest.id})

        invalidate_from = PIPELINE_STAGE_ORDER.index(from_stage) if from_stage else (0 if force_rebuild else len(PIPELINE_STAGE_ORDER))

        upstream_keys: list[str] = []
        stage_results: dict[StageName, StageResult] = {}

        # Runtime objects shared across stages in the current build
        pbr_maps: dict[str, str] = {}
        current_scene: trimesh.Scene | None = None
        rig_data: dict[str, Any] = {}
        qa_report: QAReport | None = None
        all_outputs: dict[str, str] = {}

        def _ensure_scene(pbr: dict[str, str] | None = None) -> trimesh.Scene:
            nonlocal current_scene
            if current_scene is None:
                synth_res = stage_results.get(StageName.SYNTHESIZE_3D)
                if synth_res and synth_res.metrics.get("ai_backend_live") and "master_glb" in synth_res.artifacts:
                    loaded = trimesh.load(synth_res.artifacts["master_glb"], force="scene")
                    current_scene = loaded if isinstance(loaded, trimesh.Scene) else trimesh.Scene(loaded)
                else:
                    current_scene, _ = generate_procedural_scene(manifest, pbr_maps=pbr or (pbr_maps or None))
            elif pbr is not None:
                synth_res = stage_results.get(StageName.SYNTHESIZE_3D)
                if not (synth_res and synth_res.metrics.get("ai_backend_live")):
                    current_scene, _ = generate_procedural_scene(manifest, pbr_maps=pbr)
            return current_scene

        for idx, stage in enumerate(PIPELINE_STAGE_ORDER):
            bypass_cache = force_rebuild or (idx >= invalidate_from)
            payload = self._stage_payload(manifest, stage)
            cache_key = self.cache.compute_key(manifest.id, stage, payload, upstream_keys)

            self._emit(
                on_progress,
                {"type": "stage_started", "build_id": build_id, "stage": stage.value, "cache_key": cache_key},
            )

            cached = None if bypass_cache else self.cache.get(manifest.id, stage, cache_key)
            if cached is not None:
                res = cached.model_copy(update={"status": StageStatus.CACHED, "cache_hit": True})
                stage_results[stage] = res
                upstream_keys.append(cache_key)
                all_outputs.update(res.artifacts)
                # Hydrate in-memory state from cached artifacts when downstream stages need them
                if stage == StageName.UV_BAKE_PBR:
                    pbr_maps = dict(res.artifacts)
                elif stage == StageName.RIG_ANIMATE and "rig_json" in res.artifacts:
                    rig_data = json.loads(Path(res.artifacts["rig_json"]).read_text(encoding="utf-8"))
                elif stage == StageName.VALIDATE_QA and "qa_report_json" in res.artifacts:
                    qa_report = QAReport.model_validate_json(Path(res.artifacts["qa_report_json"]).read_text(encoding="utf-8"))
                self._emit(on_progress, {"type": "stage_finished", "build_id": build_id, "result": res.model_dump()})
                continue

            t0 = time.perf_counter()
            out_dir = self.cache.stage_dir(manifest.id, stage, cache_key)
            artifacts: dict[str, str] = {}
            metrics: dict[str, Any] = {}
            msg = ""

            try:
                if stage == StageName.CONCEPT_2D:
                    preview_scene = _ensure_scene()
                    out = run_concept_2d_provider(manifest, preview_scene, out_dir)
                    artifacts = out["artifacts"]
                    metrics = {"provider": out["provider"], "views": len(manifest.concept_2d.views)}
                    msg = out["note"]

                elif stage == StageName.SYNTHESIZE_3D:
                    concept_path_str = all_outputs.get("frontal_plate") or all_outputs.get("concept_source") or all_outputs.get("turnaround_sheet")
                    side_path_str = all_outputs.get("side_plate")
                    back_path_str = all_outputs.get("back_plate")
                    current_scene, stats = synthesize_3d_master(
                        manifest,
                        out_dir,
                        pbr_maps=None,
                        concept_image=Path(concept_path_str) if concept_path_str else None,
                        side_image=Path(side_path_str) if side_path_str else None,
                        back_image=Path(back_path_str) if back_path_str else None,
                    )
                    artifacts = {"master_glb": stats["master_glb"]}
                    if stats.get("tripo_quad_fbx"):
                        artifacts["tripo_quad_fbx"] = stats["tripo_quad_fbx"]
                    metrics = {
                        "mode": stats["generation_mode"],
                        "archetype": stats["archetype"],
                        "ai_provider": stats["ai_provider"],
                        "ai_backend_live": stats["ai_backend_live"],
                        "vertices": stats["vertices"],
                        "triangles": stats["triangles"],
                    }
                    live_note = f" via LIVE {stats['ai_provider']}" if stats["ai_backend_live"] else ""
                    msg = f"Synthesized {stats['triangles']:,} tris ({stats['generation_mode']} / {stats['archetype']}{live_note})"

                elif stage == StageName.RETOPO_NORMALIZE:
                    scene = _ensure_scene()
                    norm_glb = out_dir / f"{manifest.id}_normalized.glb"
                    scene.export(norm_glb)
                    bounds = scene.bounds
                    dims = bounds[1] - bounds[0]
                    artifacts = {"normalized_glb": str(norm_glb)}
                    metrics = {
                        "dimensions_m": [round(float(x), 3) for x in dims],
                        "facing": manifest.mesh_3d.facing,
                        "pivot": manifest.mesh_3d.pivot,
                    }
                    msg = f"Normalized to {dims[1]:.2f}m height, facing {manifest.mesh_3d.facing}, pivot={manifest.mesh_3d.pivot}"

                elif stage == StageName.UV_BAKE_PBR:
                    pbr_maps = synthesize_pbr_maps(manifest, out_dir, resolution=manifest.textures.game_resolution)
                    synth_res = stage_results.get(StageName.SYNTHESIZE_3D)
                    if synth_res and synth_res.metrics.get("ai_backend_live"):
                        # Extract real embedded 2K PBR textures directly from the live AI sculpt!
                        scene = _ensure_scene()
                        for g in scene.geometry.values():
                            mat = getattr(getattr(g, "visual", None), "material", None)
                            if mat is None:
                                continue
                            if getattr(mat, "baseColorTexture", None) is not None:
                                p = out_dir / "albedo.png"
                                mat.baseColorTexture.convert("RGB").save(p)
                                pbr_maps["albedo"] = str(p)
                            if getattr(mat, "normalTexture", None) is not None:
                                p = out_dir / "normal.png"
                                mat.normalTexture.convert("RGB").save(p)
                                pbr_maps["normal"] = str(p)
                            if getattr(mat, "metallicRoughnessTexture", None) is not None:
                                mr = mat.metallicRoughnessTexture.convert("RGB")
                                p_orm = out_dir / "orm.png"
                                mr.save(p_orm)
                                pbr_maps["orm"] = str(p_orm)
                                _, g_ch, b_ch = mr.split()
                                p_r = out_dir / "roughness.png"
                                p_m = out_dir / "metallic.png"
                                g_ch.save(p_r)
                                b_ch.save(p_m)
                                pbr_maps["roughness"] = str(p_r)
                                pbr_maps["metallic"] = str(p_m)
                            break
                    else:
                        current_scene, _ = generate_procedural_scene(manifest, pbr_maps=pbr_maps)
                    artifacts = dict(pbr_maps)
                    metrics = {
                        "maps": list(pbr_maps.keys()),
                        "game_resolution": manifest.textures.game_resolution,
                        "film_resolution": manifest.textures.film_resolution,
                        "udim_tiles": manifest.textures.udim_tiles,
                    }
                    msg = f"Synthesized {len(pbr_maps)} PBR maps @ {manifest.textures.game_resolution}px (delight={manifest.textures.delight_albedo})"

                elif stage == StageName.RIG_ANIMATE:
                    rig_data = _load_rig_template(
                        manifest.rig.template,
                        manifest.mesh_3d.target_height_m,
                        manifest.rig.animations,
                        manifest.rig.facial_blendshapes,
                    )
                    rig_path = out_dir / f"{manifest.id}_rig.json"
                    rig_path.write_text(json.dumps(rig_data, indent=2), encoding="utf-8")
                    artifacts = {"rig_json": str(rig_path)}
                    metrics = {
                        "template": manifest.rig.template,
                        "bone_count": len(rig_data["bones"]),
                        "animations": manifest.rig.animations,
                        "facial_blendshapes": manifest.rig.facial_blendshapes,
                    }
                    msg = f"Bound {len(rig_data['bones'])} bones ({manifest.rig.template}) + {len(manifest.rig.animations)} animation clips"

                elif stage == StageName.RENDER_2D:
                    scene = _ensure_scene(pbr_maps if pbr_maps else None)
                    if ExportProfile.SPRITE_2D in manifest.export.profiles:
                        artifacts = export_sprite_2d(manifest, scene, out_dir)
                        metrics = {"directions": 8, "frame_size": 256}
                        msg = "Rendered 8-direction 2D sprite sheet, normal atlas & 512px hero portrait"
                    else:
                        msg = "2D sprite profile disabled in manifest"

                elif stage == StageName.EXPORT_TARGETS:
                    scene = _ensure_scene(pbr_maps if pbr_maps else None)
                    if ExportProfile.GAME_GODOT in manifest.export.profiles or ExportProfile.GAME_UNREAL in manifest.export.profiles:
                        game_out = export_game_glb(manifest, scene, pbr_maps, rig_data, out_dir / "game")
                        artifacts.update(game_out)
                    if ExportProfile.FILM_USD in manifest.export.profiles:
                        film_out = export_film_usd(manifest, scene, pbr_maps, rig_data, out_dir / "film")
                        artifacts.update(film_out)
                    if ExportProfile.CPP_ONESHOT in manifest.export.profiles:
                        cpp_out = export_cpp_oneshot(manifest, scene, pbr_maps, rig_data, out_dir / "cpp_oneshot")
                        artifacts.update(cpp_out)
                    metrics = {"profiles": [p.value for p in manifest.export.profiles], "files": len(artifacts)}
                    msg = f"Exported {len(artifacts)} files across {[p.value for p in manifest.export.profiles]}"

                elif stage == StageName.VALIDATE_QA:
                    scene = _ensure_scene(pbr_maps if pbr_maps else None)
                    # Pre-export temp paths if validation runs before export, or check export targets directly
                    # Run full QA against normalized geometry, PBR maps, rig, and preview USD/GLB
                    tmp_game = export_game_glb(manifest, scene, pbr_maps, rig_data, out_dir / "_qa_game")
                    tmp_film = export_film_usd(manifest, scene, pbr_maps, rig_data, out_dir / "_qa_film")
                    qa_report = run_qa_validation(
                        manifest,
                        scene,
                        pbr_maps,
                        rig_data,
                        usd_path=Path(tmp_film["film_usd"]),
                        glb_path=Path(tmp_game["game_glb"]),
                    )
                    qa_path = out_dir / "qa_report.json"
                    qa_path.write_text(qa_report.model_dump_json(indent=2), encoding="utf-8")
                    artifacts = {"qa_report_json": str(qa_path)}
                    metrics = {
                        "overall": qa_report.overall_status.value,
                        "passed": qa_report.passed,
                        "warned": qa_report.warned,
                        "failed": qa_report.failed,
                    }
                    msg = f"QA {qa_report.overall_status.value.upper()}: {qa_report.passed} passed, {qa_report.warned} warn, {qa_report.failed} fail"

                duration_ms = int((time.perf_counter() - t0) * 1000)
                res = StageResult(
                    stage=stage,
                    status=StageStatus.COMPLETED,
                    cache_key=cache_key,
                    cache_hit=False,
                    duration_ms=duration_ms,
                    artifacts=artifacts,
                    metrics=metrics,
                    message=msg,
                )
                self.cache.put(manifest.id, stage, cache_key, res)
                stage_results[stage] = res
                upstream_keys.append(cache_key)
                all_outputs.update(artifacts)
                self._emit(on_progress, {"type": "stage_finished", "build_id": build_id, "result": res.model_dump()})

            except Exception as exc:
                duration_ms = int((time.perf_counter() - t0) * 1000)
                res = StageResult(
                    stage=stage,
                    status=StageStatus.FAILED,
                    cache_key=cache_key,
                    duration_ms=duration_ms,
                    message=f"{type(exc).__name__}: {exc}",
                )
                stage_results[stage] = res
                record.stages = [stage_results[s] for s in PIPELINE_STAGE_ORDER if s in stage_results]
                record.status = StageStatus.FAILED
                record.completed_at = datetime.now(timezone.utc).isoformat()
                self._save_build_record(record)
                self._emit(on_progress, {"type": "build_failed", "build_id": build_id, "error": res.message})
                raise

        record.stages = [stage_results[s] for s in PIPELINE_STAGE_ORDER]
        record.qa_report = qa_report
        record.outputs = all_outputs
        record.status = StageStatus.COMPLETED
        record.completed_at = datetime.now(timezone.utc).isoformat()
        self._save_build_record(record)
        self._emit(on_progress, {"type": "build_completed", "build_id": build_id, "record": record.model_dump()})
        return record

    def _stage_payload(self, manifest: AssetManifest, stage: StageName) -> dict[str, Any]:
        if stage == StageName.CONCEPT_2D:
            return {
                "concept_2d": manifest.concept_2d.model_dump(),
                "procedural": manifest.mesh_3d.procedural.model_dump(),
                "height": manifest.mesh_3d.target_height_m,
            }
        if stage == StageName.SYNTHESIZE_3D:
            return {
                "mode": manifest.mesh_3d.mode.value,
                "ai_provider": manifest.mesh_3d.ai_provider,
                "procedural": manifest.mesh_3d.procedural.model_dump(),
            }
        if stage == StageName.RETOPO_NORMALIZE:
            return {
                "height": manifest.mesh_3d.target_height_m,
                "facing": manifest.mesh_3d.facing,
                "pivot": manifest.mesh_3d.pivot,
                "lod_tris": manifest.mesh_3d.lod_tris,
            }
        if stage == StageName.UV_BAKE_PBR:
            return {
                "textures": manifest.textures.model_dump(),
                "colors": {
                    "primary": manifest.mesh_3d.procedural.primary_color,
                    "secondary": manifest.mesh_3d.procedural.secondary_color,
                    "emissive": manifest.mesh_3d.procedural.emissive_color,
                    "wear": manifest.mesh_3d.procedural.wear_amount,
                    "metallic": manifest.mesh_3d.procedural.metallic_level,
                    "detail": manifest.mesh_3d.procedural.detail_density,
                    "seed": manifest.mesh_3d.procedural.seed,
                },
            }
        if stage == StageName.RIG_ANIMATE:
            return {"rig": manifest.rig.model_dump(), "height": manifest.mesh_3d.target_height_m}
        if stage == StageName.RENDER_2D:
            return {"profiles": [p.value for p in manifest.export.profiles]}
        if stage == StageName.VALIDATE_QA:
            return {
                "export": manifest.export.model_dump(),
                "lod_tris": manifest.mesh_3d.lod_tris,
                "film_subdiv_ready": manifest.mesh_3d.film_subdiv_ready,
            }
        return {"export": manifest.export.model_dump(), "version": manifest.version}

    def _save_build_record(self, record: BuildRecord) -> None:
        asset_builds = self.builds_dir / record.asset_id
        asset_builds.mkdir(parents=True, exist_ok=True)
        (asset_builds / f"{record.build_id}.json").write_text(record.model_dump_json(indent=2), encoding="utf-8")
        if record.status == StageStatus.COMPLETED:
            (asset_builds / "latest.json").write_text(record.model_dump_json(indent=2), encoding="utf-8")

    def get_latest_build(self, asset_id: str) -> BuildRecord | None:
        latest = self.builds_dir / asset_id / "latest.json"
        if not latest.exists():
            return None
        return BuildRecord.model_validate_json(latest.read_text(encoding="utf-8"))
