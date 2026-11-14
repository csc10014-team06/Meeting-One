"""Minimal Gemini REST client (generateContent, JSON output with a response schema). No SDK dependency."""
from __future__ import annotations

import json
import re
import time

URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class GeminiError(RuntimeError):
    pass


def _retry_delay(body: dict, default: float) -> float:
    """Gemini puts the wait time of a 429 in error.details[].retryDelay, e.g. "31s"."""
    for d in (body.get("error") or {}).get("details") or []:
        m = re.match(r"([\d.]+)s$", str(d.get("retryDelay", "")))
        if m:
            return float(m.group(1)) + 1
    return default


def generate_json(system: str, user: str, schema: dict, api_key: str, model: str = "gemini-3.8-flash",
                  temperature: float | None = None, retries: int = 4, timeout: int = 300) -> tuple[dict, dict]:
    """Returns (parsed JSON answer, raw API response). Retries 429/5xx (free tier has low rate limits)."""
    import requests

    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": user}]}],
        "generationConfig": {"responseMimeType": "application/json", "responseSchema": schema},
    }
    if temperature is not None:  # Gemini 3 models are tuned for the default temperature: only set it when asked
        body["generationConfig"]["temperature"] = temperature
    last = ""
    for n in range(retries):
        r = requests.post(URL.format(model=model), headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                          json=body, timeout=timeout)
        if r.status_code == 200:
            raw = r.json()
            return parse_answer(raw), raw
        try:
            err = r.json()
        except ValueError:
            err = {}
        last = f"HTTP {r.status_code}: {r.text[:600]}"
        if r.status_code in (429, 500, 502, 503, 504):
            time.sleep(_retry_delay(err, 2 ** (n + 2)))
            continue
        break
    raise GeminiError(f"Gemini request failed: {last}")


def parse_answer(raw: dict) -> dict:
    cands = raw.get("candidates") or []
    if not cands:
        raise GeminiError(f"no candidates (blocked?): {json.dumps(raw.get('promptFeedback', raw), ensure_ascii=False)[:600]}")
    c = cands[0]
    text = "".join(p.get("text", "") for p in (c.get("content") or {}).get("parts", []) if not p.get("thought"))
    if c.get("finishReason") not in (None, "STOP"):
        raise GeminiError(f"generation stopped: {c.get('finishReason')} (output may be cut). Text start: {text[:300]}")
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise GeminiError(f"answer is not valid JSON ({e}); start: {text[:300]}") from e
