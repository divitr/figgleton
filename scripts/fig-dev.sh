#!/usr/bin/env bash
# Run `fig dev` from the repo checkout without installing anything.
#   scripts/fig-dev.sh [project path] [--media paper,slides] [--port 8765] [--no-open]
set -eu
REPO=$(cd "$(dirname "$0")/.." && pwd -P)
exec uv run --project "$REPO" fig dev "$@"
