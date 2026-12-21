"""End-to-end automated tests for Asset Foundry pipeline, caching, AI providers, QA, API, and downstream sync."""

from __future__ import annotations

import base64
import io
from pathlib import Path

import httpx
import trimesh
from fastapi.testclient import TestClient
from PIL import Image

from apps.api.main import app
from packages.core.dag import PipelineRunner
from packages.core.schema import ExportProfile, FoundryLockEntry, FoundryLockfile, QAStatus, StageName
from packages.core.storage import load_manifest, publish_build, sync_lockfile
from packages.providers.concept_2d.providers import call_comfyui_turnaround, call_gemini_image_concept
from packages.providers.mesh_3d.providers import (
    assemble_hybrid_kitbash,
    call_comfyui_hunyuan3d,
    call_meshy_image_to_3d,
    call_tripo_image_to_3d,
)
from packages.providers.procedural_bpy.generator import generate_procedural_scene


def _make_sample_png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), (40, 120, 200)).save(buf, format="PNG")
    return buf.getvalue()


def _make_sample_glb_bytes() -> bytes:
    scene = trimesh.Scene(trimesh.creation.icosphere(subdivisions=2, radius=1.0))
    return bytes(scene.export(file_type="glb"))


def test_full_dag_build_and_cache_hits(tmp_path: Path) -> None:
    runner = PipelineRunner(cache_dir=tmp_path / "cache", builds_dir=tmp_path / "builds")
    manifest = load_manifest("shambler")
    manifest.textures.game_resolution = 256
    manifest.textures.film_resolution = 512

    first = runner.run(manifest)
    assert first.status.value == "completed"
    assert first.qa_report is not None
    assert first.qa_report.overall_status == QAStatus.PASS
    assert all(not s.cache_hit for s in first.stages)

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

    second = runner.run(manifest)
    assert all(s.cache_hit for s in second.stages)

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
                    dest_path="assets/models/weapons/super_shotgun.glb",
                )
            ],
        ).model_dump_json(indent=2),
        encoding="utf-8",
    )
    synced_game = sync_lockfile(game_lock, registry_dir=reg_dir)
    assert len(synced_game) == 1
    assert (game_repo / "assets/models/weapons/super_shotgun.glb").exists()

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


