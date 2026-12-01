#!/usr/bin/env bash
# Render docs/diagrams/*.svg to PNG at 2x (the SVGs are 680 units wide, drawn at 1360 px).
# Uses headless Google Chrome (macOS path first, then chrome/chromium on PATH).
set -euo pipefail
cd "$(dirname "$0")/.."
CHROME="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
[ -x "$CHROME" ] || CHROME="$(command -v google-chrome || command -v chromium || true)"
[ -n "$CHROME" ] || { echo "Needs Google Chrome or Chromium for headless rendering." >&2; exit 1; }
for svg in docs/diagrams/${1:-*}.svg; do
    size=$(sed -n 's/.*<svg[^>]* width="\([0-9]*\)" height="\([0-9]*\)".*/\1,\2/p' "$svg" | head -1)
    "$CHROME" --headless=new --disable-gpu --hide-scrollbars --window-size="$size" \
        --screenshot="${svg%.svg}.png" "file://$PWD/$svg" >/dev/null 2>&1
    echo "rendered ${svg%.svg}.png ($size)"
done
