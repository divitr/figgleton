#!/usr/bin/env bash
# Install the figgleton CLI (fig, figgleton) so `fig dev` works from any directory.
#
#   scripts/install.sh              uv tool install --editable (idempotent; code edits apply live)
#   scripts/install.sh --dry-run    print every action without doing anything
#   scripts/install.sh --uninstall  uv tool uninstall figgleton
#
# Never edits PATH or shell profiles; prints a hint instead.

set -eu

REPO=$(cd "$(dirname "$0")/.." && pwd -P)
DRY=0
MODE=install

usage() {
  sed -n '2,8p' "$0" | sed 's/^# \{0,1\}//'
}

while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run|-n) DRY=1 ;;
    --uninstall) MODE=uninstall ;;
    -h|--help) usage; exit 0 ;;
    *) echo "unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
  shift
done

step() { printf '\n==> %s\n' "$*"; }
note() { printf '    %s\n' "$*"; }
run() {
  printf '+ %s\n' "$*"
  if [ "$DRY" = 0 ]; then "$@"; fi
}
have() { command -v "$1" >/dev/null 2>&1; }

if ! have uv; then
  echo "uv not found; install it first: https://docs.astral.sh/uv/" >&2
  exit 1
fi

bin_dir() {
  if [ -n "${UV_TOOL_BIN_DIR:-}" ]; then echo "$UV_TOOL_BIN_DIR"; else uv tool dir --bin; fi
}

echo "figgleton $MODE from $REPO$( [ "$DRY" = 1 ] && echo ' (dry run: nothing is changed)')"

if [ "$MODE" = uninstall ]; then
  step "uv tool uninstall figgleton"
  if [ "$DRY" = 1 ] || uv tool list 2>/dev/null | grep -q '^figgleton '; then
    run uv tool uninstall figgleton
  else
    note "figgleton tool not installed"
  fi
  exit 0
fi

step "uv tool install --editable (fig, figgleton on PATH; edits in $REPO apply live)"
run uv tool install --force --python 3.12 --editable "$REPO[full]"

BIN=$(bin_dir)
case ":$PATH:" in
  *":$BIN:"*) ;;
  *) note "$BIN is not on PATH; add it yourself or run: uv tool update-shell" ;;
esac

step "Verify"
printf '+ %s --help\n' "$BIN/fig"
if [ "$DRY" = 0 ]; then
  if "$BIN/fig" --help >/dev/null; then
    note "fig OK: $BIN/fig"
  else
    note "fig --help FAILED"
    exit 1
  fi
fi

step "Done"
note "from a project: fig init . && python figs/make_data.py && fig dev"
exit 0
