"""Audio helpers: 16 kHz mono working copy (original never modified), WAV read/write, slicing."""
from __future__ import annotations

import subprocess
import wave
from pathlib import Path

import numpy as np

SR = 16000


def ffmpeg_exe() -> str:
    """ffmpeg binary: $FFMPEG_BINARY, then ffmpeg on PATH, then the one bundled by the imageio-ffmpeg package."""
    import os
    import shutil
    env = os.environ.get("FFMPEG_BINARY", "").strip()
    if env:
        return env
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def to_working_wav(src: str | Path, out_dir: str | Path) -> Path:
    """Same ffmpeg settings as scripts/convert-audio.sh, but written into out_dir (never next to the original)."""
    src, out_dir = Path(src), Path(out_dir)
    if not src.is_file():
        raise FileNotFoundError(f"audio file not found: {src}")
    out_dir.mkdir(parents=True, exist_ok=True)
    dst = out_dir / f"{src.stem}.16k.wav"
    subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-i", str(src), "-ac", "1", "-ar", str(SR),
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


def slice_ms(x: np.ndarray, start_ms: int, end_ms: int) -> np.ndarray:
    return x[start_ms * SR // 1000: end_ms * SR // 1000]
