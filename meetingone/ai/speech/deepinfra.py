"""DeepInfra OpenAI-compatible speech-to-text client + response parser + chunk stitching.

The real response shape of the Nemotron model was NOT verified (no network when this was written): the parser accepts the
OpenAI `verbose_json` shape (segments[] with start/end in SECONDS, optional `speaker`), falls back to word timestamps,
and otherwise raises with a clear message. The raw response of every chunk is saved so the shape can be inspected.
"""
from __future__ import annotations

import io
import json
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .audio import SR, Chunk, slice_ms, write_wav

URL = "https://api.deepinfra.com/v1/openai/audio/transcriptions"
MODEL = "nvidia/NVIDIA-Nemotron-3.5-Transcribe-30B-A4B"


@dataclass
class AsrSegment:
    start_ms: int
    end_ms: int
    text: str
    speaker: str | None = None  # only if the API returns speaker labels


class AsrFormatError(RuntimeError):
    pass


def _ms(sec) -> int:
    return int(round(float(sec) * 1000))


def parse_response(resp: dict, gap_s: float = 0.8, max_words: int = 40) -> list[AsrSegment]:
    segs = resp.get("segments")
    out: list[AsrSegment] = []
    if segs:
        for s in segs:
            text = (s.get("text") or "").strip()
            if text:
                spk = s.get("speaker")
                out.append(AsrSegment(_ms(s["start"]), _ms(s["end"]), text, None if spk is None else str(spk)))
        return out
    words = resp.get("words")
    if words:  # group words into pseudo-segments at pauses
        cur: list[dict] = []
        for w in words:
            if cur and (float(w["start"]) - float(cur[-1]["end"]) > gap_s or len(cur) >= max_words):
                out.append(_group(cur))
                cur = []
            cur.append(w)
        if cur:
            out.append(_group(cur))
        return out
    raise AsrFormatError("API response has neither 'segments' nor 'words' with timestamps; "
                         f"keys={sorted(resp)}. Inspect the saved *.raw.*.json and adapt deepinfra.parse_response.")


def _group(ws: list[dict]) -> AsrSegment:
    text = " ".join((w.get("word") or w.get("text") or "").strip() for w in ws).strip()
    return AsrSegment(_ms(ws[0]["start"]), _ms(ws[-1]["end"]), text)


def stitch(per_chunk: list[tuple[Chunk, list[AsrSegment]]]) -> list[AsrSegment]:
    """Re-offset chunk-local times to absolute and drop overlap duplicates: a chunk keeps only segments whose midpoint is in its core."""
    out: list[AsrSegment] = []
    for ch, segs in per_chunk:
        for s in segs:
            a, b = s.start_ms + ch.start_ms, s.end_ms + ch.start_ms
            if ch.core_start_ms <= (a + b) / 2 < ch.core_end_ms or (len(per_chunk) == 1):
                out.append(AsrSegment(a, max(a, b), s.text, s.speaker))
    return sorted(out, key=lambda s: (s.start_ms, s.end_ms))


def transcribe_chunk(wav: np.ndarray, api_key: str, model: str = MODEL, language: str = "vi",
                     url: str = URL, retries: int = 3) -> dict:
    import requests

    buf = io.BytesIO()
    write_wav(buf, wav)
    if buf.getbuffer().nbytes <= 44:  # WAV header only
        raise ValueError("audio chunk is empty")
    attempts = [
        {"model": model, "language": language, "response_format": "verbose_json",
         "timestamp_granularities[]": ["segment", "word"]},
        {"model": model, "language": language, "response_format": "verbose_json"},  # if the model rejects granularities
    ]
    last = ""
    for form in attempts:
        for n in range(retries):
            r = requests.post(url, headers={"Authorization": f"bearer {api_key}"}, data=form,
                              files={"file": ("chunk.wav", buf.getvalue(), "audio/wav")}, timeout=600)
            if r.status_code == 200:
                return r.json()
            last = f"HTTP {r.status_code}: {r.text[:500]}"
            if r.status_code in (429, 500, 502, 503, 504):
                time.sleep(2 ** (n + 1))
                continue
            break  # 4xx: try the next (simpler) form
    raise RuntimeError(f"DeepInfra request failed: {last}")


def transcribe(wav: np.ndarray, chunks: list[Chunk], api_key: str, raw_dir: Path, meeting_id: str, **kw):
    """Returns (stitched segments, list of API seconds-of-audio sent). Saves each raw response."""
    per_chunk, sent_ms = [], 0
    for ch in chunks:
        resp = transcribe_chunk(slice_ms(wav, ch.start_ms, ch.end_ms), api_key, **kw)
        (raw_dir / f"{meeting_id}.raw.chunk{ch.index:02d}.json").write_text(
            json.dumps(resp, ensure_ascii=False, indent=2), encoding="utf-8")
        per_chunk.append((ch, parse_response(resp)))
        sent_ms += ch.end_ms - ch.start_ms
    return stitch(per_chunk), sent_ms
