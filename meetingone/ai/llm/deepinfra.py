"""Minimal DeepInfra client for OpenAI-compatible chat models (e.g. deepseek-ai/DeepSeek-V4.1-Flash-1017).
JSON output (response_format json_object) with the response schema written into the system message. No SDK dependency.
Errors are GeminiError so the callers (pipeline, Ask, backend) keep one exception type for "the LLM call failed"."""
from __future__ import annotations

import json
import re
import sys
import time

URL = "https://api.deepinfra.com/v1/openai/chat/completions"


def _log(msg: str) -> None:
    print(f"[llm {time.strftime('%H:%M:%S')}] {msg}", file=sys.stderr, flush=True)


def to_json_schema(schema):
    """Gemini responseSchema (OpenAPI subset: "OBJECT", nullable, propertyOrdering) -> plain JSON Schema."""
    if isinstance(schema, list):
        return [to_json_schema(s) for s in schema]
    if not isinstance(schema, dict):
        return schema
    out = {k: to_json_schema(v) for k, v in schema.items() if k not in ("nullable", "propertyOrdering")}
    if isinstance(out.get("type"), str):
        out["type"] = out["type"].lower()
        if schema.get("nullable"):
            out["type"] = [out["type"], "null"]
    return out


def _system_with_schema(system: str, schema: dict) -> str:
    return (f"{system}\n\nReturn ONLY one JSON object (no markdown, no text around it) that follows this JSON Schema. "
            f"Every required key must be present; use null where the schema allows it and the transcript does not say."
            f"\n{json.dumps(to_json_schema(schema), ensure_ascii=False)}")


def generate_json(system: str, user: str, schema: dict, api_key: str, model: str,
                  temperature: float | None = None, retries: int = 4, timeout: int = 300,
                  thinking: str | None = None) -> tuple[dict, dict]:
    """Returns (parsed JSON answer, raw API response). Retries 429/5xx. `thinking` is ignored (Gemini-only option)."""
    import requests

    from .gemini import GeminiError

    body = {
        "model": model,
        "messages": [{"role": "system", "content": _system_with_schema(system, schema)},
                     {"role": "user", "content": user}],
        "response_format": {"type": "json_object"},
    }
    if temperature is not None:
        body["temperature"] = temperature
    last = ""
    for n in range(retries):
        t0 = time.time()
        _log(f"calling {model} (attempt {n + 1}/{retries}, prompt {len(system) + len(user)} chars, timeout {timeout} s)...")
        try:
            r = requests.post(URL, headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                              json=body, timeout=timeout)
        except requests.exceptions.Timeout:
            last = f"no answer within {timeout} s"
            _log(last + "; retrying")
            continue
        except (requests.exceptions.ConnectionError, requests.exceptions.ChunkedEncodingError) as e:
            # Connection reset / TLS EOF / body cut mid-transfer (seen under overload). Fails fast, so back off like a
            # 5xx before retrying; after the last attempt it becomes GeminiError (fallback model, then llm_failed).
            last = f"connection error: {type(e).__name__}: {str(e)[:300]}"
            if n + 1 < retries:
                wait = 2 ** (n + 2)
                _log(f"{last}; waiting {wait} s before retrying")
                time.sleep(wait)
            continue
        if r.status_code == 200:
            raw = r.json()
            u = raw.get("usage") or {}
            _log(f"answer in {time.time() - t0:.0f} s (tokens: prompt {u.get('prompt_tokens')}, "
                 f"output {u.get('completion_tokens')})")
            return parse_answer(raw), raw
        last = f"HTTP {r.status_code}: {r.text[:600]}"
        if r.status_code in (429, 500, 502, 503, 504) and n + 1 < retries:
            m = re.match(r"\d+$", str(getattr(r, "headers", {}).get("retry-after", "")))
            wait = float(m.group(0)) + 1 if m else min(300, 2 ** (n + 2))
            _log(f"HTTP {r.status_code} after {time.time() - t0:.0f} s, waiting {wait:.0f} s before retrying")
            time.sleep(wait)
            continue
        break
    raise GeminiError(f"LLM request failed: {last}")


def parse_answer(raw: dict) -> dict:
    from .gemini import GeminiError

    choices = raw.get("choices") or []
    if not choices:
        raise GeminiError(f"no choices in the answer: {json.dumps(raw, ensure_ascii=False)[:600]}")
    c = choices[0]
    text = ((c.get("message") or {}).get("content") or "").strip()
    if c.get("finish_reason") not in (None, "stop"):
        raise GeminiError(f"generation stopped: {c.get('finish_reason')} (output may be cut). Text start: {text[:300]}")
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)  # some models still wrap the JSON in a code fence
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise GeminiError(f"answer is not valid JSON ({e}); start: {text[:300]}") from e
