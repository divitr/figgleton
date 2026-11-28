#!/usr/bin/env bash
# Sanity-check a figgleton project: parse + resolve, build paper, list the outputs.
#   scripts/new-project-check.sh <project path>
set -eu
REPO=$(cd "$(dirname "$0")/.." && pwd -P)
PROJECT=${1:-.}

if command -v fig >/dev/null 2>&1; then
  fig() { command fig "$@"; }
else
  fig() { uv run --project "$REPO" fig "$@"; }
fi

echo "==> fig check $PROJECT"
fig check "$PROJECT"
echo "==> fig build $PROJECT --media paper"
fig build "$PROJECT" --media paper

OUT=$(cd "$PROJECT" && if [ -d figs/out ]; then cd figs/out; else cd out; fi && pwd -P)
echo "==> outputs in $OUT"
find "$OUT" -type f \( -name '*.pdf' -o -name '*.png' -o -name '*.svg' -o -name 'index.tex' \) | sort
