#!/usr/bin/env bash
# One-command native 4K (3840x2160) 30-second OptiX GPU render for local RTX 4070 / RTX 5080
# Requires: Official Blender 4.2+ (with OptiX + OpenImageDenoise) and ffmpeg on PATH.
# Optional extra flags (after preset): --wireframe, --with-character, --frames 1,280,520,720
set -euo pipefail

PRESET="${1:-4k_master}"
shift || true
BLENDER_BIN="${BLENDER_BIN:-blender}"

echo "=== Redwood Cinema 100-Acre Estate — Local RTX GPU Render (${PRESET}) ==="
echo "Tip: Resumable! If interrupted, re-run this script to pick up at the last unrendered frame."

"$BLENDER_BIN" --background --python render_pipeline.py -- \
  --preset "$PRESET" \
  --device auto \
  --full-video \
  --save-blend \
  "$@"

echo "Done! Output video in: output/redwood_cinema_100acres_${PRESET}*.mp4"
