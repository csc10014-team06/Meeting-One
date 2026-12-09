#!/usr/bin/env bash
# Share MeetingOne with everyone over HTTPS from the host machine (D18). One server on 127.0.0.1:8000, published by
# Cloudflare (default) or Tailscale Funnel. Cloudflare has two modes:
#   - named tunnel: CLOUDFLARE_TUNNEL_TOKEN + SHARE_URL in .env, fixed link on the team's own domain;
#   - quick tunnel: no token, no account, new https://*.trycloudflare.com link on every start.
# Stop with Ctrl+C: the tunnel is turned off too.
#   bash meetingone/scripts/share.sh [funnel|cloudflare] [--skip-build]
# Never runs backend.seed. Sign-up is closed on the shared link: the host creates the 7 team accounts with
# `python -m backend.admin add` (README, "Server chung").
set -euo pipefail
cd "$(dirname "$0")/.."                                   # meetingone/

provider="" skip_build=0
for a in "$@"; do
  case "$a" in
    funnel|cloudflare) provider="$a" ;;
    --skip-build) skip_build=1 ;;
    *) echo "usage: share.sh [funnel|cloudflare] [--skip-build]" >&2; exit 2 ;;
  esac
done

# .env value (a real environment variable wins, as in backend/settings.py). Values are never printed.
setting() {
  local name="$1" default="${2:-}" v="${!1:-}"
  if [ -z "$v" ] && [ -f .env ]; then
    v="$(grep -E "^[[:space:]]*$name[[:space:]]*=" .env | tail -n1 | cut -d= -f2- | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' -e "s/^[\"']//" -e "s/[\"']\$//")"
  fi
  echo "${v:-$default}"
}
on() { case "$(setting "$1" | tr '[:upper:]' '[:lower:]')" in 1|true|yes|on) return 0 ;; *) return 1 ;; esac; }
positive() { local v; v="$(setting "$1" 0)"; [[ "$v" =~ ^[0-9]+$ ]] && [ "$v" -gt 0 ]; }

provider="${provider:-$(setting SHARE_PROVIDER cloudflare | tr '[:upper:]' '[:lower:]')}"
[[ "$provider" == funnel || "$provider" == cloudflare ]] || { echo "SHARE_PROVIDER must be funnel or cloudflare" >&2; exit 2; }

missing=()
on COOKIE_SECURE || missing+=("COOKIE_SECURE=true")
case "$(setting SIGNUP_OPEN true | tr '[:upper:]' '[:lower:]')" in 0|false|no|off) ;; *) missing+=("SIGNUP_OPEN=false") ;; esac
positive MIN_FREE_DISK_GB || missing+=("MIN_FREE_DISK_GB (e.g. 10)")
for q in LOGIN_IP_MAX_FAILURES QUOTA_MEETINGS_PER_DAY USER_STORAGE_MB MAX_VOICE_SEC; do
  positive "$q" || missing+=("$q (see .env.example)")
done
pipeline="$(setting PIPELINE auto | tr '[:upper:]' '[:lower:]')"
keys=0
if [ -n "$(setting DEEPINFRA_API_KEY)" ] && { [ -n "$(setting LLM_API_KEY)" ] || [ -n "$(setting GEMINI_API_KEY)" ]; }; then keys=1; fi
if [ "$pipeline" = real ] || { [ "$pipeline" = auto ] && [ "$keys" = 1 ]; }; then
  for q in QUOTA_AUDIO_MIN_PER_DAY DAILY_AUDIO_MIN_LIMIT MAX_AUDIO_MIN; do
    positive "$q" || missing+=("$q (the real AI costs money per upload)")
  done
fi
if [ "$provider" = funnel ] && [ -z "$(setting ALLOWED_ORIGINS)" ]; then
  missing+=("ALLOWED_ORIGINS=https://<machine>.<tailnet>.ts.net,http://127.0.0.1:8000,http://localhost:8000")
