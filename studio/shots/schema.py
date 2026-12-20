"""Pydantic v2 schema for multi-shot animated film production manifests."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field


class ShotCharacterSpec(BaseModel):
    asset_id: str
    location: tuple[float, float, float] = (0.0, 0.0, 0.0)
    rotation_z_deg: float = 0.0
    pose_preset: Literal[
        "poised_standing",
        "analytical_turn",
        "listening",
        "seated_armchair",
        "dramatic_reveal",
    ] = "poised_standing"
    speaking: bool = False
    on_twos: bool = False  # Step character animation at 12fps inside 24fps camera (Arcane/Spider-Verse feel)


class ShotCameraSpec(BaseModel):
    lens_mm: float = 50.0
    fstop: float = 3.2
    start_loc: tuple[float, float, float] = (0.0, -2.2, 1.48)
    end_loc: tuple[float, float, float] = (0.2, -1.8, 1.50)
    target_loc: tuple[float, float, float] = (0.0, 0.0, 1.46)


class ShotSpec(BaseModel):
    shot_id: str
    scene_id: str = "hypno_study_present"
    palette: Literal["hypno_study_present", "noir_1928"] = "hypno_study_present"
    description: str = ""
    duration_s: float = Field(default=3.0, gt=0.1)
    dialogue_wav: str | None = None
    dialogue_text: str = ""
    backdrop_image: str | None = None
    characters: list[ShotCharacterSpec] = Field(default_factory=list)
    camera: ShotCameraSpec = Field(default_factory=ShotCameraSpec)


class RenderProfileSpec(BaseModel):
    width: int = 1920
    height: int = 1080
    samples: int = 64
    fps: int = 24
    file_format: Literal["PNG", "OPEN_EXR_MULTILAYER"] = "OPEN_EXR_MULTILAYER"
    use_denoising: bool = True
    single_layer_beauty: bool = False


class MovieManifest(BaseModel):
    movie_id: str
    title: str
    fps: int = 24
    studio_root: str = "builds/echoes_of_1928"
    music_bed_wav: str | None = None
    render_profiles: dict[str, RenderProfileSpec] = Field(
        default_factory=lambda: {
            "animatic": RenderProfileSpec(
                width=640, height=360, samples=8, fps=12, file_format="PNG", use_denoising=False, single_layer_beauty=True
            ),
            "preview": RenderProfileSpec(
                width=768, height=432, samples=12, fps=16, file_format="PNG", use_denoising=False, single_layer_beauty=True
            ),
            "production": RenderProfileSpec(
                width=1920,
                height=1080,
                samples=96,
                fps=24,
                file_format="OPEN_EXR_MULTILAYER",
                use_denoising=True,
                single_layer_beauty=False,
            ),
        }
    )
    shots: list[ShotSpec] = Field(default_factory=list)


def load_movie_manifest(path: str | Path) -> MovieManifest:
    p = Path(path).resolve()
    data = yaml.safe_load(p.read_text(encoding="utf-8"))
    return MovieManifest.model_validate(data)
