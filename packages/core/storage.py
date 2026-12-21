"""Manifest loading, saving, and versioned local registry publishing/pulling."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

import yaml

from packages.core.schema import AssetManifest, ExportProfile, FoundryLockfile

FOUNDRY_ROOT = Path(__file__).resolve().parents[2]
SPECS_ASSETS_DIR = FOUNDRY_ROOT / "specs" / "assets"
CACHE_DIR = FOUNDRY_ROOT / ".foundry_cache"
REGISTRY_DIR = FOUNDRY_ROOT / ".foundry_registry"
BUILDS_DIR = FOUNDRY_ROOT / "builds"


def ensure_workspace_dirs(base_dir: Path = FOUNDRY_ROOT) -> None:
    for sub in (
        base_dir / "specs" / "assets",
        base_dir / ".foundry_cache",
        base_dir / ".foundry_registry",
        base_dir / "builds",
    ):
        sub.mkdir(parents=True, exist_ok=True)


def list_manifests(specs_dir: Path = SPECS_ASSETS_DIR) -> list[AssetManifest]:
    specs_dir.mkdir(parents=True, exist_ok=True)
    manifests: list[AssetManifest] = []
    for path in sorted(specs_dir.glob("*.yaml")):
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        if raw:
            manifests.append(AssetManifest.model_validate(raw))
    return manifests


def load_manifest(asset_id: str, specs_dir: Path = SPECS_ASSETS_DIR) -> AssetManifest:
    path = specs_dir / f"{asset_id}.yaml"
    if not path.exists():
        raise FileNotFoundError(f"Asset manifest not found: {path}")
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return AssetManifest.model_validate(raw)


def save_manifest(manifest: AssetManifest, specs_dir: Path = SPECS_ASSETS_DIR) -> Path:
    specs_dir.mkdir(parents=True, exist_ok=True)
    path = specs_dir / f"{manifest.id}.yaml"
    data = json.loads(manifest.model_dump_json())
    path.write_text(yaml.safe_dump(data, sort_keys=False, indent=2), encoding="utf-8")
    return path


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def publish_build(
    manifest: AssetManifest,
    outputs: dict[str, str],
    registry_dir: Path = REGISTRY_DIR,
) -> dict[str, Any]:
    """Publishes validated build outputs into a versioned immutable registry package."""
    pkg_dir = registry_dir / manifest.id / manifest.version
    if pkg_dir.exists():
        shutil.rmtree(pkg_dir)
    pkg_dir.mkdir(parents=True, exist_ok=True)

    published_files: dict[str, dict[str, str]] = {}
    for key, src_str in outputs.items():
        src = Path(src_str)
        if not src.exists():
            continue
        dst = pkg_dir / src.name
        shutil.copy2(src, dst)
        published_files[key] = {
            "path": str(dst),
            "filename": dst.name,
            "sha256": sha256_file(dst),
        }

    meta = {
        "asset_id": manifest.id,
        "name": manifest.name,
        "version": manifest.version,
        "category": manifest.category.value,
        "files": published_files,
        "manifest": json.loads(manifest.model_dump_json()),
    }
    (pkg_dir / "package.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


def sync_lockfile(lockfile_path: Path, registry_dir: Path = REGISTRY_DIR) -> list[dict[str, Any]]:
    """Syncs pinned assets from foundry.lock.json into a downstream game or film repo."""
    raw = json.loads(lockfile_path.read_text(encoding="utf-8"))
    lock = FoundryLockfile.model_validate(raw)
    target_root = lockfile_path.parent
    synced: list[dict[str, Any]] = []

    profile_file_key = {
        ExportProfile.GAME_GODOT: "game_glb",
        ExportProfile.GAME_UNREAL: "game_glb",
        ExportProfile.FILM_USD: "film_usd",
        ExportProfile.SPRITE_2D: "sprite_sheet",
        ExportProfile.CPP_ONESHOT: "cpp_oneshot_glb",
    }

    for entry in lock.assets:
        pkg_meta_path = registry_dir / entry.asset_id / entry.version / "package.json"
        if not pkg_meta_path.exists():
            raise FileNotFoundError(
                f"Published asset {entry.asset_id}@{entry.version} not found in {registry_dir}. "
                f"Run 'foundry publish {entry.asset_id}' first."
            )
        pkg_meta = json.loads(pkg_meta_path.read_text(encoding="utf-8"))
        file_key = profile_file_key[entry.profile]
        if file_key not in pkg_meta["files"]:
            raise KeyError(f"Profile {entry.profile.value} ({file_key}) missing from {entry.asset_id}@{entry.version}")
        src = Path(pkg_meta["files"][file_key]["path"])
        dst = target_root / entry.dest_path
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        synced.append(
            {
                "asset_id": entry.asset_id,
                "version": entry.version,
                "profile": entry.profile.value,
                "src": str(src),
                "dest": str(dst),
                "sha256": sha256_file(dst),
            }
        )
    return synced
