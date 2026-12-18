export type StageName =
  | "concept_2d"
  | "synthesize_3d"
  | "retopo_normalize"
  | "uv_bake_pbr"
  | "rig_animate"
  | "render_2d"
  | "validate_qa"
  | "export_targets";

export type StageStatus = "pending" | "running" | "cached" | "completed" | "failed" | "skipped";
export type QAStatus = "pass" | "warn" | "fail";
export type GenerationMode = "procedural" | "ai" | "hybrid";

export interface ProceduralParams {
  archetype: string;
  primary_color: string;
  secondary_color: string;
  emissive_color: string;
  bulk: number;
  armor_coverage: number;
  horn_or_barrel_scale: number;
  detail_density: number;
  wear_amount: number;
  metallic_level: number;
  subdivision_level: number;
  seed: number;
}

export interface AssetManifest {
  id: string;
  name: string;
  version: string;
  category: "character" | "enemy" | "weapon" | "prop" | "environment";
  style_bible: string;
  description: string;
  tags: string[];
  concept_2d: {
    provider: string;
    prompt: string;
    negative_prompt: string;
    views: string[];
    seed: number;
    resolution: number;
    reference_image: string | null;
  };
  mesh_3d: {
    mode: GenerationMode;
    ai_provider: string;
    procedural: ProceduralParams;
    target_height_m: number;
    facing: string;
    pivot: string;
    lod_tris: number[];
    film_subdiv_ready: boolean;
  };
  textures: {
    game_resolution: number;
    film_resolution: number;
    maps: string[];
    udim_tiles: number;
    delight_albedo: boolean;
    style_preset: string;
  };
  rig: {
    enabled: boolean;
    template: string;
    facial_blendshapes: boolean;
    animations: string[];
  };
  export: {
    profiles: string[];
    godot_drop_in_path: string | null;
    film_asset_path: string | null;
  };
}

export interface StageResult {
  stage: StageName;
  status: StageStatus;
  cache_key: string;
  cache_hit: boolean;
  duration_ms: number;
  artifacts: Record<string, string>;
  metrics: Record<string, unknown>;
  message: string;
}

export interface QACheck {
  name: string;
  category: string;
  status: QAStatus;
  value: string;
  expected: string;
  detail: string;
}

export interface QAReport {
  asset_id: string;
  overall_status: QAStatus;
  passed: number;
  warned: number;
  failed: number;
  checks: QACheck[];
}

export interface BuildRecord {
  build_id: string;
  asset_id: string;
  version: string;
  started_at: string;
  completed_at: string | null;
  status: StageStatus;
  stages: StageResult[];
  qa_report: QAReport | null;
  outputs: Record<string, string>;
}

export interface AssetSummary {
  manifest: AssetManifest;
  latest_build: BuildRecord | null;
  published_versions: string[];
}

export interface HealthInfo {
  status: string;
  version: string;
  blender_available: boolean;
  blender_path: string | null;
  providers: Array<{
    id: string;
    kind: string;
    label: string;
    mode: string;
    description: string;
    requires_env: string[];
    configured: boolean;
  }>;
}
