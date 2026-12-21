"""Typed schemas for Asset Foundry manifests, DAG stages, QA reports, and downstream lockfiles."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class AssetCategory(str, Enum):
    CHARACTER = "character"
    ENEMY = "enemy"
    WEAPON = "weapon"
    PROP = "prop"
    ENVIRONMENT = "environment"


class GenerationMode(str, Enum):
    PROCEDURAL = "procedural"
    AI = "ai"
    HYBRID = "hybrid"


class StageName(str, Enum):
    CONCEPT_2D = "concept_2d"
    SYNTHESIZE_3D = "synthesize_3d"
    RETOPO_NORMALIZE = "retopo_normalize"
    UV_BAKE_PBR = "uv_bake_pbr"
    RIG_ANIMATE = "rig_animate"
    RENDER_2D = "render_2d"
    VALIDATE_QA = "validate_qa"
    EXPORT_TARGETS = "export_targets"


PIPELINE_STAGE_ORDER: list[StageName] = [
    StageName.CONCEPT_2D,
    StageName.SYNTHESIZE_3D,
    StageName.RETOPO_NORMALIZE,
    StageName.UV_BAKE_PBR,
    StageName.RIG_ANIMATE,
    StageName.RENDER_2D,
    StageName.VALIDATE_QA,
    StageName.EXPORT_TARGETS,
]


class StageStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    CACHED = "cached"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


class QAStatus(str, Enum):
    PASS = "pass"
    WARN = "warn"
    FAIL = "fail"


class ExportProfile(str, Enum):
    FILM_USD = "film_usd"
    GAME_GODOT = "game_godot"
    GAME_UNREAL = "game_unreal"
    SPRITE_2D = "sprite_2d"
    CPP_ONESHOT = "cpp_oneshot"


class Concept2DSpec(BaseModel):
    provider: str = Field(
        default="procedural_turnaround",
        description="2D provider ID: procedural_turnaround, comfyui_sdxl, gemini_image, or reference_upload",
    )
    prompt: str = Field(default="gothic dark-fantasy character in A-pose, clean silhouette")
    negative_prompt: str = Field(default="blurry, deformed, watermark, cropped, busy background")
    views: list[str] = Field(default_factory=lambda: ["front", "side", "back", "three_quarter"])
    seed: int = Field(default=1337, ge=0)
    resolution: int = Field(default=1024, ge=256, le=4096)
    reference_image: str | None = Field(default=None, description="Optional uploaded 2D concept path")


class ProceduralParams(BaseModel):
    archetype: str = Field(
        default="gothic_creature",
        description="Procedural generator archetype: gothic_creature, hero_sentinel, fps_weapon, relic_prop",
    )
    primary_color: str = Field(default="#c9c2b2", description="Hex base albedo color")
    secondary_color: str = Field(default="#3c373a", description="Hex armor/accent albedo color")
    emissive_color: str = Field(default="#38bdf8", description="Hex emissive glow color")
    bulk: float = Field(default=1.0, ge=0.5, le=2.0, description="Silhouette width/mass multiplier")
    armor_coverage: float = Field(default=0.55, ge=0.0, le=1.0, description="Hard-surface armor/plate density")
    horn_or_barrel_scale: float = Field(default=1.0, ge=0.2, le=2.5, description="Horns, spines, or barrel length")
    detail_density: float = Field(default=0.7, ge=0.1, le=1.0, description="Procedural surface/kitbash detail")
    wear_amount: float = Field(default=0.35, ge=0.0, le=1.0, description="Surface roughness & weathering")
    metallic_level: float = Field(default=0.35, ge=0.0, le=1.0, description="Metallic ratio for hard surfaces")
    subdivision_level: int = Field(default=2, ge=1, le=4, description="Mesh tessellation quality")
    seed: int = Field(default=1337, ge=0)


class Mesh3DSpec(BaseModel):
    mode: GenerationMode = Field(default=GenerationMode.HYBRID)
    ai_provider: str = Field(
        default="local_stub",
        description="AI 2D-to-3D backend: comfyui_hunyuan3d, meshy_api, tripo_api, or local_stub",
    )
    procedural: ProceduralParams = Field(default_factory=ProceduralParams)
    target_height_m: float = Field(default=2.0, gt=0.1, le=50.0)
    facing: str = Field(default="-Z", description="Forward axis convention (-Z for Godot/glTF, +Y for Blender)")
    pivot: str = Field(default="bottom_center", description="bottom_center or center")
    lod_tris: list[int] = Field(
        default_factory=lambda: [24000, 10000, 3500],
        description="Triangle budget targets for LOD0, LOD1, LOD2",
    )
    film_subdiv_ready: bool = Field(default=True, description="Emit Catmull-Clark subdiv scheme in USD")


class PBRTextureSpec(BaseModel):
    game_resolution: int = Field(default=1024, ge=256, le=4096)
    film_resolution: int = Field(default=2048, ge=512, le=8192)
    maps: list[str] = Field(
        default_factory=lambda: ["albedo", "normal", "roughness", "metallic", "ao", "height", "emissive"]
    )
    udim_tiles: int = Field(default=1, ge=1, le=16, description="UDIM tile count for film export")
    delight_albedo: bool = Field(default=True, description="Remove baked highlights/shadows from AI albedo")
    style_preset: str = Field(default="gothic_pbr", description="gothic_pbr, brushed_steel, organic_chitin, painted_film")


class RigSpec(BaseModel):
    enabled: bool = Field(default=True)
    template: str = Field(default="biped_heavy", description="biped_heavy, biped_hero, floating, fps_weapon, static")
    facial_blendshapes: bool = Field(default=False, description="Include ARKit/FACS 52 facial targets for film/cinematics")
    animations: list[str] = Field(default_factory=lambda: ["Idle", "Walk", "Attack", "Hit", "Death"])


class ExportSpec(BaseModel):
    profiles: list[ExportProfile] = Field(
        default_factory=lambda: [ExportProfile.FILM_USD, ExportProfile.GAME_GODOT, ExportProfile.SPRITE_2D]
    )
    godot_drop_in_path: str | None = Field(
        default=None,
        description="Optional downstream drop-in path (e.g. assets/models/enemies/shambler.glb)",
    )
    film_asset_path: str | None = Field(
        default=None,
        description="Optional downstream film USD path (e.g. shots/assets/shambler/shambler.usd)",
    )


class AssetManifest(BaseModel):
    id: str = Field(..., pattern=r"^[a-z0-9][a-z0-9_-]*$")
    name: str
    version: str = Field(default="0.1.0")
    category: AssetCategory = Field(default=AssetCategory.CHARACTER)
    style_bible: str = Field(default="gothic_pbr")
    description: str = Field(default="")
    tags: list[str] = Field(default_factory=list)
    concept_2d: Concept2DSpec = Field(default_factory=Concept2DSpec)
    mesh_3d: Mesh3DSpec = Field(default_factory=Mesh3DSpec)
    textures: PBRTextureSpec = Field(default_factory=PBRTextureSpec)
    rig: RigSpec = Field(default_factory=RigSpec)
    export: ExportSpec = Field(default_factory=ExportSpec)


class StageResult(BaseModel):
    stage: StageName
    status: StageStatus
    cache_key: str = ""
    cache_hit: bool = False
    duration_ms: int = 0
    artifacts: dict[str, str] = Field(default_factory=dict)
    metrics: dict[str, Any] = Field(default_factory=dict)
    message: str = ""


class QACheck(BaseModel):
    name: str
    category: str  # geometry, materials, rigging, film, game
    status: QAStatus
    value: str
    expected: str
    detail: str = ""


class QAReport(BaseModel):
    asset_id: str
    overall_status: QAStatus
    passed: int = 0
    warned: int = 0
    failed: int = 0
    checks: list[QACheck] = Field(default_factory=list)


class BuildRecord(BaseModel):
    build_id: str
    asset_id: str
    version: str
    started_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    completed_at: str | None = None
    status: StageStatus = StageStatus.PENDING
    stages: list[StageResult] = Field(default_factory=list)
    qa_report: QAReport | None = None
    outputs: dict[str, str] = Field(default_factory=dict)


class FoundryLockEntry(BaseModel):
    asset_id: str
    version: str
    profile: ExportProfile
    dest_path: str
    sha256: str | None = None


class FoundryLockfile(BaseModel):
    project_name: str
    target_kind: str = Field(description="game or film")
    foundry_root: str = Field(default="../asset-foundry")
    assets: list[FoundryLockEntry] = Field(default_factory=list)
