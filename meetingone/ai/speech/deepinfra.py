"""DeepInfra clients (native endpoint POST /v1/inference/<model>, multipart field `audio`).

- Diarization: `nvidia/Nemotron-3-Diarization` on the whole meeting -> speaker turns (`speaker_segments`, seconds).
- Transcription: `nvidia/NVIDIA-Nemotron-3.5-Transcribe-30B-A4B` on ONE diarization turn at a time. Only the
  response's top-level `text` is used: on Kịch bản 3 the model's segment/word timestamps did not match the audio,
  while its full text was accurate and in order (see README).
"""
from __future__ import annotations

import io
import json
import time

import numpy as np

from .audio import slice_ms, write_wav

NATIVE_URL = "https://api.deepinfra.com/v1/inference/{model}"
MODEL = "nvidia/NVIDIA-Nemotron-3.5-Transcribe-30B-A4B"
DIAR_MODEL = "nvidia/Nemotron-3-Diarization"


class ApiFormatError(RuntimeError):
    pass


def _ms(sec) -> int:
    return int(round(float(sec) * 1000))


def _wav_bytes(wav: np.ndarray) -> bytes:
    buf = io.BytesIO()
    write_wav(buf, wav)
    if buf.getbuffer().nbytes <= 44:  # WAV header only
        raise ValueError("audio is empty")
    return buf.getvalue()


def _post(model: str, api_key: str, forms: list[dict], wav_bytes: bytes, retries: int = 3) -> dict:
    """Tries each form in turn (a 4xx moves to the next, simpler form); retries 429/5xx with backoff."""
    import requests

    last = ""
    for form in forms:
        for n in range(retries):
            r = requests.post(NATIVE_URL.format(model=model), headers={"Authorization": f"bearer {api_key}"},
                              data=form, files={"audio": ("audio.wav", wav_bytes, "audio/wav")}, timeout=900)
            if r.status_code == 200:
                return r.json()
            last = f"HTTP {r.status_code}: {r.text[:500]}"
            if r.status_code in (429, 500, 502, 503, 504):
                time.sleep(2 ** (n + 1))
                continue
            break
    raise RuntimeError(f"DeepInfra request failed ({model}): {last}")


# ---------------- diarization ----------------
def diarize_audio(wav: np.ndarray, api_key: str, model: str = DIAR_MODEL) -> dict:
    """One request for the whole meeting, so speaker ids are consistent over the whole file."""
    return _post(model, api_key, [{}], _wav_bytes(wav))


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
    first = {k: (v[0] if isinstance(v, list) and v else v) for k, v in resp.items() if k != "text"}
    raise ApiFormatError("diarization response: no turns with start/end/speaker found. First item of each key: "
                         + json.dumps(first, ensure_ascii=False, default=str)[:1500])


# ---------------- transcription (one clip per turn) ----------------
def transcribe_clip(wav: np.ndarray, api_key: str, model: str = MODEL, language: str = "vi") -> dict:
    """No diarization. `language` is dropped automatically if the model rejects it."""
    return _post(model, api_key, [{"language": language}, {}], _wav_bytes(wav))


def response_text(resp: dict) -> str:
    """Full text of a response: the top-level `text` (correct order), else the segments joined."""
    t = (resp.get("text") or "").strip()
    return t or " ".join((s.get("text") or "").strip() for s in resp.get("segments") or []).strip()


def transcribe_clips(wav: np.ndarray, clips: list[dict], api_key: str, workers: int = 4, on_clip=None,
                     **kw) -> list[dict]:
    """Transcribe each clip in parallel; returns the raw responses in clip order.
    on_clip(done, total) is called from the calling thread as results arrive (in clip order)."""
    from concurrent.futures import ThreadPoolExecutor

    def one(c):
        return transcribe_clip(slice_ms(wav, c["audio_start_ms"], c["audio_end_ms"]), api_key, **kw)

    out = []
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        for r in ex.map(one, clips):
            out.append(r)
            if on_clip:
                on_clip(len(out), len(clips))
    return out