def test_ai_2d_and_3d_http_providers_and_hybrid_kitbash(tmp_path: Path) -> None:
    manifest = load_manifest("shambler")
    png_bytes = _make_sample_png_bytes()
    glb_bytes = _make_sample_glb_bytes()

    # 1. Gemini Image 2D provider
    def gemini_handler(req: httpx.Request) -> httpx.Response:
        assert "generateContent" in str(req.url)
        b64 = base64.b64encode(png_bytes).decode("ascii")
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "image/png", "data": b64}}]}}]},
        )

    with httpx.Client(transport=httpx.MockTransport(gemini_handler)) as c:
        out_gem = call_gemini_image_concept(manifest, tmp_path / "gemini", api_key="test-key", client=c)
        assert Path(out_gem["turnaround_sheet"]).read_bytes() == png_bytes

    # 2. ComfyUI 2D Turnaround provider
    def comfy2d_handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/prompt"):
            return httpx.Response(200, json={"prompt_id": "p-123"})
        if req.url.path.endswith("/history/p-123"):
            return httpx.Response(
                200, json={"p-123": {"outputs": {"9": {"images": [{"filename": "out.png", "subfolder": "", "type": "output"}]}}}}
            )
        return httpx.Response(200, content=png_bytes)

    with httpx.Client(transport=httpx.MockTransport(comfy2d_handler)) as c:
        out_c2d = call_comfyui_turnaround(manifest, tmp_path / "comfy2d", "http://comfy.local", client=c, poll_interval_s=0)
        assert Path(out_c2d["turnaround_sheet"]).read_bytes() == png_bytes

    concept_png = Path(out_gem["turnaround_sheet"])

    # 3. Meshy Image-to-3D provider
    def meshy_handler(req: httpx.Request) -> httpx.Response:
        if req.method == "POST":
            return httpx.Response(200, json={"result": "m-42"})
        if req.url.path.endswith("/m-42"):
            return httpx.Response(200, json={"status": "SUCCEEDED", "model_urls": {"glb": "https://cdn.meshy.ai/m.glb"}})
        return httpx.Response(200, content=glb_bytes)

    with httpx.Client(transport=httpx.MockTransport(meshy_handler)) as c:
        meshy_glb = call_meshy_image_to_3d(concept_png, tmp_path / "meshy", api_key="test", client=c, poll_interval_s=0)
        assert meshy_glb.exists() and meshy_glb.stat().st_size > 100

    # 4. Tripo3D Image-to-3D provider
    def tripo_handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/upload"):
            return httpx.Response(200, json={"data": {"image_token": "tok-1"}})
        if req.url.path.endswith("/task") and req.method == "POST":
            return httpx.Response(200, json={"data": {"task_id": "t-99"}})
        if req.url.path.endswith("/task/t-99"):
            return httpx.Response(200, json={"data": {"status": "success", "output": {"pbr_model": "https://cdn.tripo.ai/t.glb"}}})
        return httpx.Response(200, content=glb_bytes)

    with httpx.Client(transport=httpx.MockTransport(tripo_handler)) as c:
        tripo_glb = call_tripo_image_to_3d(concept_png, tmp_path / "tripo", api_key="test", client=c, poll_interval_s=0)
        assert tripo_glb.exists() and tripo_glb.stat().st_size > 100

    # 5. ComfyUI Hunyuan3D provider
    def comfy3d_handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/upload/image"):
            return httpx.Response(200, json={"name": "turnaround_sheet.png"})
        if req.url.path.endswith("/prompt"):
            return httpx.Response(200, json={"prompt_id": "h-7"})
        if req.url.path.endswith("/history/h-7"):
            return httpx.Response(
                200, json={"h-7": {"outputs": {"4": {"3d": [{"filename": "mesh.glb", "subfolder": "", "type": "output"}]}}}}
            )
        return httpx.Response(200, content=glb_bytes)

    with httpx.Client(transport=httpx.MockTransport(comfy3d_handler)) as c:
        hy_glb = call_comfyui_hunyuan3d(concept_png, tmp_path / "hy3d", "http://comfy.local", client=c, poll_interval_s=0)
        assert hy_glb.exists() and hy_glb.stat().st_size > 100

    # 6. Hybrid Kitbash Assembler (AI organic base + procedural armor & emissive runes)
    ai_scene = trimesh.load(meshy_glb, force="scene")
    proc_scene, _ = generate_procedural_scene(manifest)
    hybrid = assemble_hybrid_kitbash(ai_scene, proc_scene, manifest)
    assert any(k.startswith("ai_") for k in hybrid.geometry)
    assert "kitbash_armor_secondary" in hybrid.geometry
    assert "kitbash_emissive_runes" in hybrid.geometry


def test_fastapi_endpoints() -> None:
    client = TestClient(app)
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert any(p["id"] == "gemini_image" and "configured" in p for p in body["providers"])
    assert any(p["id"] == "meshy_api" and "configured" in p for p in body["providers"])

    r_assets = client.get("/api/assets")
    assert r_assets.status_code == 200
    ids = [item["manifest"]["id"] for item in r_assets.json()]
    assert "shambler" in ids
    assert "runic_shotgun" in ids
    assert "hero_sentinel" in ids

    r_usd = client.get("/api/assets/shambler/usd-preview")
    assert r_usd.status_code == 200
    assert "#usda 1.0" in r_usd.text
    assert len(r_usd.text) < 25000  # Truncated cleanly for fast Studio UI preview

    r_glb = client.get("/api/assets/shambler/artifact/game_glb")
    assert r_glb.status_code == 200
    assert len(r_glb.content) > 2048


