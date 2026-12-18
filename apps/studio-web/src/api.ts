import type { AssetManifest, AssetSummary, BuildRecord, HealthInfo, StageName } from "./types";

const BASE = "";

export async function fetchHealth(): Promise<HealthInfo> {
  const res = await fetch(`${BASE}/api/health`);
  if (!res.ok) throw new Error(`Health check failed (${res.status})`);
  return res.json();
}

export async function fetchAssets(): Promise<AssetSummary[]> {
  const res = await fetch(`${BASE}/api/assets`);
  if (!res.ok) throw new Error(`Failed to fetch assets (${res.status})`);
  return res.json();
}

export async function fetchAsset(assetId: string): Promise<AssetSummary> {
  const res = await fetch(`${BASE}/api/assets/${assetId}`);
  if (!res.ok) throw new Error(`Failed to fetch asset ${assetId}`);
  return res.json();
}

export async function createAsset(manifest: AssetManifest): Promise<void> {
  const res = await fetch(`${BASE}/api/assets`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(manifest),
  });
  if (!res.ok) {
    const err = await res.text();
    throw new Error(`Create failed: ${err}`);
  }
}

export async function updateAsset(manifest: AssetManifest): Promise<void> {
  const res = await fetch(`${BASE}/api/assets/${manifest.id}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(manifest),
  });
  if (!res.ok) {
    const err = await res.text();
    throw new Error(`Update failed: ${err}`);
  }
}

export async function buildAsset(
  assetId: string,
  opts: { from_stage?: StageName | null; force_rebuild?: boolean } = {}
): Promise<BuildRecord> {
  const res = await fetch(`${BASE}/api/assets/${assetId}/build`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      from_stage: opts.from_stage ?? null,
      force_rebuild: opts.force_rebuild ?? false,
    }),
  });
  if (!res.ok) {
    const err = await res.text();
    throw new Error(`Build failed: ${err}`);
  }
  return res.json();
}

export async function publishAsset(assetId: string): Promise<{ published_versions: string[] }> {
  const res = await fetch(`${BASE}/api/assets/${assetId}/publish`, { method: "POST" });
  if (!res.ok) {
    const err = await res.text();
    throw new Error(`Publish failed: ${err}`);
  }
  return res.json();
}

export async function uploadConceptImage(assetId: string, file: File): Promise<{ manifest: AssetManifest }> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(`${BASE}/api/assets/${assetId}/concept-upload`, {
    method: "POST",
    body: form,
  });
  if (!res.ok) {
    const err = await res.text();
    throw new Error(`Upload failed: ${err}`);
  }
  return res.json();
}

export async function fetchUsdPreview(assetId: string): Promise<string> {
  const res = await fetch(`${BASE}/api/assets/${assetId}/usd-preview?max_lines=140`);
  if (!res.ok) return "# Build asset to inspect compiled Film OpenUSD (.usda) scene.";
  return res.text();
}

export function artifactUrl(assetId: string, key: string, cacheBust?: string): string {
  const q = cacheBust ? `?v=${encodeURIComponent(cacheBust)}` : "";
  return `${BASE}/api/assets/${assetId}/artifact/${key}${q}`;
}
