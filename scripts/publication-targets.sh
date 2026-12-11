#!/usr/bin/env bash
# Manual dispatch selects one target. On push read the complete main diff from stdin.
set -euo pipefail
if (( $# )); then
  case "$1" in
    pg18-trixie|pg18-bullseye) printf '%s\n' "$1" ;;
    *) echo "Unsupported publication target: $1" >&2; exit 1 ;;
  esac
else
  paths="$(cat)"
  for target in pg18-bullseye pg18-trixie; do
    if grep -Eq "^(versions/$target\\.env$|docker/$target/)" <<< "$paths"; then
      printf '%s\n' "$target"
    fi
  done
fi
