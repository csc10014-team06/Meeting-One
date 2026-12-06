# Share MeetingOne with everyone over HTTPS from the host machine (D16). One server on 127.0.0.1:8000, published by
# Tailscale Funnel (default, stable https://<machine>.<tailnet>.ts.net link) or a Cloudflare quick tunnel (fallback,
# new https://*.trycloudflare.com link on every start). Stop with Ctrl+C: the tunnel is turned off too.
#   powershell -ExecutionPolicy Bypass -File meetingone\scripts\share.ps1 [-Provider funnel|cloudflare] [-SkipBuild]
# Never runs backend.seed. Sign-up is closed on the shared link: the host creates the 7 team accounts with
# `python -m backend.admin add` (README, "Server chung").
param(
    [ValidateSet("", "funnel", "cloudflare")][string]$Provider = "",
    [switch]$SkipBuild
)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)          # meetingone/

# .env values (real environment variables win, as in backend/settings.py). Values are never printed.
$dotenv = @{}
if (Test-Path .env) {
    foreach ($line in Get-Content .env -Encoding UTF8) {
        $l = $line.Trim()
        if ($l -and -not $l.StartsWith("#") -and $l.Contains("=")) {
            $k, $v = $l.Split("=", 2)
            $dotenv[$k.Trim()] = $v.Trim().Trim('"').Trim("'")
        }
    }
}
function Get-Setting([string]$Name, [string]$Default = "") {
    $real = [Environment]::GetEnvironmentVariable($Name)
    if ($real) { return $real }
    if ($dotenv.ContainsKey($Name) -and $dotenv[$Name]) { return $dotenv[$Name] }
    return $Default
}
function Test-On([string]$Name) { return (Get-Setting $Name).ToLower() -in @("1", "true", "yes", "on") }
function Test-Positive([string]$Name) { $v = 0; return [int]::TryParse((Get-Setting $Name "0"), [ref]$v) -and $v -gt 0 }

if (-not $Provider) { $Provider = (Get-Setting "SHARE_PROVIDER" "funnel").ToLower() }
if ($Provider -notin @("funnel", "cloudflare")) { throw "SHARE_PROVIDER must be funnel or cloudflare" }

# Refuse to publish a server that is not protected (the link is public; only the 7 team accounts may sign in).
$missing = @()
if (-not (Test-On "COOKIE_SECURE")) { $missing += "COOKIE_SECURE=true" }
if ((Get-Setting "SIGNUP_OPEN" "true").ToLower() -notin @("0", "false", "no", "off")) { $missing += "SIGNUP_OPEN=false" }
if (-not (Test-Positive "MIN_FREE_DISK_GB")) { $missing += "MIN_FREE_DISK_GB (e.g. 10)" }
foreach ($q in "LOGIN_IP_MAX_FAILURES", "QUOTA_MEETINGS_PER_DAY", "USER_STORAGE_MB", "MAX_VOICE_SEC") {
    if (-not (Test-Positive $q)) { $missing += "$q (see .env.example)" }
}
$pipeline = (Get-Setting "PIPELINE" "auto").ToLower()
$keys = (Get-Setting "DEEPINFRA_API_KEY") -and ((Get-Setting "LLM_API_KEY") -or (Get-Setting "GEMINI_API_KEY"))
if ($pipeline -eq "real" -or ($pipeline -eq "auto" -and $keys)) {
    foreach ($q in "QUOTA_AUDIO_MIN_PER_DAY", "DAILY_AUDIO_MIN_LIMIT", "MAX_AUDIO_MIN") {
        if (-not (Test-Positive $q)) { $missing += "$q (the real AI costs money per upload)" }
    }
}
if ($Provider -eq "funnel" -and -not (Get-Setting "ALLOWED_ORIGINS")) {
    $missing += "ALLOWED_ORIGINS=https://<machine>.<tailnet>.ts.net,http://127.0.0.1:8000,http://localhost:8000"
}
if ($missing.Count) {
    Write-Host "Not sharing: set these in meetingone\.env first (see .env.example, 'Shared server'):" -ForegroundColor Red
    $missing | ForEach-Object { Write-Host "  - $_" }
    exit 1
}

$tool = if ($Provider -eq "funnel") { "tailscale" } else { "cloudflared" }
if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
    $pkg = if ($Provider -eq "funnel") { "tailscale.tailscale" } else { "Cloudflare.cloudflared" }
    Write-Host "$tool is not installed. Install it with:  winget install $pkg   (README, 'Server chung')" -ForegroundColor Red
    exit 1
}

if (-not $SkipBuild) { npm --prefix frontend run build; if ($LASTEXITCODE) { exit $LASTEXITCODE } }

$py = ".\.venv\Scripts\python"
# Proxy headers from 127.0.0.1 only: the tunnel's X-Forwarded-For gives the visitor's real IP for the rate limits.
$uvicorn = @("-m", "uvicorn", "backend.app:app", "--host", "127.0.0.1", "--port", "8000",
             "--proxy-headers", "--forwarded-allow-ips", "127.0.0.1")

if ($Provider -eq "funnel") {
    tailscale funnel --bg 8000
    if ($LASTEXITCODE) { Write-Host "tailscale funnel failed: is Tailscale signed in, with MagicDNS + HTTPS on?" -ForegroundColor Red; exit 1 }
    tailscale funnel status
    Write-Host "Shared link: the https://...ts.net address above (first start: DNS can take up to 10 minutes)." -ForegroundColor Green
    try { & $py @uvicorn }
    finally { tailscale funnel --https=443 off | Out-Null; Write-Host "Funnel turned off." }
}
else {
    $log = Join-Path $env:TEMP "meetingone-cloudflared.log"
    Remove-Item $log -ErrorAction SilentlyContinue
    $cfArgs = @("tunnel", "--no-autoupdate", "--url", "http://127.0.0.1:8000")
    $mail = Get-Setting "SHARE_ALLOWED_MAIL"
    if ($mail) { $cfArgs += @("--allowed-mail", $mail) }   # Cloudflare e-mail PIN gate (cloudflared >= 2026.9.3)
    $cf = Start-Process cloudflared -ArgumentList $cfArgs -RedirectStandardError $log -PassThru -WindowStyle Hidden
    try {
        $url = $null
        for ($i = 0; $i -lt 60 -and -not $url; $i++) {
            Start-Sleep -Seconds 1
            if (Test-Path $log) {
                $m = Select-String -Path $log -Pattern "https://[a-z0-9-]+\.trycloudflare\.com" | Select-Object -First 1
                if ($m) { $url = $m.Matches[0].Value }
            }
            if ($cf.HasExited) { break }
        }
        if (-not $url) { Write-Host "cloudflared gave no link; see $log" -ForegroundColor Red; exit 1 }
        # This link is new on every start, so it is passed to the server here (real env vars win over .env).
        $env:ALLOWED_ORIGINS = "$url,http://127.0.0.1:8000,http://localhost:8000"
        $env:MAX_UPLOAD_MB = "95"   # Cloudflare refuses request bodies over 100 MB
        Write-Host "Shared link: $url   (changes on every start; uploads up to 95 MB)" -ForegroundColor Green
        & $py @uvicorn
    }
    finally { if (-not $cf.HasExited) { Stop-Process -Id $cf.Id }; Write-Host "Cloudflare tunnel stopped." }
}
