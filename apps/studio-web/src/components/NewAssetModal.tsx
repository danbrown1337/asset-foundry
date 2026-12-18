import React, { useState } from "react";
import { X } from "lucide-react";
import type { AssetManifest } from "../types";

interface NewAssetModalProps {
  onClose: () => void;
  onCreate: (manifest: AssetManifest) => void;
}

export const NewAssetModal: React.FC<NewAssetModalProps> = ({ onClose, onCreate }) => {
  const [name, setName] = useState("Obsidian Relic Altar");
  const [category, setCategory] = useState<AssetManifest["category"]>("prop");
  const [archetype, setArchetype] = useState("relic_prop");
  const [heightM, setHeightM] = useState(1.9);
  const [prompt, setPrompt] = useState("ornate gothic obsidian relic altar with floating emerald soul crystal");

  const slug = name
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_|_$/g, "") || "new_asset";

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const manifest: AssetManifest = {
      id: slug,
      name,
      version: "0.1.0",
      category,
      style_bible: "gothic_pbr",
      description: `Created interactively in Asset Foundry Studio (${archetype}).`,
      tags: ["studio-created", category],
      concept_2d: {
        provider: "procedural_turnaround",
        prompt,
        negative_prompt: "blurry, deformed, watermark",
        views: ["front", "side", "back", "three_quarter"],
        seed: Math.floor(Math.random() * 90000) + 1000,
        resolution: 1024,
        reference_image: null,
      },
      mesh_3d: {
        mode: "hybrid",
        ai_provider: "local_stub",
        procedural: {
          archetype,
          primary_color: archetype === "relic_prop" ? "#47444d" : "#c9c2b2",
          secondary_color: "#2c2832",
          emissive_color: archetype === "fps_weapon" ? "#f97316" : "#10b981",
          bulk: 1.0,
          armor_coverage: 0.65,
          horn_or_barrel_scale: 1.05,
          detail_density: 0.75,
          wear_amount: 0.32,
          metallic_level: archetype === "fps_weapon" ? 0.85 : 0.45,
          subdivision_level: 2,
          seed: Math.floor(Math.random() * 90000) + 1000,
        },
        target_height_m: heightM,
        facing: "-Z",
        pivot: archetype === "fps_weapon" ? "center" : "bottom_center",
        lod_tris: [25000, 10000, 3500],
        film_subdiv_ready: true,
      },
      textures: {
        game_resolution: 1024,
        film_resolution: 2048,
        maps: ["albedo", "normal", "roughness", "metallic", "ao", "height", "emissive"],
        udim_tiles: category === "character" ? 4 : 1,
        delight_albedo: true,
        style_preset: archetype === "fps_weapon" ? "brushed_steel" : "gothic_pbr",
      },
      rig: {
        enabled: category !== "prop",
        template: archetype === "fps_weapon" ? "fps_weapon" : "biped_heavy",
        facial_blendshapes: category === "character",
        animations: archetype === "fps_weapon" ? ["Idle", "Fire", "Reload"] : ["Idle", "Walk", "Attack"],
      },
      export: {
        profiles: ["film_usd", "game_godot", "sprite_2d"],
        godot_drop_in_path: `assets/models/${category}s/${slug}.glb`,
        film_asset_path: `shots/assets/${slug}/${slug}.usda`,
      },
    };
    onCreate(manifest);
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <form className="modal-card" onClick={(e) => e.stopPropagation()} onSubmit={handleSubmit}>
        <div className="field-row">
          <strong style={{ fontSize: 14 }}>Create New 2D–3D Asset</strong>
          <button type="button" className="btn sm" onClick={onClose}>
            <X size={13} />
          </button>
        </div>

        <div className="field">
          <label>Asset Name (ID: {slug})</label>
          <input type="text" value={name} onChange={(e) => setName(e.target.value)} required />
        </div>

        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
          <div className="field">
            <label>Category</label>
            <select value={category} onChange={(e) => setCategory(e.target.value as AssetManifest["category"])}>
              <option value="character">Character</option>
              <option value="enemy">Enemy</option>
              <option value="weapon">Weapon</option>
              <option value="prop">Prop</option>
            </select>
          </div>
          <div className="field">
            <label>Procedural / Hybrid Archetype</label>
            <select value={archetype} onChange={(e) => setArchetype(e.target.value)}>
              <option value="gothic_creature">Gothic Creature</option>
              <option value="hero_sentinel">Hero Sentinel</option>
              <option value="fps_weapon">FPS Weapon</option>
              <option value="relic_prop">Gothic Relic Prop</option>
            </select>
          </div>
        </div>

        <div className="field">
          <label>Target Height (meters)</label>
          <input
            type="number"
            step="0.05"
            min="0.15"
            max="10"
            value={heightM}
            onChange={(e) => setHeightM(parseFloat(e.target.value) || 1.8)}
          />
        </div>

        <div className="field">
          <label>2D Concept Prompt</label>
          <textarea value={prompt} onChange={(e) => setPrompt(e.target.value)} />
        </div>

        <div className="field-row" style={{ justifyContent: "flex-end", marginTop: 4 }}>
          <button type="button" className="btn" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className="btn primary">
            Create &amp; Build Asset
          </button>
        </div>
      </form>
    </div>
  );
};
