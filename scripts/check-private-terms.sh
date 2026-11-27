#!/usr/bin/env bash
# Stop private words from reaching a public remote.
#
# If you keep your real config in config/ (git-ignored) next to a clone you
# push publicly, list the words that must never be committed in
# config/private-terms.txt: names, customers, internal tools, contract
# figures. Every 12-character ID in config/*.yaml (tracks, challenges,
# sandboxes, invites) is added to them.
#
#   scripts/check-private-terms.sh                 check HEAD's files
#   scripts/check-private-terms.sh <rev range>     check each commit's files and message
#   scripts/check-private-terms.sh --install-hook  run as a pre-push hook in this clone
#
# Words are matched case-insensitively as whole words. LICENSE is skipped (its
# copyright line names the author on purpose), and so are binary files.
# Without config/private-terms.txt there is nothing to check, and it passes.
#
# Works with the bash 3.2 that ships with macOS.

set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO"
TERMS_FILE=config/private-terms.txt
ZERO=0000000000000000000000000000000000000000

if [ "${1:-}" = "--install-hook" ]; then
  hook="$(git rev-parse --git-path hooks)/pre-push"
  printf '#!/bin/sh\nexec "$(git rev-parse --show-toplevel)/scripts/check-private-terms.sh" --pre-push "$@"\n' > "$hook"
  chmod +x "$hook"
  echo "Installed $hook: every push is now checked against $TERMS_FILE."
  exit 0
fi

if [ ! -f "$TERMS_FILE" ]; then
  [ "${1:-}" = "--pre-push" ] || echo "No $TERMS_FILE, so nothing to check."
  exit 0
fi

terms="$(mktemp)"
trap 'rm -f "$terms"' EXIT
grep -vE '^[[:space:]]*(#|$)' "$TERMS_FILE" > "$terms" || true
if [ -d config ]; then
  grep -rhoE '"[a-z0-9]{12}"|id: [a-z0-9]{12}([^a-z0-9]|$)' config --include='*.yaml' 2>/dev/null \
    | grep -oE '[a-z0-9]{12}' | sort -u >> "$terms" || true
fi
[ -s "$terms" ] || exit 0

found=0
check_commit() {  # files and message of one commit
  local c="$1" short
  short="$(git rev-parse --short "$c")"
  if git grep -I -n -i -w -F -f "$terms" "$c" -- . ':(exclude)LICENSE'; then found=1; fi
  if git log -1 --format=%B "$c" | grep -n -i -w -F -f "$terms" | sed "s/^/$short message:/"; then found=1; fi
}

case "${1:-}" in
  --pre-push)
    # stdin: <local ref> <local sha> <remote ref> <remote sha>, one line per ref pushed
    while read -r _lref lsha _rref rsha; do
      [ "$lsha" = "$ZERO" ] && continue  # deleting a remote branch
      if [ "$rsha" = "$ZERO" ]; then
        commits="$(git rev-list "$lsha" --not --remotes)"
      else
        commits="$(git rev-list "$rsha..$lsha")"
      fi
      for c in $commits; do check_commit "$c"; done
    done
    ;;
  "")
    if git grep -I -n -i -w -F -f "$terms" HEAD -- . ':(exclude)LICENSE'; then found=1; fi
    ;;
  *)
    for c in $(git rev-list "$1"); do check_commit "$c"; done
    ;;
esac

if [ "$found" -ne 0 ]; then
  echo >&2
  echo "Private terms found above (from $TERMS_FILE). Nothing was pushed." >&2
  echo "Fix them, amend or rewrite the commits, and try again." >&2
  exit 1
fi
[ "${1:-}" = "--pre-push" ] || echo "No private terms found."
