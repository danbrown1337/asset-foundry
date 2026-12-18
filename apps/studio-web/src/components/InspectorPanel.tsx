import React, { useRef, useState } from "react";
import { CheckCircle2, Download, Film, Gamepad2, PackageCheck, RefreshCw, Shuffle, Sliders, ShieldCheck, Upload } from "lucide-react";
import { artifactUrl } from "../api";
import type { AssetManifest, BuildRecord, GenerationMode, HealthInfo } from "../types";

interface InspectorPanelProps {
  manifest: AssetManifest;
  build: BuildRecord | null;
  providers: HealthInfo["providers"];
  publishedVersions: string[];
  dirty: boolean;
  building: boolean;
  onChange: (next: AssetManifest) => void;
  onSaveAndBuild: () => void;
  onPublish: () => void;
  onUploadConcept: (file: File) => void;
}

export const InspectorPanel: React.FC<InspectorPanelProps> = ({
  manifest,
  build,
  providers,
  publishedVersions,
  dirty,
  building,
  onChange,
  onSaveAndBuild,
  onPublish,
  onUploadConcept,
}) => {
  const [tab, setTab] = useState<"params" | "qa">("params");
  const uploadRef = useRef<HTMLInputElement | null>(null);
  const p = manifest.mesh_3d.procedural;
  const bust = build?.build_id;
  const conceptProviders = providers.filter((pr) => pr.kind === "concept_2d");
  const meshProviders = providers.filter((pr) => pr.kind === "mesh_3d");

  const updateProc = (patch: Partial<typeof p>) =>
    onChange({
      ...manifest,
      mesh_3d: { ...manifest.mesh_3d, procedural: { ...p, ...patch } },
    });

  return (
    <aside className="inspector">
      <div className="panel-header" style={{ padding: "6px 10px" }}>
        <div className="tab-group">
          <button className={`tab-btn ${tab === "params" ? "active" : ""}`} onClick={() => setTab("params")}>
            <Sliders size={13} /> Hybrid Studio
          </button>
          <button className={`tab-btn ${tab === "qa" ? "active" : ""}`} onClick={() => setTab("qa")}>
            <ShieldCheck size={13} /> QA &amp; Export
          </button>
        </div>
      </div>

      {tab === "params" ? (
        <div className="inspector-body">
          <div className="section-card">
            <div className="section-title">
              <span>Generation Mode &amp; AI Backends</span>
              <span className="pill info">v{manifest.version}</span>
            </div>

            <div className="field">
              <label>Hybrid Pipeline Mode</label>
              <select
                value={manifest.mesh_3d.mode}
                onChange={(e) =>
                  onChange({
                    ...manifest,
                    mesh_3d: { ...manifest.mesh_3d, mode: e.target.value as GenerationMode },
                  })
                }
              >
                <option value="hybrid">Hybrid (AI 2D→3D Organic + Procedural Kitbash)</option>
                <option value="procedural">Pure Procedural (Parametric Geometry)</option>
                <option value="ai">AI 2D→3D (Local ComfyUI / Cloud API)</option>
              </select>
            </div>

            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
              <div className="field">
                <label>2D Concept Provider</label>
                <select
                  value={manifest.concept_2d.provider}
                  onChange={(e) =>
                    onChange({
                      ...manifest,
                      concept_2d: { ...manifest.concept_2d, provider: e.target.value },
                    })
                  }
                >
                  {conceptProviders.length > 0 ? (
                    conceptProviders.map((pr) => (
                      <option key={pr.id} value={pr.id}>
                        {pr.label} {pr.configured ? "✓" : `(${pr.requires_env.join(",")})`}
                      </option>
                    ))
                  ) : (
                    <option value={manifest.concept_2d.provider}>{manifest.concept_2d.provider}</option>
                  )}
                </select>
              </div>
              <div className="field">
                <label>3D AI Mesh Backend</label>
                <select
                  value={manifest.mesh_3d.ai_provider}
                  onChange={(e) =>
                    onChange({
                      ...manifest,
                      mesh_3d: { ...manifest.mesh_3d, ai_provider: e.target.value },
                    })
                  }
                >
                  {meshProviders.length > 0 ? (
                    meshProviders.map((pr) => (
                      <option key={pr.id} value={pr.id}>
                        {pr.label} {pr.configured ? "✓" : `(${pr.requires_env.join(",")})`}
                      </option>
                    ))
                  ) : (
                    <option value={manifest.mesh_3d.ai_provider}>{manifest.mesh_3d.ai_provider}</option>
                  )}
                </select>
              </div>
            </div>

            <div className="field">
              <label>Base Archetype</label>
              <select value={p.archetype} onChange={(e) => updateProc({ archetype: e.target.value })}>
                <option value="cinematic_1928">Cinematic 1928 Character (A-Pose Film)</option>
                <option value="gothic_creature">Gothic Creature / Beast</option>
                <option value="hero_sentinel">Hero Character / Sentinel</option>
                <option value="fps_weapon">FPS Hard-Surface Weapon</option>
                <option value="relic_prop">Gothic Relic / Architecture Prop</option>
              </select>
            </div>

            <div className="field">
              <div className="field-row">
                <label>2D Concept &amp; Art Direction Prompt</label>
                <button type="button" className="btn sm" onClick={() => uploadRef.current?.click()}>
                  <Upload size={11} /> Upload 2D Ref
                </button>
                <input
                  ref={uploadRef}
                  type="file"
                  accept="image/png,image/jpeg,image/webp"
                  style={{ display: "none" }}
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) onUploadConcept(f);
                    e.target.value = "";
                  }}
                />
              </div>
              <textarea
                value={manifest.concept_2d.prompt}
                onChange={(e) =>
                  onChange({
                    ...manifest,
                    concept_2d: { ...manifest.concept_2d, prompt: e.target.value },
                  })
                }
              />
            </div>
          </div>

          <div className="section-card">
            <div className="section-title">
              <span>Parametric Silhouette &amp; Scale</span>
              <button
                className="btn sm"
                onClick={() => {
                  const s = Math.floor(Math.random() * 99999);
                  onChange({
                    ...manifest,
                    concept_2d: { ...manifest.concept_2d, seed: s },
                    mesh_3d: { ...manifest.mesh_3d, procedural: { ...p, seed: s } },
                  });
                }}
              >
                <Shuffle size={11} /> Seed {p.seed}
              </button>
            </div>

            <div className="field">
              <div className="field-row">
                <label>Real-World Height (m)</label>
                <span className="val">{manifest.mesh_3d.target_height_m.toFixed(2)}m</span>
              </div>
              <input
                type="range"
                min={0.2}
                max={5.0}
                step={0.02}
                value={manifest.mesh_3d.target_height_m}
                onChange={(e) =>
                  onChange({
                    ...manifest,
                    mesh_3d: { ...manifest.mesh_3d, target_height_m: parseFloat(e.target.value) },
                  })
                }
              />
            </div>

            <div className="field">
              <div className="field-row">
                <label>Mass / Bulk</label>
                <span className="val">{p.bulk.toFixed(2)}×</span>
              </div>
              <input
                type="range"
                min={0.6}
                max={1.8}
                step={0.05}
                value={p.bulk}
                onChange={(e) => updateProc({ bulk: parseFloat(e.target.value) })}
              />
            </div>

            <div className="field">
              <div className="field-row">
                <label>Armor / Hard-Surface Kitbash</label>
                <span className="val">{Math.round(p.armor_coverage * 100)}%</span>
              </div>
              <input
                type="range"
                min={0}
                max={1}
                step={0.05}
                value={p.armor_coverage}
                onChange={(e) => updateProc({ armor_coverage: parseFloat(e.target.value) })}
              />
            </div>

            <div className="field">
              <div className="field-row">
                <label>Horns / Wings / Barrel Scale</label>
                <span className="val">{p.horn_or_barrel_scale.toFixed(2)}×</span>
              </div>
              <input
                type="range"
                min={0.4}
                max={2.2}
                step={0.05}
                value={p.horn_or_barrel_scale}
                onChange={(e) => updateProc({ horn_or_barrel_scale: parseFloat(e.target.value) })}
              />
            </div>

            <div className="field">
              <div className="field-row">
                <label>Metallic / Weathering</label>
                <span className="val">
                  M:{Math.round(p.metallic_level * 100)}% W:{Math.round(p.wear_amount * 100)}%
                </span>
              </div>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
                <input
                  type="range"
                  min={0}
                  max={1}
                  step={0.05}
                  value={p.metallic_level}
                  onChange={(e) => updateProc({ metallic_level: parseFloat(e.target.value) })}
                />
                <input
                  type="range"
                  min={0}
                  max={1}
                  step={0.05}
                  value={p.wear_amount}
                  onChange={(e) => updateProc({ wear_amount: parseFloat(e.target.value) })}
                />
              </div>
            </div>

            <div className="field-row" style={{ marginTop: 4 }}>
              <label style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 11 }}>
                <input
                  type="color"
                  value={p.primary_color}
                  onChange={(e) => updateProc({ primary_color: e.target.value })}
                />
                Primary
              </label>
              <label style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 11 }}>
                <input
                  type="color"
                  value={p.secondary_color}
                  onChange={(e) => updateProc({ secondary_color: e.target.value })}
                />
                Armor
              </label>
              <label style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 11 }}>
                <input
                  type="color"
                  value={p.emissive_color}
                  onChange={(e) => updateProc({ emissive_color: e.target.value })}
                />
                Emissive
              </label>
            </div>
          </div>

          <div className="section-card">
            <div className="section-title">
              <span>Film &amp; Game Target Settings</span>
            </div>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
              <div className="field">
                <label>PBR Style</label>
                <select
                  value={manifest.textures.style_preset}
                  onChange={(e) =>
                    onChange({
                      ...manifest,
                      textures: { ...manifest.textures, style_preset: e.target.value },
                    })
                  }
                >
                  <option value="gothic_pbr">Gothic Stone/Bone</option>
                  <option value="brushed_steel">Brushed Steel</option>
                  <option value="organic_chitin">Organic Chitin</option>
                  <option value="painted_film">Painted Film</option>
                </select>
              </div>
              <div className="field">
                <label>Film UDIM Tiles</label>
                <select
                  value={manifest.textures.udim_tiles}
                  onChange={(e) =>
                    onChange({
                      ...manifest,
                      textures: { ...manifest.textures, udim_tiles: parseInt(e.target.value, 10) },
                    })
                  }
                >
                  <option value={1}>1 Tile (Single)</option>
                  <option value={2}>2 UDIMs</option>
                  <option value={4}>4 UDIMs (Hero)</option>
                  <option value={8}>8 UDIMs (Feature)</option>
                </select>
              </div>
            </div>
            <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 11.5, color: "#cbd5e1" }}>
              <input
                type="checkbox"
                checked={manifest.rig.facial_blendshapes}
                onChange={(e) =>
                  onChange({
                    ...manifest,
                    rig: { ...manifest.rig, facial_blendshapes: e.target.checked },
                  })
                }
              />
              Include ARKit / FACS Facial Blendshapes (Film + Cinematics)
            </label>
          </div>
        </div>
      ) : (
        <div className="inspector-body">
          <div className="section-card">
            <div className="section-title">
              <span>Dual-Target Export Bundles</span>
              {publishedVersions.length > 0 && (
                <span className="pill ok">Published: v{publishedVersions[publishedVersions.length - 1]}</span>
              )}
            </div>

            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              <div style={{ fontSize: 11, color: "#94a3b8", display: "flex", alignItems: "center", gap: 6 }}>
                <Gamepad2 size={13} color="#38bdf8" /> <strong>GAME ENGINE PROFILE (Godot / Unreal / Unity)</strong>
              </div>
              <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                {build?.outputs.game_glb && (
                  <a
                    className="btn sm"
                    href={artifactUrl(manifest.id, "game_glb", bust)}
                    download={`${manifest.id}.glb`}
                  >
                    <Download size={11} /> LOD0 .GLB
                  </a>
                )}
                {build?.outputs.game_glb_lod1 && (
                  <a
                    className="btn sm"
                    href={artifactUrl(manifest.id, "game_glb_lod1", bust)}
                    download={`${manifest.id}_lod1.glb`}
                  >
                    LOD1 .GLB
                  </a>
                )}
                {build?.outputs.game_glb_lod2 && (
                  <a
                    className="btn sm"
                    href={artifactUrl(manifest.id, "game_glb_lod2", bust)}
                    download={`${manifest.id}_lod2.glb`}
                  >
                    LOD2 .GLB
                  </a>
                )}
              </div>
              {manifest.export.godot_drop_in_path && (
                <div style={{ fontSize: 10.5, fontFamily: "var(--font-mono)", color: "#7dd3fc" }}>
                  Drop-in: {manifest.export.godot_drop_in_path}
                </div>
              )}

              <div
                style={{
                  fontSize: 11,
                  color: "#94a3b8",
                  display: "flex",
                  alignItems: "center",
                  gap: 6,
                  marginTop: 6,
                }}
              >
                <Film size={13} color="#818cf8" /> <strong>FILM / VFX PROFILE (OpenUSD + Subdiv + UDIM)</strong>
              </div>
              <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                {build?.outputs.film_usd && (
                  <a
                    className="btn sm"
                    href={artifactUrl(manifest.id, "film_usd", bust)}
                    download={`${manifest.id}.usda`}
                  >
                    <Download size={11} /> Master .USDA
                  </a>
                )}
                {build?.outputs.film_package_json && (
                  <a
                    className="btn sm"
                    href={artifactUrl(manifest.id, "film_package_json", bust)}
                    download={`${manifest.id}_film_package.json`}
                  >
                    Film Package JSON
                  </a>
                )}
              </div>

              <button className="btn primary" style={{ marginTop: 6 }} disabled={!build || building} onClick={onPublish}>
                <PackageCheck size={14} /> Publish v{manifest.version} to Registry
              </button>
            </div>
          </div>

          <div className="section-card">
            <div className="section-title">
              <span>Automated QA Gates</span>
              {build?.qa_report && (
                <span className={`pill ${build.qa_report.overall_status === "pass" ? "ok" : "warn"}`}>
                  {build.qa_report.passed}/{build.qa_report.checks.length} PASS
                </span>
              )}
            </div>
            {build?.qa_report ? (
              <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                {build.qa_report.checks.map((c) => (
                  <div key={c.name} className="qa-item">
                    <div>
                      <div style={{ fontWeight: 600, fontSize: 11.5 }}>{c.name}</div>
                      <div style={{ fontSize: 10.5, color: "#94a3b8" }}>{c.detail || c.expected}</div>
                    </div>
                    <div style={{ textAlign: "right" }}>
                      <span
                        className={`pill ${c.status === "pass" ? "ok" : c.status === "warn" ? "warn" : "err"}`}
                        style={{ padding: "2px 7px" }}
                      >
                        {c.status.toUpperCase()}
                      </span>
                      <div style={{ fontSize: 10, fontFamily: "var(--font-mono)", color: "#cbd5e1", marginTop: 3 }}>
                        {c.value}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <div style={{ color: "#8a99b2", fontSize: 12 }}>Run a build to execute automated Film + Game QA checks.</div>
            )}
          </div>
        </div>
      )}

      <div style={{ padding: 12, borderTop: "1px solid var(--border)", display: "flex", gap: 8 }}>
        <button className="btn primary" style={{ flex: 1 }} disabled={building} onClick={onSaveAndBuild}>
          {building ? <RefreshCw size={14} className="spin" /> : <CheckCircle2 size={14} />}
          {building ? "Compiling..." : dirty ? "Save & Rebuild Asset" : "Rebuild Asset"}
        </button>
      </div>
    </aside>
  );
};