def test_echoes_of_1928_sheet_slicer_and_usd_packaging(tmp_path: Path) -> None:
    from packages.providers.concept_2d.sheet_slicer import slice_turnaround_sheet
    from studio.assets.import_to_usd import package_character

    # Verify automatic 4-panel slicing on Dr. Arthur Crane's real Drive turnaround
    crane_sheet = Path("specs/uploads/dr_arthur_crane/dr_arthur_crane_turnaround.jpg")
    if crane_sheet.exists():
        sliced = slice_turnaround_sheet(crane_sheet, tmp_path / "sliced")
        assert sliced["panel_count"] == 4
        assert Path(sliced["artifacts"]["frontal_plate"]).exists()
        assert Path(sliced["artifacts"]["frontal_plate_rgba"]).exists()

    # Verify detached rigid props + separated coat/inner garment layers on Dr. Crane & Clara Voss
    crane_manifest = load_manifest("dr_arthur_crane")
    crane_scene, crane_stats = generate_procedural_scene(crane_manifest)
    assert abs(crane_stats["dimensions_m"][1] - 1.82) < 0.02
    assert "prop_spectacles" in crane_scene.geometry
    assert "prop_watch_chain" in crane_scene.geometry
    assert "garment_outer_coat" in crane_scene.geometry
    assert "garment_inner" in crane_scene.geometry

    clara_manifest = load_manifest("clara_voss")
    clara_scene, clara_stats = generate_procedural_scene(clara_manifest)
    assert abs(clara_stats["dimensions_m"][1] - 1.68) < 0.02
    assert "prop_locket" in clara_scene.geometry
    assert "garment_trousers_or_skirt" in clara_scene.geometry

    # Verify twin parity between Thomas Hale and Victor Hale
    _, thomas_stats = generate_procedural_scene(load_manifest("thomas_hale"))
    _, victor_stats = generate_procedural_scene(load_manifest("victor_hale"))
    assert thomas_stats["twin_source"] == victor_stats["twin_source"] == "hale_twin_head_v1"
    assert abs(thomas_stats["dimensions_m"][1] - 1.83) < 0.02
    assert abs(victor_stats["dimensions_m"][1] - 1.83) < 0.02

    # Verify Section 5 import_to_usd packaging (accepts either live Tripo3D neural mesh or offline procedural layers)
    pkg = package_character("dr_arthur_crane", tmp_path / "echoes_out")
    assert Path(pkg["source_glb"]).exists()
    assert Path(pkg["usd"]).exists()
    usd_text = Path(pkg["usd"]).read_text(encoding="utf-8")
    assert 'def Mesh "ai_' in usd_text or 'def Mesh "prop_spectacles"' in usd_text
    assert 'def Skeleton "Rig"' in usd_text


def test_film_lookdev_and_unreal_bridge() -> None:
    from packages.blender_workers import film_lookdev_prep
    from packages.exporters import unreal_sequencer_import

    assert "hypno_study_present" in film_lookdev_prep.PALETTE_PRESETS
    assert "noir_1928" in film_lookdev_prep.PALETTE_PRESETS
    assert "Jaw_Open" in film_lookdev_prep.LIPSYNC_SHAPE_KEYS
    assert "Viseme_AA" in film_lookdev_prep.LIPSYNC_SHAPE_KEYS
    ue_ids = [cid for cid, _, _ in unreal_sequencer_import.CHARACTERS]
    assert ue_ids == ["dr_arthur_crane", "julian_vance", "clara_voss", "thomas_hale", "victor_hale"]


def test_wardrobe_and_head_swap_modules() -> None:
    from packages.blender_workers import head_swap_and_props, wardrobe_transfer
    from studio.assets import wardrobe

    assert "ZONE_Torso" in wardrobe_transfer.BODY_ZONES
    assert "torso_coat" in wardrobe_transfer.GARMENT_SLOTS
    assert "wool" in wardrobe_transfer.CLOTH_MATERIAL_PRESETS
    assert callable(head_swap_and_props.run_head_swap)
    assert callable(head_swap_and_props.run_attach_prop)
    assert callable(wardrobe.main)


