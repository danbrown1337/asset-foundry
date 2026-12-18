#!/usr/bin/env bash
# Sync validated Echoes of 1928 3D deliverables from Asset Foundry (or Google Drive) onto your local Atlas NAS.
#
# Usage (on your home workstation / Atlas NAS):
#   ./scripts/sync_to_atlas.sh /mnt/atlas/projects/echoes_of_1928
#   # or over SSH/rsync to Atlas:
#   ./scripts/sync_to_atlas.sh user@atlas.local:/volume1/studio/echoes_of_1928

set -euo pipefail

DEST="${1:-/mnt/atlas/echoes_of_1928}"
SRC="$(cd "$(dirname "$0")/.." && pwd)/builds/echoes_of_1928/assets/characters/"

if [[ ! -d "$SRC" ]]; then
  echo "Source directory not found: $SRC"
  echo "Run: python3 studio/assets/import_to_usd.py first."
  exit 1
fi

echo "Syncing Echoes of 1928 3D deliverables -> $DEST/assets/characters/"
if [[ "$DEST" == *:* ]]; then
  rsync -avh --progress "$SRC" "${DEST}/assets/characters/"
else
  mkdir -p "${DEST}/assets/characters"
  rsync -avh --progress "$SRC" "${DEST}/assets/characters/"
fi
echo "Done! Synced source_quad.fbx, source.glb, v001/<id>.usda, textures, and plates to Atlas."
