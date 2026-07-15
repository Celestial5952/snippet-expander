#!/usr/bin/env bash
# Run Snippet Expander from source (no install / no build step required).
set -euo pipefail
cd "$(dirname "$0")"
exec python3 -m snippet_expander "$@"
