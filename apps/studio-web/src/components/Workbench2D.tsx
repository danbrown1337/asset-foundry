import React, { useEffect, useState } from "react";
import { Download } from "lucide-react";
import { artifactUrl, fetchUsdPreview } from "../api";
import type { AssetManifest, BuildRecord } from "../types";

interface Workbench2DProps {
  mode: "concept" | "pbr" | "sprites" | "usd";
  manifest: AssetManifest;
  build: BuildRecord | null;
}

const PBR_KEYS = ["albedo", "normal", "roughness", "metallic", "ao", "height", "emissive", "orm"];

export const Workbench2D: React.FC<Workbench2DProps> = ({ mode, manifest, build }) => {
  const [usdText, setUsdText] = useState<string>("");
  const bust = build?.build_id;

  useEffect(() => {
    if (mode === "usd" && build?.outputs.film_usd) {
      fetchUsdPreview(manifest.id).then(setUsdText);
    }
  }, [mode, manifest.id, build?.build_id]);

  if (!build) {
    return (
      <div className="workbench-scroll" style={{ justifyContent: "center", alignItems: "center", color: "#8a99b2" }}>
        Build this asset to generate 2D turnarounds, PBR maps, sprites, and Film OpenUSD outputs.
      </div>
    );
  }

  if (mode === "concept") {
    return (
      <div className="workbench-scroll">
        <div className="section-card">
          <div className="section-title">
            <span>2D Orthographic Concept &amp; Turnaround Sheet</span>
            {build.outputs.turnaround_sheet && (
              <a
                className="btn sm"
                href={artifactUrl(manifest.id, "turnaround_sheet", bust)}
                download={`${manifest.id}_turnaround.png`}
              >
                <Download size={12} /> Download PNG
              </a>
            )}
          </div>
          {build.outputs.turnaround_sheet ? (
            <img
              src={artifactUrl(manifest.id, "turnaround_sheet", bust)}
              alt="2D Turnaround Sheet"
              style={{ width: "100%", borderRadius: 8, border: "1px solid #262f42" }}
            />
          ) : (
            <div style={{ color: "#8a99b2" }}>No turnaround sheet generated yet.</div>
          )}
          <div style={{ fontSize: 11.5, color: "#94a3b8" }}>
            <strong>Prompt:</strong> {manifest.concept_2d.prompt}
          </div>
        </div>
        {build.outputs.frontal_plate && (
          <div className="section-card">
            <div className="section-title">
              <span>Pre-Flight Cropped Orthographic Plates (2D→3D Ingestion Ready)</span>
              {build.outputs.frontal_plate_rgba && (
                <a
                  className="btn sm primary"
                  href={artifactUrl(manifest.id, "frontal_plate_rgba", bust)}
                  download={`${manifest.id}_frontal_rgba.png`}
                >
                  <Download size={12} /> Frontal RGBA Cutout
                </a>
              )}
            </div>
            <div className="pbr-grid">
              {(["frontal_plate", "three_quarter_plate", "side_plate", "back_plate"] as const)
                .filter((k) => Boolean(build.outputs[k]))
                .map((k) => (
                  <div key={k} className="pbr-tile">
                    <img
                      src={artifactUrl(manifest.id, k, bust)}
                      alt={k}
                      style={{ objectFit: "contain", background: "#7e7e7e" }}
                    />
                    <div className="pbr-tile-caption">
                      <span>{k.replace(/_/g, " ")}</span>
                      <a
                        href={artifactUrl(manifest.id, k, bust)}
                        download={`${manifest.id}_${k}.png`}
                        style={{ color: "#38bdf8", textDecoration: "none" }}
                      >
                        PNG
                      </a>
                    </div>
                  </div>
                ))}
            </div>
          </div>
        )}
      </div>
    );
  }

  if (mode === "pbr") {
    const present = PBR_KEYS.filter((k) => Boolean(build.outputs[k]));
    return (
      <div className="workbench-scroll">
        <div className="field-row">
          <div style={{ color: "#cbd5e1", fontWeight: 600 }}>
            PBR Material Channels — Game {manifest.textures.game_resolution}px / Film {manifest.textures.film_resolution}px (
            {manifest.textures.udim_tiles} UDIM{manifest.textures.udim_tiles > 1 ? "s" : ""})
          </div>
          <span className="pill info">Delight Albedo: {manifest.textures.delight_albedo ? "ON" : "OFF"}</span>
        </div>
        <div className="pbr-grid">
          {present.map((key) => (
            <div key={key} className="pbr-tile">
              <img src={artifactUrl(manifest.id, key, bust)} alt={key} />
              <div className="pbr-tile-caption">
                <span>{key}</span>
                <a
                  href={artifactUrl(manifest.id, key, bust)}
                  download={`${manifest.id}_${key}.png`}
                  style={{ color: "#38bdf8", textDecoration: "none" }}
                >
                  PNG
                </a>
              </div>
            </div>
          ))}
        </div>
      </div>
    );
  }

  if (mode === "sprites") {
    return (
      <div className="workbench-scroll">
        <div style={{ display: "grid", gridTemplateColumns: "2fr 1fr", gap: 14 }}>
          <div className="section-card">
            <div className="section-title">
              <span>8-Direction Orthographic Sprite Sheet (Albedo + Normal)</span>
              {build.outputs.sprite_sheet && (
                <a
                  className="btn sm"
                  href={artifactUrl(manifest.id, "sprite_sheet", bust)}
                  download={`${manifest.id}_sprites.png`}
                >
                  <Download size={12} /> Sheet
                </a>
              )}
            </div>
            {build.outputs.sprite_sheet && (
              <img
                src={artifactUrl(manifest.id, "sprite_sheet", bust)}
                alt="2D Sprite Sheet"
                style={{ width: "100%", borderRadius: 6, border: "1px solid #262f42" }}
              />
            )}
            {build.outputs.sprite_normal_sheet && (
              <img
                src={artifactUrl(manifest.id, "sprite_normal_sheet", bust)}
                alt="2D Normal Sprite Sheet"
                style={{ width: "100%", borderRadius: 6, border: "1px solid #262f42" }}
              />
            )}
          </div>

          <div className="section-card">
            <div className="section-title">
              <span>512px Hero UI Portrait</span>
              {build.outputs.portrait_2d && (
                <a
                  className="btn sm"
                  href={artifactUrl(manifest.id, "portrait_2d", bust)}
                  download={`${manifest.id}_portrait.png`}
                >
                  <Download size={12} /> PNG
                </a>
              )}
            </div>
            {build.outputs.portrait_2d && (
              <img
                src={artifactUrl(manifest.id, "portrait_2d", bust)}
                alt="Hero Portrait"
                style={{ width: "100%", borderRadius: 8, border: "1px solid #262f42" }}
              />
            )}
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="workbench-scroll">
      <div className="section-card">
        <div className="section-title">
          <span>Film / VFX OpenUSD Assembly ({manifest.id}.usda)</span>
          <div style={{ display: "flex", gap: 6 }}>
            {build.outputs.film_usd && (
              <a
                className="btn sm primary"
                href={artifactUrl(manifest.id, "film_usd", bust)}
                download={`${manifest.id}.usda`}
              >
                <Download size={12} /> Download .USDA
              </a>
            )}
            {build.outputs.film_package_json && (
              <a
                className="btn sm"
                href={artifactUrl(manifest.id, "film_package_json", bust)}
                download={`${manifest.id}_film_package.json`}
              >
                Metadata JSON
              </a>
            )}
          </div>
        </div>
        <pre className="code-preview">{usdText || "Loading OpenUSD preview..."}</pre>
      </div>
    </div>
  );
};
