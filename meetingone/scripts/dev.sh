#!/usr/bin/env bash
# Development: backend with reload on :8000 + Vite on :3000. Open http://localhost:3000 (Ctrl+C stops both)
set -euo pipefail
cd "$(dirname "$0")/.."
.venv/bin/python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000 --reload --reload-dir backend --reload-dir ai &
BACK=$!
trap 'kill $BACK' EXIT
npm --prefix frontend run dev
