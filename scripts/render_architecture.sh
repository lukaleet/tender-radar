#!/usr/bin/env bash
# Render the reference architecture diagram to a PNG with headless Chromium.
#
# Source: docs/architecture/reference-architecture.html (inline styles, icons in
# docs/architecture/icons/). Output: docs/reference-architecture.png, 2560 x 1508.
# The page loads DM Sans from Google Fonts; without network access Chromium falls
# back to a system font, so render with network access and check the result.
#
# Usage: scripts/render_architecture.sh
# Set CHROME to the browser binary if Chromium or Chrome is not on PATH.
set -euo pipefail

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
src="$repo/docs/architecture/reference-architecture.html"
out="$repo/docs/reference-architecture.png"

browser="${CHROME:-}"
if [[ -z "$browser" ]]; then
  for candidate in chromium chromium-browser google-chrome google-chrome-stable; do
    if command -v "$candidate" >/dev/null 2>&1; then
      browser="$candidate"
      break
    fi
  done
fi
if [[ -z "$browser" ]]; then
  echo "No Chromium or Chrome found; set CHROME to its path." >&2
  exit 1
fi

rm -f "$out"
"$browser" --headless --disable-gpu --hide-scrollbars --force-device-scale-factor=1 \
  --window-size=2560,1508 --virtual-time-budget=15000 \
  --screenshot="$out" "file://$src"

if [[ ! -s "$out" ]]; then
  echo "Rendering failed: $out was not written." >&2
  exit 1
fi
echo "Wrote $out"
