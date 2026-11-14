"""DeepInfra speech-to-text client + response parser + chunk stitching.

Default: the NATIVE endpoint  POST /v1/inference/<model>  (multipart `audio`, `diarize=true`, `chunk_level`), which
returns segments[{id,start,end,speaker,text}] (seconds) + words[] — i.e. ASR and diarization in one call
(shape from the DeepInfra model page). Fallback `--api openai`: the OpenAI-compatible /v1/openai/audio/transcriptions
endpoint, which gives timestamps but NO speaker labels (then ECAPA clustering is used).
The raw response of every chunk is saved so the real shape can be inspected.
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
NATIVE_URL = "https://api.deepinfra.com/v1/inference/{model}"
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
                spk = s.speaker
                if spk is not None and len(per_chunk) > 1:  # API speaker ids are only valid inside one request
                    spk = f"c{ch.index}:{spk}"
                out.append(AsrSegment(a, max(a, b), s.text, spk))
    return sorted(out, key=lambda s: (s.start_ms, s.end_ms))


def _post(url: str, api_key: str, forms: list[dict], file_field: str, wav_bytes: bytes, retries: int) -> dict:
    import requests

    last = ""
    for form in forms:
        for n in range(retries):
            r = requests.post(url, headers={"Authorization": f"bearer {api_key}"}, data=form,
                              files={file_field: ("chunk.wav", wav_bytes, "audio/wav")}, timeout=900)
            if r.status_code == 200:
                return r.json()
            last = f"HTTP {r.status_code}: {r.text[:500]}"
            if r.status_code in (429, 500, 502, 503, 504):
                time.sleep(2 ** (n + 1))
                continue
            break  # 4xx: try the next (simpler) form
    raise RuntimeError(f"DeepInfra request failed: {last}")


def transcribe_chunk(wav: np.ndarray, api_key: str, model: str = MODEL, language: str = "vi", api: str = "native",
                     diarize: bool = True, chunk_level: str = "segment", retries: int = 3) -> dict:
    buf = io.BytesIO()
    write_wav(buf, wav)
    if buf.getbuffer().nbytes <= 44:  # WAV header only
        raise ValueError("audio chunk is empty")
    if api == "native":
        base = {"diarize": "true" if diarize else "false", "chunk_level": chunk_level}
        forms = [{**base, "language": language}, base]  # retry without `language` if the model rejects it
        return _post(NATIVE_URL.format(model=model), api_key, forms, "audio", buf.getvalue(), retries)
    forms = [
        {"model": model, "language": language, "response_format": "verbose_json",
         "timestamp_granularities[]": ["segment", "word"]},
        {"model": model, "language": language, "response_format": "verbose_json"},
    ]
    return _post(URL, api_key, forms, "file", buf.getvalue(), retries)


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


# ---------------- dedicated diarization model (nvidia/Nemotron-3-Diarization) ----------------
DIAR_MODEL = "nvidia/Nemotron-3-Diarization"


def diarize_audio(wav: np.ndarray, api_key: str, model: str = DIAR_MODEL, retries: int = 3) -> dict:
    """One request for the whole meeting, so speaker ids are consistent over the whole file."""
    buf = io.BytesIO()
    write_wav(buf, wav)
    if buf.getbuffer().nbytes <= 44:
        raise ValueError("audio is empty")
    return _post(NATIVE_URL.format(model=model), api_key, [{}], "audio", buf.getvalue(), retries)


_TIME_KEYS = [("start_ms", "end_ms", 1), ("start", "end", 1000), ("start_time", "end_time", 1000),
              ("start_s", "end_s", 1000), ("start_sec", "end_sec", 1000), ("begin", "end", 1000)]
_SPK_KEYS = ("speaker", "speaker_id", "speaker_label", "label", "spk")
_LIST_KEYS = ("speaker_segments", "diarization", "turns", "segments", "speakers", "output", "results", "result")


def _times(x) -> tuple[int, int] | None:
    if isinstance(x, (list, tuple)) and len(x) >= 2 and all(isinstance(v, (int, float)) for v in x[:2]):
        return _ms(x[0]), _ms(x[1])
    if isinstance(x, dict):
        for a, b, mul in _TIME_KEYS:
            if a in x and b in x:
                return (int(x[a]), int(x[b])) if mul == 1 else (_ms(x[a]), _ms(x[b]))
    return None


def _speaker(x, default=None):
    if isinstance(x, dict):
        for k in _SPK_KEYS:
            if x.get(k) is not None:
                return str(x[k])
    if isinstance(x, (list, tuple)) and len(x) >= 3:
        return str(x[2])
    return default


def _turns_from(obj, default_spk=None) -> list[tuple[int, int, str]]:
    """List of turns (dicts or [start, end, speaker]) or a dict {speaker: [turns]}."""
    out = []
    if isinstance(obj, list):
        for x in obj:
            t, spk = _times(x), _speaker(x, default_spk)
            if t and spk is not None and t[1] > t[0]:
                out.append((t[0], t[1], spk))
    elif isinstance(obj, dict) and obj and all(isinstance(v, list) for v in obj.values()):
        for spk, lst in obj.items():
            out += _turns_from(lst, str(spk))
    return out


def parse_diarization(resp: dict) -> list[tuple[int, int, str]]:
    """-> sorted [(start_ms, end_ms, speaker_label)]. Looks in `speaker_segments` first, then `segments`, ..."""
    for k in _LIST_KEYS:
        if k in resp:
            turns = _turns_from(resp[k])
            if turns:
                return sorted(turns)
    first = {k: (v[0] if isinstance(v, list) and v else v) for k, v in resp.items() if k not in ("text",)}
    raise AsrFormatError("diarization response: no turns with start/end/speaker found. First item of each key: "
                         + json.dumps(first, ensure_ascii=False, default=str)[:1500])


@dataclass
class AsrWord:
    start_ms: int
    end_ms: int
    text: str


def parse_words(resp: dict) -> list[AsrWord]:
    out = []
    for w in resp.get("words") or []:
        t = (w.get("word") or w.get("text") or "").strip()
        if t and "start" in w and "end" in w:
            out.append(AsrWord(_ms(w["start"]), _ms(w["end"]), t))
    return out


def stitch_words(per_chunk: list[tuple[Chunk, list[AsrWord]]]) -> list[AsrWord]:
    out = []
    for ch, ws in per_chunk:
        for w in ws:
            a, b = w.start_ms + ch.start_ms, w.end_ms + ch.start_ms
            if ch.core_start_ms <= (a + b) / 2 < ch.core_end_ms or len(per_chunk) == 1:
                out.append(AsrWord(a, max(a, b), w.text))
    return sorted(out, key=lambda w: (w.start_ms, w.end_ms))


def response_text(resp: dict) -> str:
    """Full text of a response. Prefer the top-level `text` (correct order) over the segments."""
    t = (resp.get("text") or "").strip()
    return t or " ".join((s.get("text") or "").strip() for s in resp.get("segments") or []).strip()


def transcribe_clips(wav: np.ndarray, clips: list[dict], api_key: str, workers: int = 4, **kw) -> list[dict]:
    """Transcribe each clip (no diarization) in parallel; returns the raw responses in clip order."""
    from concurrent.futures import ThreadPoolExecutor

    def one(c):
        return transcribe_chunk(slice_ms(wav, c["audio_start_ms"], c["audio_end_ms"]), api_key, diarize=False, **kw)

    with ThreadPoolExecutor(max_workers=workers) as ex:
        return list(ex.map(one, clips))
