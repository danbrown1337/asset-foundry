"""Plugin registry for swappable 2D, 3D, texture, rigging, and export providers."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class ProviderMeta:
    id: str
    kind: str  # concept_2d, mesh_3d, procedural, texture_pbr, exporter
    label: str
    mode: str  # local, api, hybrid
    description: str
    requires_env: list[str] = field(default_factory=list)
    handler: Callable[..., Any] | None = None


class ProviderRegistry:
    def __init__(self) -> None:
        self._providers: dict[tuple[str, str], ProviderMeta] = {}

    def register(self, meta: ProviderMeta) -> None:
        self._providers[(meta.kind, meta.id)] = meta

    def get(self, kind: str, provider_id: str) -> ProviderMeta:
        key = (kind, provider_id)
        if key not in self._providers:
            available = [pid for (k, pid) in self._providers if k == kind]
            raise KeyError(f"Unknown {kind} provider '{provider_id}'. Available: {available}")
        return self._providers[key]

    def list_by_kind(self, kind: str | None = None) -> list[dict[str, Any]]:
        items = []
        for meta in self._providers.values():
            if kind is None or meta.kind == kind:
                configured = all(bool(os.getenv(env_name)) for env_name in meta.requires_env)
                items.append(
                    {
                        "id": meta.id,
                        "kind": meta.kind,
                        "label": meta.label,
                        "mode": meta.mode,
                        "description": meta.description,
                        "requires_env": meta.requires_env,
                        "configured": configured,
                    }
                )
        return items


REGISTRY = ProviderRegistry()
