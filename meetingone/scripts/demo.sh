#!/usr/bin/env bash
# Demo: build the frontend once, then ONE server on http://127.0.0.1:8000 serves the app and the API.
set -euo pipefail
cd "$(dirname "$0")/.."
npm --prefix frontend run build
.venv/bin/python -m backend.seed
.venv/bin/python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