def test_movie_assembly_engine_schema_and_lipsync(tmp_path: Path) -> None:
    import math
    import struct
    import wave

    from studio.shots.lipsync import generate_lipsync_curves, read_wav_duration_s
    from studio.shots.schema import load_movie_manifest

    manifest = load_movie_manifest("specs/movies/echoes_of_1928_pilot.yaml")
    assert manifest.movie_id == "echoes_of_1928_pilot"
    assert len(manifest.shots) == 3
    assert "production" in manifest.render_profiles

    # Synthesize a 1.0s 16-bit PCM WAV and verify duration + RMS lip-sync curve generation
    wav_path = tmp_path / "line.wav"
    sr = 16000
    raw = bytearray()
    for i in range(sr):
        val = int(0.4 * math.sin(2.0 * math.pi * 220.0 * (i / sr)) * 32767)
        raw += struct.pack("<h", val)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(bytes(raw))

    assert abs(read_wav_duration_s(wav_path) - 1.0) < 0.01
    out_json = tmp_path / "lip_sync.json"
    curves = generate_lipsync_curves(wav_path, fps=24, fallback_duration_s=1.0, out_json=out_json)
    assert curves["total_frames"] == 24
    assert out_json.exists()
    assert "Jaw_Open" in curves["frames"]["12"]
    assert "Blink_L" in curves["frames"]["12"]


def test_the_strays_cast_and_cpp_oneshot_export(tmp_path: Path) -> None:
    import json
    from packages.exporters.cpp_oneshot import export_cpp_oneshot

    expected_heights = {
        "strays_sable": 1.72,
        "strays_ronan_cole": 1.85,
        "strays_callie": 1.66,
        "strays_fen_alder": 1.88,
        "strays_nyx": 1.78,
        "strays_vesper": 1.74,
    }
    for asset_id, target_h in expected_heights.items():
        manifest = load_manifest(asset_id)
        assert manifest.style_bible == "the_strays_25d"
        assert ExportProfile.CPP_ONESHOT in manifest.export.profiles
        scene, stats = generate_procedural_scene(manifest)
        assert stats["human_ears"] is False
        assert stats["tail_attachment"] == "sacrum_pelvis"
        assert len(stats["separate_wardrobe_meshes"]) >= 1
        assert abs(stats["dimensions_m"][1] - target_h) < 0.02
        assert abs(stats["bounds_min"][1]) < 0.005

    # Full DAG run on Sable including CPP_ONESHOT export profile + lockfile publish/sync
    runner = PipelineRunner(cache_dir=tmp_path / "cache", builds_dir=tmp_path / "builds")
    sable = load_manifest("strays_sable")
    sable.mesh_3d.ai_provider = "local_stub"
    sable.textures.game_resolution = 256
    sable.textures.film_resolution = 512
    rec = runner.run(sable)
    assert rec.status.value == "completed"
    assert Path(rec.outputs["cpp_oneshot_glb"]).exists()
    assert Path(rec.outputs["cpp_oneshot_manifest"]).exists()
    cpp_meta = json.loads(Path(rec.outputs["cpp_oneshot_manifest"]).read_text(encoding="utf-8"))
    assert cpp_meta["coordinate_system"]["up_axis"] == "+Y"
    assert cpp_meta["coordinate_system"]["forward_axis"] == "+Z"
    assert abs(cpp_meta["coordinate_system"]["ymin_m"]) < 0.002
    assert cpp_meta["anatomy_locks"]["human_ears"] is False
    assert cpp_meta["anatomy_locks"]["separate_wardrobe_meshes"] is True
    assert cpp_meta["anatomy_locks"]["tail_bone_count"] == 10
    assert cpp_meta["anatomy_locks"]["crown_ear_bone_count"] == 4

    # Verify -Z -> +Z 180-degree Y-rotation bridge on a -Z-facing asset (shambler)
    shambler = load_manifest("shambler")
    sh_scene, _ = generate_procedural_scene(shambler)
    out = export_cpp_oneshot(shambler, sh_scene, {}, {"template": "biped_heavy", "bones": []}, tmp_path / "cpp_flip")
    sh_meta = json.loads(Path(out["cpp_oneshot_manifest"]).read_text(encoding="utf-8"))
    assert sh_meta["coordinate_system"]["rotated_y180_on_export"] is True
    assert sh_meta["coordinate_system"]["forward_axis"] == "+Z"
    assert abs(sh_meta["coordinate_system"]["ymin_m"]) < 0.002




