import React, { useEffect, useState } from "react";
import { Box, Cpu, FileCode2, Grid, Image, Layers, Plus, Sparkles } from "lucide-react";
import {
  artifactUrl,
  buildAsset,
  createAsset,
  fetchAssets,
  fetchHealth,
  publishAsset,
  updateAsset,
  uploadConceptImage,
} from "./api";
import { InspectorPanel } from "./components/InspectorPanel";
import { NewAssetModal } from "./components/NewAssetModal";
import { PipelineDagBar } from "./components/PipelineDagBar";
import { Viewport3D } from "./components/Viewport3D";
import { Workbench2D } from "./components/Workbench2D";
import type { AssetManifest, AssetSummary, HealthInfo, StageName } from "./types";

type WorkspaceTab = "viewport3d" | "concept" | "pbr" | "sprites" | "usd";

export default function App() {
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [assets, setAssets] = useState<AssetSummary[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [draft, setDraft] = useState<AssetManifest | null>(null);
  const [dirty, setDirty] = useState(false);
  const [tab, setTab] = useState<WorkspaceTab>("viewport3d");
  const [building, setBuilding] = useState(false);
  const [activeStage, setActiveStage] = useState<StageName | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [showNewModal, setShowNewModal] = useState(false);

  const selected = assets.find((a) => a.manifest.id === selectedId) || null;

  const showToast = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast((cur) => (cur === msg ? null : cur)), 3800);
  };

  const refreshAssets = async (preferId?: string) => {
    const list = await fetchAssets();
    setAssets(list);
    const nextId = preferId || selectedId || list[0]?.manifest.id || null;
    setSelectedId(nextId);
    const found = list.find((a) => a.manifest.id === nextId);
    if (found) {
      setDraft(structuredClone(found.manifest));
      setDirty(false);
    }
  };

  useEffect(() => {
    fetchHealth().then(setHealth).catch(() => {});
    refreshAssets().catch((err) => showToast(String(err)));

    // Subscribe to real-time pipeline WebSocket events
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(`${proto}//${window.location.host}/ws/events`);
    ws.onmessage = (ev) => {
      try {
        const data = JSON.parse(ev.data);
        if (data.type === "stage_started") {
          setActiveStage(data.stage as StageName);
        } else if (data.type === "build_completed" || data.type === "build_failed") {
          setActiveStage(null);
        }
      } catch {
        // Ignore malformed WS events
      }
    };
    return () => ws.close();
  }, []);

  const handleSelectAsset = (item: AssetSummary) => {
    setSelectedId(item.manifest.id);
    setDraft(structuredClone(item.manifest));
    setDirty(false);
  };

  const handleSaveAndBuild = async (fromStage: StageName | null = null) => {
    if (!draft) return;
    setBuilding(true);
    try {
      if (dirty) {
        await updateAsset(draft);
      }
      const record = await buildAsset(draft.id, { from_stage: fromStage });
      setAssets((prev) =>
        prev.map((a) => (a.manifest.id === draft.id ? { ...a, manifest: draft, latest_build: record } : a))
      );
      setDirty(false);
      showToast(`Built ${draft.name} — QA ${record.qa_report?.overall_status.toUpperCase() || "DONE"}`);
    } catch (err) {
      showToast(`Build error: ${String(err)}`);
    } finally {
      setBuilding(false);
      setActiveStage(null);
    }
  };

  const handlePublish = async () => {
    if (!draft) return;
    try {
      const res = await publishAsset(draft.id);
      setAssets((prev) =>
        prev.map((a) => (a.manifest.id === draft.id ? { ...a, published_versions: res.published_versions } : a))
      );
      showToast(`Published ${draft.id}@${draft.version} to Foundry Registry`);
    } catch (err) {
      showToast(String(err));
    }
  };

  const handleCreateAsset = async (manifest: AssetManifest) => {
    setShowNewModal(false);
    setBuilding(true);
    try {
      await createAsset(manifest);
      await refreshAssets(manifest.id);
      const record = await buildAsset(manifest.id);
      setAssets((prev) =>
        prev.map((a) => (a.manifest.id === manifest.id ? { ...a, manifest, latest_build: record } : a))
      );
      setDraft(structuredClone(manifest));
      setDirty(false);
      showToast(`Created & built ${manifest.name}`);
    } catch (err) {
      showToast(String(err));
    } finally {
      setBuilding(false);
      setActiveStage(null);
    }
  };

  const build = selected?.latest_build || null;
  const bust = build?.build_id;
  const glbUrls =
    selected && build
      ? {
          game_glb: build.outputs.game_glb ? artifactUrl(selected.manifest.id, "game_glb", bust) : undefined,
          game_glb_lod1: build.outputs.game_glb_lod1 ? artifactUrl(selected.manifest.id, "game_glb_lod1", bust) : undefined,
          game_glb_lod2: build.outputs.game_glb_lod2 ? artifactUrl(selected.manifest.id, "game_glb_lod2", bust) : undefined,
        }
      : {};

  const handleUploadConcept = async (file: File) => {
    if (!draft) return;
    try {
      const res = await uploadConceptImage(draft.id, file);
      setDraft(res.manifest);
      setAssets((prev) =>
        prev.map((a) => (a.manifest.id === draft.id ? { ...a, manifest: res.manifest } : a))
      );
      setDirty(false);
      showToast(`Uploaded 2D concept (${file.name}) — click Rebuild Asset to compile`);
    } catch (err) {
      showToast(String(err));
    }
  };

  return (
    <div className="studio-shell">
      <header className="topbar">
        <div className="brand">
          <div className="brand-badge">
            <Sparkles size={15} />
          </div>
          <div>
            <div>ASSET FOUNDRY</div>
            <div className="brand-sub">Hybrid 2D–3D Studio · Games (GLB/LOD) + Film (OpenUSD/UDIM)</div>
          </div>
        </div>

        <div className="topbar-right">
          {toast && <span className="pill info">{toast}</span>}
          <span className={`pill ${health?.blender_available ? "ok" : "info"}`}>
            <Cpu size={12} />
            {health?.blender_available ? "Blender Worker Active" : "Native Python 3D Engine"}
          </span>
          <button className="btn primary sm" onClick={() => setShowNewModal(true)}>
            <Plus size={13} /> New Asset
          </button>
        </div>
      </header>

      <div className="main-grid">
        <aside className="sidebar">
          <div className="panel-header">
            <span>Asset Catalog ({assets.length})</span>
          </div>
          <div className="asset-list">
            {assets.map((item) => {
              const m = item.manifest;
              const qa = item.latest_build?.qa_report?.overall_status;
              const portrait = item.latest_build?.outputs.portrait_2d;
              return (
                <button
                  key={m.id}
                  className={`asset-card ${selectedId === m.id ? "active" : ""}`}
                  onClick={() => handleSelectAsset(item)}
                >
                  {portrait ? (
                    <img
                      className="asset-thumb"
                      src={artifactUrl(m.id, "portrait_2d", item.latest_build?.build_id)}
                      alt={m.name}
                    />
                  ) : (
                    <div className="asset-thumb">
                      <Box size={18} />
                    </div>
                  )}
                  <div className="asset-meta">
                    <div className="asset-name">{m.name}</div>
                    <div className="asset-sub">
                      <span>{m.category}</span>
                      <span>·</span>
                      <span>{m.mesh_3d.target_height_m.toFixed(2)}m</span>
                      {qa && (
                        <span
                          style={{
                            color: qa === "pass" ? "#34d399" : qa === "warn" ? "#fbbf24" : "#f87171",
                            fontWeight: 700,
                          }}
                        >
                          {qa.toUpperCase()}
                        </span>
                      )}
                    </div>
                  </div>
                </button>
              );
            })}
          </div>
        </aside>

        <main className="workspace">
          <div className="workspace-tabs">
            <div className="tab-group">
              <button
                className={`tab-btn ${tab === "viewport3d" ? "active" : ""}`}
                onClick={() => setTab("viewport3d")}
              >
                <Box size={13} /> 3D Viewport
              </button>
              <button className={`tab-btn ${tab === "concept" ? "active" : ""}`} onClick={() => setTab("concept")}>
                <Image size={13} /> 2D Turnaround
              </button>
              <button className={`tab-btn ${tab === "pbr" ? "active" : ""}`} onClick={() => setTab("pbr")}>
                <Layers size={13} /> PBR Channels
              </button>
              <button className={`tab-btn ${tab === "sprites" ? "active" : ""}`} onClick={() => setTab("sprites")}>
                <Grid size={13} /> 2D Sprites
              </button>
              <button className={`tab-btn ${tab === "usd" ? "active" : ""}`} onClick={() => setTab("usd")}>
                <FileCode2 size={13} /> Film OpenUSD
              </button>
            </div>
            {draft && (
              <div style={{ fontSize: 11, color: "#94a3b8", fontFamily: "var(--font-mono)" }}>
                {draft.id} · {draft.mesh_3d.mode.toUpperCase()}
              </div>
            )}
          </div>

          {draft ? (
            tab === "viewport3d" ? (
              <Viewport3D
                glbUrls={glbUrls}
                assetHeightM={draft.mesh_3d.target_height_m}
                facing={draft.mesh_3d.facing}
                pivot={draft.mesh_3d.pivot}
              />
            ) : (
              <Workbench2D mode={tab} manifest={draft} build={build} />
            )
          ) : (
            <div style={{ flex: 1, display: "grid", placeItems: "center", color: "#8a99b2" }}>
              Select or create an asset to begin.
            </div>
          )}
        </main>

        {draft && (
          <InspectorPanel
            manifest={draft}
            build={build}
            providers={health?.providers || []}
            publishedVersions={selected?.published_versions || []}
            dirty={dirty}
            building={building}
            onChange={(next) => {
              setDraft(next);
              setDirty(true);
            }}
            onSaveAndBuild={() => handleSaveAndBuild(null)}
            onPublish={handlePublish}
            onUploadConcept={handleUploadConcept}
          />
        )}
      </div>

      <PipelineDagBar
        build={build}
        activeStage={activeStage}
        building={building}
        onRerunFrom={(stage) => handleSaveAndBuild(stage)}
      />

      {showNewModal && <NewAssetModal onClose={() => setShowNewModal(false)} onCreate={handleCreateAsset} />}
    </div>
  );
}
