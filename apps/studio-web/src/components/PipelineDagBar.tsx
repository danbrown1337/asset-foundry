import React from "react";
import { CheckCircle2, Clock, Play, RefreshCw, XCircle, Zap } from "lucide-react";
import type { BuildRecord, StageName } from "../types";

const STAGE_LABELS: Array<{ key: StageName; label: string }> = [
  { key: "concept_2d", label: "1. 2D Concept" },
  { key: "synthesize_3d", label: "2. Hybrid 3D" },
  { key: "retopo_normalize", label: "3. Retopo & Norm" },
  { key: "uv_bake_pbr", label: "4. UV & PBR" },
  { key: "rig_animate", label: "5. Rig & Anim" },
  { key: "render_2d", label: "6. 2D Sprites" },
  { key: "validate_qa", label: "7. QA Gate" },
  { key: "export_targets", label: "8. Film & Game" },
];

interface PipelineDagBarProps {
  build: BuildRecord | null;
  activeStage: StageName | null;
  building: boolean;
  onRerunFrom: (stage: StageName) => void;
}

export const PipelineDagBar: React.FC<PipelineDagBarProps> = ({ build, activeStage, building, onRerunFrom }) => {
  const byStage = new Map((build?.stages || []).map((s) => [s.stage, s]));

  return (
    <div className="dag-bar">
      {STAGE_LABELS.map((item, idx) => {
        const res = byStage.get(item.key);
        const isRunning = activeStage === item.key;
        const status = isRunning ? "running" : res?.status || "pending";

        return (
          <React.Fragment key={item.key}>
            <button
              className={`dag-node ${status}`}
              disabled={building}
              onClick={() => onRerunFrom(item.key)}
              title={res ? `${res.message}\nClick to re-run pipeline from ${item.label}` : `Run from ${item.label}`}
            >
              {isRunning ? (
                <RefreshCw size={14} className="spin" color="#f59e0b" />
              ) : status === "cached" ? (
                <Zap size={14} color="#38bdf8" />
              ) : status === "completed" ? (
                <CheckCircle2 size={14} color="#10b981" />
              ) : status === "failed" ? (
                <XCircle size={14} color="#ef4444" />
              ) : (
                <Clock size={14} color="#64748b" />
              )}
              <div style={{ textAlign: "left", minWidth: 0 }}>
                <div style={{ fontSize: 11.5, fontWeight: 600, color: "#f1f5f9", whiteSpace: "nowrap" }}>
                  {item.label}
                </div>
                <div style={{ fontSize: 10, color: "#94a3b8", display: "flex", gap: 6, marginTop: 1 }}>
                  <span>{status === "cached" ? "CACHED" : status.toUpperCase()}</span>
                  {res && !isRunning && <span>{res.duration_ms}ms</span>}
                </div>
              </div>
              <Play size={10} color="#64748b" style={{ marginLeft: "auto" }} />
            </button>
            {idx < STAGE_LABELS.length - 1 && <span className="dag-arrow">→</span>}
          </React.Fragment>
        );
      })}
    </div>
  );
};
