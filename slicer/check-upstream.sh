#!/usr/bin/env bash
# Checks the patches of slicer/patches/ against a PrusaSlicer version, without building anything.
#   slicer/check-upstream.sh --latest   prints the latest stable PrusaSlicer tag
#   slicer/check-upstream.sh <tag>      prints a Markdown report: for each patch, whether it still applies to <tag>,
#                                       is already in <tag> (fixed upstream: remove it) or no longer applies
# Exits 1 when a patch no longer applies. Only the files the patches touch are fetched (sparse clone, < 1 MB).
set -euo pipefail

repository=https://github.com/prusa3d/PrusaSlicer.git
here=$(dirname "$(realpath "$0")")

if [ "${1:-}" = "--latest" ]; then
  git ls-remote --tags --refs "$repository" 'version_*' | sed 's|.*refs/tags/||' \
    | grep -E '^version_[0-9]+\.[0-9]+\.[0-9]+$' | sort -V | tail -1
  exit 0
fi
if [ $# -ne 1 ]; then
  echo "usage: $0 --latest | <tag>" >&2
  exit 2
fi
tag=$1
pinned=$(cat "$here/prusaslicer-version")

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
git clone --quiet --depth 1 --branch "$tag" --filter=blob:none --sparse "$repository" "$work" 2>/dev/null
touched=$(sed -n 's|^+++ b/|/|p' "$here"/patches/*.patch | sort -u)
# shellcheck disable=SC2086
git -C "$work" sparse-checkout set --no-cone $touched

echo "PrusaSlicer \`$tag\`, vatpilot is built on \`$pinned\`."
echo "Changes: https://github.com/prusa3d/PrusaSlicer/compare/$pinned...$tag"
echo
echo "| Patch | Status in \`$tag\` |"
echo "|---|---|"
failed=0
for patch in "$here"/patches/*.patch; do
  name=$(basename "$patch")
  if git -C "$work" apply --check "$patch" 2>/dev/null; then
    echo "| \`$name\` | applies |"
  elif git -C "$work" apply --reverse --check "$patch" 2>/dev/null; then
    echo "| \`$name\` | already in PrusaSlicer: fixed upstream, remove the patch |"
  else
    echo "| \`$name\` | **no longer applies**: read the code again, see docs/prusaslicer-fixes.md |"
    failed=1
  fi
done
echo
echo "To move to \`$tag\`, follow \"Moving to another PrusaSlicer version\" in docs/prusaslicer-fixes.md."
exit "$failed"
