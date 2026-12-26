#!/usr/bin/env bash
# One-command RunPod NVIDIA GPU setup & native 4K (3840x2160) 30-second master render.
# Downloads official Blender 4.2.5 LTS (includes NVIDIA OptiX + OpenImageDenoise + AgX),
# installs ffmpeg, renders all 720 native 4K frames, and muxes procedural stereo audio into MP4.
# Optional extra flags (after preset): --wireframe, --with-character
set -euo pipefail

BLENDER_VER="4.2.5"
BLENDER_DIR="/opt/blender-${BLENDER_VER}-linux-x64"
PRESET="${1:-4k_master}"
shift || true

echo "=== [1/3] Checking FFmpeg & system graphics libs ==="
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq ffmpeg curl xz-utils libxrender1 libxi6 libxkbcommon0 libsm6 libgl1

echo "=== [2/3] Installing official Blender ${BLENDER_VER} LTS (with OptiX + OpenImageDenoise) ==="
if [ ! -x "${BLENDER_DIR}/blender" ]; then
  curl -L --progress-bar "https://download.blender.org/release/Blender4.2/blender-${BLENDER_VER}-linux-x64.tar.xz" -o /tmp/blender.tar.xz
  tar -xf /tmp/blender.tar.xz -C /opt
  rm -f /tmp/blender.tar.xz
fi

nvidia-smi || true

echo "=== [3/3] Rendering native 4K 30s 100-acre master (${PRESET}) on GPU ==="
"${BLENDER_DIR}/blender" --background --python render_pipeline.py -- \
  --preset "$PRESET" \
  --device optix \
  --full-video \
  --save-blend \
  "$@"

echo "=== COMPLETE: output/redwood_cinema_100acres_${PRESET}*.mp4 ==="
