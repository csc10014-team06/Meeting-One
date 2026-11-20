# Development: backend with reload on :8000 (new window) + Vite on :3000 (this window). Open http://localhost:3000
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot                    # meetingone/
Start-Process -FilePath "$root\.venv\Scripts\python.exe" -WorkingDirectory $root `
  -ArgumentList "-m", "uvicorn", "backend.app:app", "--host", "127.0.0.1", "--port", "8000", "--reload", "--reload-dir", "backend", "--reload-dir", "ai"
npm --prefix "$root\frontend" run dev
