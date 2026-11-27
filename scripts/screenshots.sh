#!/usr/bin/env bash
# Regenerate docs/images/ from the example data.
#
#   scripts/screenshots.sh
#
# Starts the demo (scripts/demo.py, a temporary copy on the example data, so
# your own config/ and data/ are never shown), takes headless Chrome captures
# of each page at 1440 px wide, and crops them with macOS `sips`. Needs macOS
# and Google Chrome (or set CHROME to a Chrome or Chromium binary).
#
# The crop boxes below are in pixels of the full-page captures. If a page's
# layout changes, look at the *-full.png files the script leaves in its
# temporary folder and adjust them.
#
# Works with the bash 3.2 that ships with macOS.

set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$REPO/docs/images"
PORT="${PORT:-8799}"
CHROME="${CHROME:-/Applications/Google Chrome.app/Contents/MacOS/Google Chrome}"
PY="${PYTHON:-python3}"
[ -x "$REPO/.venv/bin/python" ] && PY="${PYTHON:-$REPO/.venv/bin/python}"

command -v sips >/dev/null || { echo "Needs macOS sips." >&2; exit 2; }
[ -x "$CHROME" ] || { echo "Chrome not found at $CHROME (set CHROME)." >&2; exit 2; }

TMP="$(mktemp -d)"
"$PY" "$REPO/scripts/demo.py" --port "$PORT" --dir "$TMP/demo" > "$TMP/serve.log" 2>&1 &
SRV=$!
trap 'kill "$SRV" 2>/dev/null || true' EXIT
for _ in $(seq 1 100); do
  curl -sf "http://127.0.0.1:$PORT/api/events" >/dev/null && break
  sleep 0.2
done
curl -sf "http://127.0.0.1:$PORT/api/events" >/dev/null || { cat "$TMP/serve.log" >&2; exit 1; }

shot() {  # name, page (after #/), window height
  "$CHROME" --headless=new --disable-gpu --hide-scrollbars --force-device-scale-factor=1 \
    --window-size=1440,"$3" --virtual-time-budget=8000 --user-data-dir="$TMP/profile" \
    --screenshot="$TMP/$1-full.png" "http://127.0.0.1:$PORT/#/$2" >/dev/null 2>&1
}
crop() {  # capture, out file, y, x, height, width
  sips -s format png --cropOffset "$3" "$4" -c "$5" "$6" "$TMP/$1-full.png" --out "$OUT/$2" >/dev/null
  echo "wrote docs/images/$2"
}

mkdir -p "$OUT"
shot overview "overview?event=example-conference-2026" 4200
shot compare compare 1320
shot labs labs 1720
shot pots pots 1000

crop overview overview.png             0    0 1190 1440
crop overview overview-progress.png 1312  270 1150 1170
crop overview overview-stuck.png    2478  270  700 1170
crop compare  compare.png              0    0 1300 1440
crop labs     labs.png                 0    0 1720 1440
crop pots     pots.png                 0    0 1000 1440
echo "Full captures kept in $TMP"
