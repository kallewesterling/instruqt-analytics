#!/usr/bin/env bash
# Build the public copy of this repo in an empty folder: the last commit's
# files, without config/ (the real events, contract terms and branding), and
# checked for private terms before anything is left there.
#
#   scripts/export-public.sh ../instruqt-analytics-public
#
# Only committed files are exported, so commit first. Terms come from
# config/private-terms.txt, plus every 12-character ID in config/*.yaml.
# If any turns up, the script lists where and exits non-zero.

set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
target="${1:?usage: scripts/export-public.sh <empty target folder>}"

if [ -e "$target" ] && [ -n "$(ls -A "$target")" ]; then
  echo "$target is not empty. Export into a new or empty folder." >&2; exit 2
fi
mkdir -p "$target"
target="$(cd "$target" && pwd)"

cd "$REPO"
git archive HEAD | tar -x -C "$target"
rm -rf "$target/config"

terms="$(mktemp)"
trap 'rm -f "$terms"' EXIT
grep -vE '^[[:space:]]*(#|$)' config/private-terms.txt > "$terms"
grep -rhoE '"[a-z0-9]{12}"|id: [a-z0-9]{12}([^a-z0-9]|$)' config --include='*.yaml' \
  | grep -oE '[a-z0-9]{12}' | sort -u >> "$terms"

# LICENSE is skipped: its copyright line names the author on purpose.
if grep -rniwF --exclude=LICENSE -f "$terms" "$target"; then
  echo >&2
  echo "Private terms found above in $target. Fix them here, commit, and export again." >&2
  exit 1
fi
echo "Exported to $target ($(find "$target" -type f | wc -l | tr -d ' ') files), no private terms found."
echo "Next: cd there, git init (or copy it over your public checkout, keeping its .git), commit and push."
