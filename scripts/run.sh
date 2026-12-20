#!/usr/bin/env bash
# One-click launcher for macOS / Linux: sets up the Python venv, installs
# the backend, and starts BOTH the FastAPI backend and the Next.js
# frontend together (installing npm deps on first run). Ctrl+C stops both.
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m venv .venv 2>/dev/null || true
source .venv/bin/activate
pip install -q -e .
python scripts/start.py "$@"
