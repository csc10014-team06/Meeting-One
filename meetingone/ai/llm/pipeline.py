"""LLM step as a library call: transcript JSON -> tasks JSON (format 2.0.0, with the meeting summary).
No prints, no sys.exit: errors are PipelineError (codes of the API contract)."""
from __future__ import annotations

import datetime
import json
import time
from pathlib import Path
from typing import Callable

from ..errors import INTERNAL_ERROR, INVALID_REQUEST, LLM_FAILED, PipelineError
from . import extract, gemini, prompt


def extract_tasks(transcript: dict, *, api_key: str, model: str, fallback_models: list[str] | None = None,
                  meeting_date: str | None = None, thinking: str | None = None, timeout: int = 300, retries: int = 6,
                  workdir: str | Path | None = None, reuse_raw: bool = False,
                  participants: list[dict] | None = None,
                  key_for: Callable[[str], str] | None = None) -> tuple[dict, dict]:
    """key_for(model) -> that model's API key (Config.llm_key_for); without it api_key is used for every model.
    -> (tasks document, info). info: model used, issues (every repair/rejection of the model's answer), token usage,
    seconds. meeting_date overrides the transcript's (relative dates like 'thứ Năm' are resolved from it).
    workdir (optional) receives prompt.txt and the raw answer (reuse_raw=True re-uses it)."""
    try:
        from ..speech.transcript import validate as validate_transcript
        validate_transcript(transcript)
    except Exception as e:
        raise PipelineError(INVALID_REQUEST, f"transcript is not valid: {e}") from e
    tr = dict(transcript)
    if meeting_date:
        try:
            datetime.date.fromisoformat(meeting_date)
        except ValueError as e:
            raise PipelineError(INVALID_REQUEST, f"meeting_date must be YYYY-MM-DD, got {meeting_date!r}") from e
        tr["meeting_date"] = meeting_date
    t0 = time.time()
    team = prompt.roster(participants)
    user = prompt.build_user_prompt(tr, participants=participants)
    raw_path = None
    if workdir:
        workdir = Path(workdir)
        workdir.mkdir(parents=True, exist_ok=True)
        raw_path = workdir / f"{tr['meeting_id']}.llm_raw.json"
        (workdir / f"{tr['meeting_id']}.prompt.txt").write_text(prompt.SYSTEM + "\n\n=====\n\n" + user, encoding="utf-8")
    try:
        if reuse_raw and raw_path and raw_path.exists():
            raw = json.loads(raw_path.read_text(encoding="utf-8"))
            answer = gemini.parse_answer(raw)
        else:
            models = [model] + list(fallback_models or [])
            keys = {m: (key_for(m) if key_for else api_key) for m in models}
            if not any(keys.values()):
                raise PipelineError(INTERNAL_ERROR, "no LLM API key for the configured models "
                                                    "(DEEPINFRA_API_KEY / LLM_API_KEY / GEMINI_API_KEY)")
            errors = []
            for m in models:
                if not keys[m]:
                    errors.append(f"{m}: no API key for this model's provider")
                    continue
                try:
                    answer, raw = gemini.generate_json(prompt.SYSTEM, user, prompt.RESPONSE_SCHEMA, keys[m], m,
                                                       timeout=timeout, thinking=thinking, retries=retries)
                    model = m
                    break
                except gemini.GeminiError as e:
                    errors.append(f"{m}: {str(e)[:300]}")
            else:
                raise PipelineError(LLM_FAILED, "all models failed", {"errors": errors})
            if raw_path:
                raw_path.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
    except gemini.GeminiError as e:
        raise PipelineError(LLM_FAILED, str(e)[:500]) from e
    doc, issues = extract.build_tasks(answer, tr, roster=team)
    try:
        extract.validate(doc, tr)
    except Exception as e:
        raise PipelineError(INTERNAL_ERROR, f"tasks failed validation: {e}") from e
    info = {"model": model, "thinking": thinking, "meeting_date": tr["meeting_date"], "issues": issues,
            "usage": raw.get("usageMetadata") or raw.get("usage") or {}, "seconds": round(time.time() - t0, 1),
            "n_segments": len(tr["segments"])}
    return doc, info
