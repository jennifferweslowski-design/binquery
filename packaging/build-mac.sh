#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
out="${1:?provide absolute output directory}"
[[ "$out" == /* ]] || exit 2
"${PYTHON:-python3}" -m PyInstaller --name BinQuery --windowed --onedir \
  --osx-bundle-identifier local.binquery.desktop --paths src \
  --distpath "$out" --specpath "$out/spec" --workpath "$out/work" \
  --exclude-module torch --exclude-module open_clip --exclude-module cv2 \
  --exclude-module scipy --exclude-module matplotlib --exclude-module pytest \
  --collect-all opentimelineio --add-binary "$(realpath "$(command -v ffmpeg)"):tools" \
  --add-binary "$(realpath "$(command -v ffprobe)"):tools" packaging/mac_entry.py
codesign --verify --deep --strict "$out/BinQuery.app"
