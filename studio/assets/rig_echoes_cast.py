#!/usr/bin/env python3
"""Auto-rigs Echoes of 1928 Tripo v3.1 Ultra characters with Mixamo humanoid skeletons via Tripo OpenAPI."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import httpx

FOUNDRY_ROOT = Path(__file__).resolve().parents[2]
if str(FOUNDRY_ROOT) not in sys.path:
    sys.path.insert(0, str(FOUNDRY_ROOT))

from packages.providers.mesh_3d.providers import call_tripo_rig_model

CAST = ["dr_arthur_crane", "julian_vance", "clara_voss", "thomas_hale", "victor_hale"]


def main() -> None:
    api_key = os.environ["TRIPO_API_KEY"]
    targets = sys.argv[1:] or CAST
    for cid in targets:
        metas = sorted((FOUNDRY_ROOT / ".foundry_cache" / cid / "synthesize_3d").glob("*/tripo_task_meta.json"))
        if not metas:
            raise FileNotFoundError(f"No Tripo task metadata found for {cid}")
        meta_p = metas[-1]
        tid = json.loads(meta_p.read_text(encoding="utf-8"))["task_id"]
        print(f"=== RIGGING {cid} (task {tid}) ===", flush=True)
        res = call_tripo_rig_model(tid, meta_p.parent, api_key, spec="mixamo", out_format="fbx")
        info = subprocess.run(["assimp", "info", res["rigged_path"]], capture_output=True, text=True).stdout
        summary = [l.strip() for l in info.splitlines() if "Bones:" in l or "Faces:" in l]
        mb = res["bytes"] / 1_000_000.0
        print(f"  OK {cid}: {mb:.2f} MB | {summary}", flush=True)

    r = httpx.get("https://api.tripo3d.ai/v2/openapi/user/balance", headers={"Authorization": "Bearer " + api_key})
    print("POST-RIG BALANCE:", r.text, flush=True)


if __name__ == "__main__":
    main()
