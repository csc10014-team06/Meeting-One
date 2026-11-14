"""Audio helpers: 16 kHz mono working copy (original never modified), WAV reading, chunk planning."""
from __future__ import annotations

import subprocess
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np

SR = 16000


def to_working_wav(src: str | Path, out_dir: str | Path) -> Path:
    """Same ffmpeg settings as scripts/convert-audio.sh, but written into out_dir (never next to the original)."""
    src, out_dir = Path(src), Path(out_dir)
    if not src.is_file():
        raise FileNotFoundError(f"audio file not found: {src}")
    out_dir.mkdir(parents=True, exist_ok=True)
    dst = out_dir / f"{src.stem}.16k.wav"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-ac", "1", "-ar", str(SR),
                    "-c:a", "pcm_s16le", str(dst)], check=True)
    return dst


def read_wav(path: str | Path) -> np.ndarray:
    """16 kHz mono pcm16 WAV -> float32 in [-1, 1]."""
    with wave.open(str(path), "rb") as w:
        if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (SR, 1, 2):
            raise ValueError(f"{path}: expected 16 kHz mono 16-bit WAV (use to_working_wav)")
        data = w.readframes(w.getnframes())
    return np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768.0


def write_wav(path, x: np.ndarray) -> None:
    """path: a filesystem path or a binary file-like object (e.g. io.BytesIO)."""
    pcm = (np.clip(x, -1, 1) * 32767).astype("<i2")
    target = path if hasattr(path, "write") else str(path)
    with wave.open(target, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


@dataclass(frozen=True)
class Chunk:
    index: int
    core_start_ms: int  # this chunk "owns" segments whose midpoint is in [core_start, core_end)
    core_end_ms: int
    start_ms: int  # audio actually sent = core extended by the overlap on both sides
    end_ms: int


def plan_chunks(duration_ms: int, chunk_s: float = 600, overlap_s: float = 5) -> list[Chunk]:
    c, o = int(chunk_s * 1000), int(overlap_s * 1000)
    if c <= 0 or o < 0 or 2 * o >= c:
        raise ValueError("need chunk_s > 0 and 0 <= overlap_s < chunk_s/2")
    if duration_ms <= c + 2 * o:  # one request is enough
        return [Chunk(0, 0, duration_ms, 0, duration_ms)]
    out, s, i = [], 0, 0
    while s < duration_ms:
        e = min(s + c, duration_ms)
        out.append(Chunk(i, s, e, max(0, s - o), min(duration_ms, e + o)))
        s, i = e, i + 1
    return out


def slice_ms(x: np.ndarray, start_ms: int, end_ms: int) -> np.ndarray:
    return x[start_ms * SR // 1000: end_ms * SR // 1000]
