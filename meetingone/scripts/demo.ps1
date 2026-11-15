# Demo: build the frontend once, then ONE server on http://127.0.0.1:8000 serves the app and the API.
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)          # meetingone/
npm --prefix frontend run build
.\.venv\Scripts\python -m backend.seed
Start-Process "http://127.0.0.1:8000"
.\.venv\Scripts\python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
