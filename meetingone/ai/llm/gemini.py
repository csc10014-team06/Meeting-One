"""Minimal Gemini REST client (generateContent, JSON output with a response schema). No SDK dependency."""
from __future__ import annotations

import json
import re
import sys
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


def _log(msg: str) -> None:
    print(f"[gemini {time.strftime('%H:%M:%S')}] {msg}", file=sys.stderr, flush=True)


def generate_json(system: str, user: str, schema: dict, api_key: str, model: str = "deepseek-ai/DeepSeek-V4.1-Flash-1017",
                  temperature: float | None = None, retries: int = 4, timeout: int = 300,
                  thinking: str | None = None) -> tuple[dict, dict]:
    """Returns (parsed JSON answer, raw API response). Retries 429/5xx (free tier has low rate limits).
    Only models named gemini-* use this Gemini client; any other model goes to DeepInfra (ai/llm/deepinfra.py)."""
    if not model.startswith("gemini"):
        from . import deepinfra
        return deepinfra.generate_json(system, user, schema, api_key, model, temperature=temperature,
                                       retries=retries, timeout=timeout, thinking=thinking)
    import requests

    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": user}]}],
        "generationConfig": {"responseMimeType": "application/json", "responseSchema": schema},
    }
    if temperature is not None:  # Gemini 3 models are tuned for the default temperature: only set it when asked
        body["generationConfig"]["temperature"] = temperature
    if thinking:  # Gemini 3: thinkingLevel (e.g. "low", "high"); lower = faster, less reasoning
        body["generationConfig"]["thinkingConfig"] = {"thinkingLevel": thinking}
    last = ""
    for n in range(retries):
        t0 = time.time()
        _log(f"calling {model} (attempt {n + 1}/{retries}, prompt {len(system) + len(user)} chars, "
             f"thinking {thinking or 'default'}, timeout {timeout} s)...")
        try:
            r = requests.post(URL.format(model=model), headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                              json=body, timeout=timeout)
        except requests.exceptions.Timeout:
            last = f"no answer within {timeout} s"
            _log(last + "; retrying")
            continue
        except (requests.exceptions.ConnectionError, requests.exceptions.ChunkedEncodingError) as e:
            # Includes SSLError (e.g. SSLEOFError UNEXPECTED_EOF_WHILE_READING seen during a 503 overload) and a body
            # cut mid-transfer (ChunkedEncodingError is not a ConnectionError).
            # It fails fast, so back off like a 5xx before retrying; after the last attempt it becomes GeminiError.
            last = f"connection error: {type(e).__name__}: {str(e)[:300]}"
            if n + 1 < retries:
                wait = 2 ** (n + 2)
                _log(f"{last}; waiting {wait} s before retrying")
                time.sleep(wait)
            continue
        if r.status_code == 200:
            raw = r.json()
            u = raw.get("usageMetadata") or {}
            _log(f"answer in {time.time() - t0:.0f} s (tokens: prompt {u.get('promptTokenCount')}, "
                 f"thinking {u.get('thoughtsTokenCount')}, output {u.get('candidatesTokenCount')})")
            return parse_answer(raw), raw
        try:
            err = r.json()
        except ValueError:
            err = {}
        last = f"HTTP {r.status_code}: {r.text[:600]}"
        if r.status_code in (429, 500, 502, 503, 504) and n + 1 < retries:
            # 503 "high demand" is an overload on Google's side: back off much longer (15, 30, 60, 120 s, ... max 300)
            default = min(300, 15 * 2 ** n) if r.status_code == 503 else 2 ** (n + 2)
            wait = _retry_delay(err, default)
            msg = ((err.get("error") or {}).get("message") or "")[:200]
            _log(f"HTTP {r.status_code} after {time.time() - t0:.0f} s, waiting {wait:.0f} s before retrying. {msg}")
            time.sleep(wait)
            continue
        break
    raise GeminiError(f"Gemini request failed: {last}")


def parse_answer(raw: dict) -> dict:
    if "choices" in raw:  # DeepInfra / OpenAI-style answer (also what reuse_raw reads back)
        from . import deepinfra
        return deepinfra.parse_answer(raw)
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