fi
named=0
[ "$provider" = cloudflare ] && [ -n "$(setting CLOUDFLARE_TUNNEL_TOKEN)" ] && named=1
share_url="$(setting SHARE_URL)"; share_url="${share_url%/}"
if [ "$named" = 1 ] && ! [[ "$share_url" =~ ^https://[a-z0-9.-]+$ ]]; then
  missing+=("SHARE_URL=https://<the public hostname of the tunnel> (CLOUDFLARE_TUNNEL_TOKEN is set)")
fi
if [ "${#missing[@]}" -gt 0 ]; then
  echo "Not sharing: set these in meetingone/.env first (see .env.example, 'Shared server'):" >&2
  printf '  - %s\n' "${missing[@]}" >&2
  exit 1
fi

tool=tailscale; [ "$provider" = cloudflare ] && tool=cloudflared
command -v "$tool" >/dev/null || { echo "$tool is not installed (README, 'Server chung')." >&2; exit 1; }

[ "$skip_build" = 1 ] || npm --prefix frontend run build

# Proxy headers from 127.0.0.1 only: the tunnel's X-Forwarded-For gives the visitor's real IP for the rate limits.
uvicorn=(.venv/bin/python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000 --proxy-headers --forwarded-allow-ips 127.0.0.1)

if [ "$provider" = funnel ]; then
  tailscale funnel --bg 8000 || { echo "tailscale funnel failed: is Tailscale signed in, with MagicDNS + HTTPS on?" >&2; exit 1; }
  tailscale funnel status
  echo "Shared link: the https://...ts.net address above (first start: DNS can take up to 10 minutes)."
  trap 'tailscale funnel --https=443 off >/dev/null 2>&1; echo "Funnel turned off."' EXIT
  "${uvicorn[@]}"
else
  log="${TMPDIR:-/tmp}/meetingone-cloudflared.log"
  rm -f "$log"
  if [ "$named" = 1 ]; then
    # The token stays out of the command line (other users could read it there): cloudflared reads TUNNEL_TOKEN.
    args=(tunnel --no-autoupdate run)
    ready='Registered tunnel connection'
    TUNNEL_TOKEN="$(setting CLOUDFLARE_TUNNEL_TOKEN)" cloudflared "${args[@]}" 2>"$log" &
  else
    args=(tunnel --no-autoupdate --url http://127.0.0.1:8000)
    mail="$(setting SHARE_ALLOWED_MAIL)"
    [ -n "$mail" ] && args+=(--allowed-mail "$mail")   # Cloudflare e-mail PIN gate (cloudflared >= 2026.9.3)
    ready='https://[a-z0-9-]+\.trycloudflare\.com'
    cloudflared "${args[@]}" 2>"$log" &
  fi
  cf=$!
  trap 'kill "$cf" 2>/dev/null; echo "Cloudflare tunnel stopped."' EXIT
  url=""
  for _ in $(seq 60); do
    sleep 1
    if [ "$named" = 1 ]; then
      grep -q "$ready" "$log" 2>/dev/null && url="$share_url"
    else
      url="$(grep -oE "$ready" "$log" | head -n1 || true)"
    fi
    [ -n "$url" ] && break
    kill -0 "$cf" 2>/dev/null || break
  done
  if [ -z "$url" ]; then
    hint=""; [ "$named" = 1 ] && hint=" (is the token right, and does the tunnel's public hostname point to http://127.0.0.1:8000?)"
    echo "cloudflared did not connect$hint; see $log" >&2; exit 1
  fi
  # Quick tunnel: the link is new on every start, so it is passed to the server here (real env vars win over .env).
  # Named tunnel: the fixed SHARE_URL, unless .env already lists the origins itself.
  if [ "$named" = 0 ] || [ -z "$(setting ALLOWED_ORIGINS)" ]; then
    export ALLOWED_ORIGINS="$url,http://127.0.0.1:8000,http://localhost:8000"
  fi
  export MAX_UPLOAD_MB=95   # Cloudflare refuses request bodies over 100 MB
  note="changes on every start"; [ "$named" = 1 ] && note="fixed link"
  echo "Shared link: $url   ($note; uploads up to 95 MB)"
  "${uvicorn[@]}"
fi
