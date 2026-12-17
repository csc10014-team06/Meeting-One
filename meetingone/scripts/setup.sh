#!/usr/bin/env bash
# One-time setup on macOS / Linux:  bash meetingone/scripts/setup.sh
set -euo pipefail
cd "$(dirname "$0")/.."                                    # meetingone/
PY=${PYTHON:-python3.11}
[ -d .venv ] || "$PY" -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -e ".[dev,backend]"
[ -f .env ] || { cp .env.example .env; echo "Created .env (PIPELINE=auto: fake AI until you add DEEPINFRA_API_KEY and LLM_API_KEY)"; }
(cd frontend && npm ci)
.venv/bin/python -m backend.seed
echo "Setup done. Run scripts/demo.sh (one server) or scripts/dev.sh (hot reload)."
