# One-time setup on Windows (from anywhere):  powershell -ExecutionPolicy Bypass -File meetingone\scripts\setup.ps1
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)          # meetingone/
if (-not (Test-Path .venv)) { py -3.11 -m venv .venv }
.\.venv\Scripts\python -m pip install --upgrade pip
.\.venv\Scripts\python -m pip install -e ".[dev,backend]"
if (-not (Test-Path .env)) { Copy-Item .env.example .env; Write-Host "Created .env (PIPELINE=auto: fake AI until you add DEEPINFRA_API_KEY and LLM_API_KEY)" }
Push-Location frontend; npm ci; Pop-Location
.\.venv\Scripts\python -m backend.seed
Write-Host "Setup done. Run scripts\demo.ps1 (one server) or scripts\dev.ps1 (hot reload)."
