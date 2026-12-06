#!/usr/bin/env bash
# One-command local setup (DESIGN section 10, ADR-18): venv, pinned requirements, the package on the venv's path,
# the C helper, the statistics tables and the pinned Memory MCP server. Never reads or prints the API key.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$(pwd)"

python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# Make `python -m poker_assistant` importable from any directory without network or build tools: a .pth file in the
# venv's site-packages points at src/ (equivalent to an editable install).
SITE="$(.venv/bin/python -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')"
printf '%s\n' "$ROOT/src" > "$SITE/poker_assistant.pth"

.venv/bin/python scripts/build_native.py
.venv/bin/python scripts/generate_tables.py
if command -v npm >/dev/null 2>&1; then
  npm install --prefix mcp
else
  echo "npm not found: skipping the Memory MCP server (memory falls back to the local JSONL file)" >&2
fi
echo "Setup done. Run: .venv/bin/python -m poker_assistant chat"
