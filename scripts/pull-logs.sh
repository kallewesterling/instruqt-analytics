#!/usr/bin/env bash
# Pull Instruqt track logs with the CLI and stop when the pull is done.
#
# `instruqt track logs` starts at --since and then keeps following new
# entries forever, and it can go quiet for minutes while it works through
# weeks with no activity. This wrapper runs it in the background and stops it
# when either:
#   - it prints an entry at or after the end time (default: now), or
#   - nothing new has arrived for IDLE_SECONDS (default 900). This usually
#     means it has caught up on a quiet track, but check the last timestamp, or
#   - you press Ctrl-C (after 2 quiet minutes it tells you when that's safe).
#     The file is still trimmed and renamed.
# Entries after the end time are trimmed from the file.
#
# One track:
#   scripts/pull-logs.sh example-lab 2026-03-01T00:00:00Z [END]
# Every row of a pulls file, in parallel:
#   scripts/pull-logs.sh --batch config/pulls.yaml
#
# Output: data/logs/<slug>_<start>_<end>.log (data/ is git-ignored).
# Settings (environment): SEVERITY (INFO), IDLE_SECONDS (900), POLL_SECONDS (15),
#   OUT_DIR (data/logs).
#
# Works with the bash 3.2 that ships with macOS.

set -u

SEVERITY="${SEVERITY:-INFO}"
IDLE_SECONDS="${IDLE_SECONDS:-900}"
HINT_SECONDS="${HINT_SECONDS:-120}"
POLL_SECONDS="${POLL_SECONDS:-15}"
OUT_DIR="${OUT_DIR:-data/logs}"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
TS_RE='^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z'

usage() { sed -n '2,26p' "$0" | sed 's/^# \{0,1\}//'; exit "${1:-0}"; }
now_utc() { date -u +%Y-%m-%dT%H:%M:%SZ; }
log() { printf '%s [%s] %s\n' "$(date +%H:%M:%S)" "$1" "$2"; }

# Last log timestamp in a file, or empty.
last_ts() { grep -Eo "$TS_RE" "$1" 2>/dev/null | tail -1; }

pull_one() {
  local slug="$1" start="$2" end="${3:-}"
  [ -n "$end" ] || end="$(now_utc)"
  case "$start$end" in *T*Z*T*Z) ;; *)
    log "$slug" "start and end must be UTC timestamps like 2026-08-26T00:00:00Z"; return 2;; esac

  mkdir -p "$OUT_DIR"
  local out="$OUT_DIR/${slug}_${start%%T*}_${end%%T*}.log"
  local tmp="$out.partial"

  log "$slug" "pulling $start to $end -> $out"
  instruqt track logs "$slug" --since "$start" --severity "$SEVERITY" > "$tmp" 2>&1 &
  local pid=$!
  # Ctrl-C finishes the pull cleanly (trim, rename, summary) instead of
  # leaving a .partial file behind.
  local stop=0 hinted=0
  trap 'stop=1' INT TERM

  local lines=0 prev=-1 idle=0 last="" reason=""
  while :; do
    sleep "$POLL_SECONDS" 2>/dev/null
    if [ "$stop" -eq 1 ]; then reason="stopped with Ctrl-C"; break; fi
    if ! kill -0 "$pid" 2>/dev/null; then
      if [ "$stop" -eq 1 ]; then reason="stopped with Ctrl-C"; else reason="the CLI exited"; fi; break; fi
    lines=$(wc -l < "$tmp" | tr -d ' ')
    last="$(last_ts "$tmp")"
    if [ "$lines" -eq "$prev" ]; then idle=$((idle + POLL_SECONDS)); else idle=0; fi
    prev=$lines
    log "$slug" "$lines lines, last entry ${last:-none yet}"
    if [ "$idle" -ge "$HINT_SECONDS" ] && [ "$hinted" -eq 0 ] && [ -n "$last" ]; then
      log "$slug" "nothing new for ${idle}s. If ${last} looks like the track's latest activity, press Ctrl-C to finish now; otherwise it stops by itself after ${IDLE_SECONDS}s."
      hinted=1
    fi
    [ "$idle" -eq 0 ] && hinted=0
    if [ -n "$last" ] && [[ ! "$last" < "$end" ]]; then reason="reached the end time"; break; fi
    if [ "$idle" -ge "$IDLE_SECONDS" ]; then reason="nothing new for ${IDLE_SECONDS}s"; break; fi
  done
  kill "$pid" 2>/dev/null; wait "$pid" 2>/dev/null
  trap - INT TERM
  [ -f "$tmp" ] || { log "$slug" "no output file"; return 1; }

  # Keep header lines and entries up to the end time.
  awk -v end="$end" '
    $1 ~ /^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:]{8}Z$/ { if ($1 > end) next }
    { print }' "$tmp" > "$out" && rm -f "$tmp"

  local n; n=$(grep -cE "$TS_RE" "$out")
  last="$(last_ts "$out")"
  log "$slug" "done ($reason): $n entries, last ${last:-none}"
  if grep -qiE 'error|not.found' "$out" && [ "$n" -eq 0 ]; then
    log "$slug" "WARNING: no entries and an error message; see $out"; return 1
  fi
  if [ "$reason" != "reached the end time" ] && [ "$reason" != "stopped with Ctrl-C" ]; then
    log "$slug" "NOTE: stopped before seeing an entry after $end. Either the track was quiet after $last, or the pull stalled. Re-run from $last to be sure."
  fi
}

batch() {
  local file="$1" pids="" line slug start end rows
  [ -f "$file" ] || { echo "No such file: $file" >&2; exit 2; }
  # bash can't read YAML, so the package turns the file into tab-separated lines.
  local py=python3
  [ -x "$REPO/.venv/bin/python" ] && py="$REPO/.venv/bin/python"
  rows=$(PYTHONPATH="$REPO/src${PYTHONPATH:+:$PYTHONPATH}" "$py" -m instruqt_analytics.config pulls "$file") || exit 2
  while IFS= read -r line; do
    [ -n "$line" ] || continue
    # cut keeps empty fields; read with IFS=tab would collapse them.
    slug=$(printf '%s' "$line" | cut -f1)
    start=$(printf '%s' "$line" | cut -f2)
    end=$(printf '%s' "$line" | cut -f3)
    pull_one "$slug" "$start" "${end:-}" &
    pids="$pids $!"
  done <<< "$rows"
  # Background jobs ignore Ctrl-C, so pass it on as TERM: each pull then
  # finishes itself cleanly, and we wait for them.
  trap 'echo "Finishing up..."; kill -TERM $pids 2>/dev/null' INT TERM
  local status=0 p
  for p in $pids; do
    while kill -0 "$p" 2>/dev/null; do wait "$p" 2>/dev/null; done
    wait "$p" 2>/dev/null || status=1
  done
  exit "$status"
}

command -v instruqt >/dev/null || { echo "The instruqt CLI is not on PATH." >&2; exit 2; }
case "${1:-}" in
  -h|--help|'') usage 0 ;;
  --batch) [ $# -ge 2 ] || usage 2; batch "$2" ;;
  *) [ $# -ge 2 ] || usage 2; pull_one "$1" "$2" "${3:-}" ;;
esac
