"""End-to-end automated tests for Asset Foundry pipeline, caching, QA, API, and downstream sync."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from apps.api.main import app
from packages.core.dag import PipelineRunner
from packages.core.schema import AssetManifest, ExportProfile, FoundryLockEntry, FoundryLockfile, QAStatus, StageName
from packages.core.storage import load_manifest, publish_build, sync_lockfile


def test_full_dag_build_and_cache_hits(tmp_path: Path) -> None:
    runner = PipelineRunner(cache_dir=tmp_path / "cache", builds_dir=tmp_path / "builds")
    manifest = load_manifest("shambler")
    # Use smaller texture res for rapid unit test execution
    manifest.textures.game_resolution = 256
    manifest.textures.film_resolution = 512

    first = runner.run(manifest)
    assert first.status.value == "completed"
    assert first.qa_report is not None
    assert first.qa_report.overall_status == QAStatus.PASS
    assert all(not s.cache_hit for s in first.stages)

    # Verify Game GLB + LODs, Film OpenUSD, 2D turnaround, and 2D sprites exist
    assert Path(first.outputs["game_glb"]).exists()
    assert Path(first.outputs["game_glb_lod1"]).exists()
    assert Path(first.outputs["game_glb_lod2"]).exists()
    assert Path(first.outputs["film_usd"]).exists()
    assert Path(first.outputs["turnaround_sheet"]).exists()
    assert Path(first.outputs["sprite_sheet"]).exists()
    assert Path(first.outputs["sprite_normal_sheet"]).exists()

    usd_text = Path(first.outputs["film_usd"]).read_text(encoding="utf-8")
    assert usd_text.startswith("#usda 1.0")
    assert 'subdivisionScheme = "catmullClark"' in usd_text
    assert 'info:id = "UsdPreviewSurface"' in usd_text

    # Second run should hit cache on every single stage
    second = runner.run(manifest)
    assert all(s.cache_hit for s in second.stages)

    # Partial re-run from RIG_ANIMATE should preserve upstream cache hits
    partial = runner.run(manifest, from_stage=StageName.RIG_ANIMATE)
    by_stage = {s.stage: s for s in partial.stages}
    assert by_stage[StageName.CONCEPT_2D].cache_hit is True
    assert by_stage[StageName.UV_BAKE_PBR].cache_hit is True
    assert by_stage[StageName.RIG_ANIMATE].cache_hit is False
    assert by_stage[StageName.EXPORT_TARGETS].cache_hit is False


def test_publish_and_dual_target_lockfile_sync(tmp_path: Path) -> None:
    runner = PipelineRunner(cache_dir=tmp_path / "cache", builds_dir=tmp_path / "builds")
    manifest = load_manifest("runic_shotgun")
    manifest.textures.game_resolution = 256
    record = runner.run(manifest)

    reg_dir = tmp_path / "registry"
    publish_build(manifest, record.outputs, registry_dir=reg_dir)

    # Downstream game repo lockfile (e.g. Iron Breach)
    game_repo = tmp_path / "iron-breach-mock"
    game_repo.mkdir()
    game_lock = game_repo / "foundry.lock.json"
    game_lock.write_text(
        FoundryLockfile(
            project_name="iron-breach",
            target_kind="game",
            assets=[
                FoundryLockEntry(
                    asset_id="runic_shotgun",
                    version=manifest.version,
                    profile=ExportProfile.GAME_GODOT,
                    dest_path="assets/models/weapons/shotgun.glb",
                )
            ],
        ).model_dump_json(indent=2),
        encoding="utf-8",
    )
    synced_game = sync_lockfile(game_lock, registry_dir=reg_dir)
    assert len(synced_game) == 1
    assert (game_repo / "assets/models/weapons/shotgun.glb").exists()

    # Downstream film repo lockfile (OpenUSD)
    film_repo = tmp_path / "short-film-mock"
    film_repo.mkdir()
    film_lock = film_repo / "foundry.lock.json"
    film_lock.write_text(
        FoundryLockfile(
            project_name="short-film",
            target_kind="film",
            assets=[
                FoundryLockEntry(
                    asset_id="runic_shotgun",
                    version=manifest.version,
                    profile=ExportProfile.FILM_USD,
                    dest_path="shots/assets/runic_shotgun/runic_shotgun.usda",
                )
            ],
        ).model_dump_json(indent=2),
        encoding="utf-8",
    )
    synced_film = sync_lockfile(film_lock, registry_dir=reg_dir)
    assert len(synced_film) == 1
    assert (film_repo / "shots/assets/runic_shotgun/runic_shotgun.usda").exists()


def test_fastapi_endpoints() -> None:
    client = TestClient(app)
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"

    r_assets = client.get("/api/assets")
    assert r_assets.status_code == 200
    ids = [item["manifest"]["id"] for item in r_assets.json()]
    assert "shambler" in ids
    assert "runic_shotgun" in ids
    assert "hero_sentinel" in ids

    r_usd = client.get("/api/assets/shambler/usd-preview")
    assert r_usd.status_code == 200
    assert "#usda 1.0" in r_usd.text

    r_glb = client.get("/api/assets/shambler/artifact/game_glb")
    assert r_glb.status_code == 200
    assert len(r_glb.content) > 2048
