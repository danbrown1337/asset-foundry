"""Content-addressed cache for deterministic, resumable pipeline stages."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from packages.core.schema import StageName, StageResult


class ArtifactCache:
    """Stores stage outputs indexed by SHA-256 of inputs + parameters."""

    def __init__(self, root_dir: Path) -> None:
        self.root_dir = root_dir
        self.root_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def compute_key(asset_id: str, stage: StageName, payload: dict[str, Any], upstream_keys: list[str]) -> str:
        canonical = json.dumps(
            {
                "asset_id": asset_id,
                "stage": stage.value,
                "payload": payload,
                "upstream": upstream_keys,
            },
            sort_keys=True,
            default=str,
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]

    def stage_dir(self, asset_id: str, stage: StageName, cache_key: str) -> Path:
        path = self.root_dir / asset_id / stage.value / cache_key
        path.mkdir(parents=True, exist_ok=True)
        return path

    def get(self, asset_id: str, stage: StageName, cache_key: str) -> StageResult | None:
        meta_path = self.root_dir / asset_id / stage.value / cache_key / "stage_result.json"
        if not meta_path.exists():
            return None
        try:
            data = json.loads(meta_path.read_text(encoding="utf-8"))
            result = StageResult.model_validate(data)
            # Verify all referenced artifact files still exist on disk
            for artifact_path in result.artifacts.values():
                if not Path(artifact_path).exists():
                    return None
            return result
        except Exception:
            return None

    def put(self, asset_id: str, stage: StageName, cache_key: str, result: StageResult) -> Path:
        out_dir = self.stage_dir(asset_id, stage, cache_key)
        meta_path = out_dir / "stage_result.json"
        meta_path.write_text(result.model_dump_json(indent=2), encoding="utf-8")
        return meta_path
