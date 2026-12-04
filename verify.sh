#!/usr/bin/env bash
# Rebuild the dashboard, then audit every number on it against the workbook with an independent pandas pipeline.
# Needs: node (tools/node_env has jsdom) and a Python with pandas + openpyxl (tools/.venv, or set PY=...).
set -euo pipefail
cd "$(dirname "$0")"
XLSX="${1:-data/Sample - Superstore.xlsx}"
PY="${PY:-tools/.venv/bin/python}"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
python3 build_dashboard.py --xlsx "$XLSX"
node tools/render_check.mjs dashboard.html "$TMP/rendered.json"
"$PY" tools/verify_dashboard.py "$XLSX" "$TMP/rendered.json"
