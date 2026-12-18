"""Automatic 4-view turnaround sheet slicer & silhouette extractor (Section 4 pre-flight compliance).

Separates neutral-grey (#808080) studio turnaround sheets into clean individual orthographic plates
(frontal_plate.png, three_quarter_plate.png, side_plate.png, back_plate.png) plus transparent RGBA
cutouts ready for Meshy, Tripo, or Hunyuan3D volumetric reconstruction without multi-view artifacts.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image


def slice_turnaround_sheet(sheet_path: Path, out_dir: Path) -> dict[str, Any]:
    """Detects foreground character columns on a studio backdrop and exports clean cropped plates."""
    out_dir.mkdir(parents=True, exist_ok=True)
    img = Image.open(sheet_path).convert("RGB")
    arr = np.asarray(img, dtype=np.float32)
    h, w, _ = arr.shape

    # Estimate studio backdrop RGB from the 4 image corners
    corners = np.vstack(
        [
            arr[:16, :16].reshape(-1, 3),
            arr[:16, -16:].reshape(-1, 3),
            arr[-16:, :16].reshape(-1, 3),
            arr[-16:, -16:].reshape(-1, 3),
        ]
    )
    bg_rgb = np.median(corners, axis=0)

    # Foreground distance mask from neutral backdrop
    dist = np.linalg.norm(arr - bg_rgb[None, None, :], axis=-1)
    fg_mask = dist > 18.0

    # Find horizontal connected spans (the 4 character views)
    col_density = fg_mask.mean(axis=0)
    active = col_density > 0.015
    spans: list[tuple[int, int]] = []
    in_span = False
    start = 0
    for x in range(w):
        if active[x] and not in_span:
            start = x
            in_span = True
        elif not active[x] and in_span:
            if x - start > w * 0.05:
                spans.append((start, x))
            in_span = False
    if in_span and w - start > w * 0.05:
        spans.append((start, w))

    # Fallback to 4 equal columns if background segmentation finds != 4 panels
    if len(spans) != 4:
        step = w // 4
        spans = [(i * step, (i + 1) * step) for i in range(4)]

    panel_names = ["frontal_plate", "three_quarter_plate", "side_plate", "back_plate"]
    artifacts: dict[str, str] = {}
    silhouettes: dict[str, list[float]] = {}

    pad_x = max(12, int(w * 0.012))
    pad_y = max(12, int(h * 0.02))

    for name, (x0, x1) in zip(panel_names, spans):
        cx0 = max(0, x0 - pad_x)
        cx1 = min(w, x1 + pad_x)
        sub_mask = fg_mask[:, cx0:cx1]
        ys = np.where(sub_mask.any(axis=1))[0]
        if len(ys) > 10:
            cy0 = max(0, int(ys[0]) - pad_y)
            cy1 = min(h, int(ys[-1]) + pad_y)
        else:
            cy0, cy1 = 0, h

        crop_rgb = img.crop((cx0, cy0, cx1, cy1))
        plate_path = out_dir / f"{name}.png"
        crop_rgb.save(plate_path, format="PNG")
        artifacts[name] = str(plate_path)

        # Save transparent RGBA cutout for frontal plate (ideal input for Meshy/Tripo/Hunyuan3D)
        if name == "frontal_plate":
            rgba = np.dstack([arr[cy0:cy1, cx0:cx1].astype(np.uint8), (fg_mask[cy0:cy1, cx0:cx1] * 255).astype(np.uint8)])
            cutout_path = out_dir / "frontal_plate_rgba.png"
            Image.fromarray(rgba, mode="RGBA").save(cutout_path, format="PNG")
            artifacts["frontal_plate_rgba"] = str(cutout_path)

        # Extract 24-bin normalized width profile from feet (0) to head (1) for silhouette QA
        m_crop = fg_mask[cy0:cy1, cx0:cx1]
        mh, mw = m_crop.shape
        bins = []
        for b in range(24):
            y_hi = int(mh * (1.0 - b / 24.0))
            y_lo = int(mh * (1.0 - (b + 1) / 24.0))
            row_slice = m_crop[max(0, y_lo) : max(1, y_hi), :]
            xs = np.where(row_slice.any(axis=0))[0]
            width_frac = float((xs[-1] - xs[0]) / max(mw, 1)) if len(xs) > 1 else 0.0
            bins.append(round(width_frac, 4))
        silhouettes[name] = bins

    return {
        "artifacts": artifacts,
        "bg_rgb": [round(float(c), 1) for c in bg_rgb],
        "panel_count": len(spans),
        "silhouettes": silhouettes,
    }
