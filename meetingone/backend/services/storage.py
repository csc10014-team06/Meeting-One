"""Files under DATA_DIR (git-ignored, never served statically) and the ffmpeg calls.

    var/meetings/<meeting_id>/original.<ext>   the upload, untouched (D09)
                              playback.m4a     what the browser plays (AAC: exact seeking; WAV fallback)
                              work/            16 kHz WAV, raw API responses (reuse_raw)
    var/voice/<user_id>/<sample_id>.wav        16 kHz mono voice sample
"""
from __future__ import annotations

import re
import secrets
import shutil
import string
import subprocess
import wave
from pathlib import Path

from fastapi import UploadFile

from ai.speech.audio import ffmpeg_exe

from ..api.errors import ApiError

MEETING_EXT = (".wav", ".mp3", ".m4a", ".webm")
VOICE_EXT = (".wav", ".mp3", ".m4a", ".webm", ".ogg", ".mp4", ".oga")
_CT_EXT = {"audio/webm": ".webm", "video/webm": ".webm", "audio/ogg": ".ogg", "audio/mp4": ".mp4", "video/mp4": ".mp4",
           "audio/mpeg": ".mp3", "audio/wav": ".wav", "audio/x-wav": ".wav", "audio/wave": ".wav", "audio/x-m4a": ".m4a"}
CHUNK = 1024 * 1024


def new_meeting_id() -> str:
    alphabet = string.ascii_lowercase + string.digits
    return "mtg_" + "".join(secrets.choice(alphabet) for _ in range(12))


def meeting_dir(data_dir: Path, meeting_id: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", meeting_id):
        raise ValueError("bad meeting id")
    return data_dir / "meetings" / meeting_id


def voice_dir(data_dir: Path, user_id: int) -> Path:
    return data_dir / "voice" / str(int(user_id))


def extension(upload: UploadFile, allowed: tuple[str, ...]) -> str:
    """Extension from the client's file name, else from the content type. The name itself is never used as a path."""
    ext = Path(upload.filename or "").suffix.lower()
    if not ext:
        ext = _CT_EXT.get((upload.content_type or "").split(";")[0].strip().lower(), "")
    if ext not in allowed:
        raise ApiError(415, "unsupported_media_type", f"{ext or 'no extension'} is not supported",
                       {"allowed": list(allowed)})
    return ext


def save_upload(upload: UploadFile, dest: Path, max_mb: int) -> int:
    """Stream to disk; over the limit -> 413 and nothing left behind. Empty -> 422."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    limit, size = max_mb * 1024 * 1024, 0
    try:
        with dest.open("wb") as f:
            while chunk := upload.file.read(CHUNK):
                size += len(chunk)
                if size > limit:
                    raise ApiError(413, "file_too_large", f"file is larger than {max_mb} MB", {"max_mb": max_mb})
                f.write(chunk)
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    if size == 0:
        dest.unlink(missing_ok=True)
        raise ApiError(422, "invalid_request", "audio file is empty")
    return size


def _ffmpeg(*args: str, timeout: int = 900) -> None:
    subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", *args], check=True, capture_output=True, timeout=timeout)


def to_wav16k(src: Path, dst: Path, max_s: int | None = None) -> Path:
    """max_s: stop converting after that many seconds (+1, so the caller can tell the file was longer)."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    limit = ["-t", str(max_s + 1)] if max_s else []
    _ffmpeg("-i", str(src), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", *limit, str(dst))
    return dst


def make_playback(src: Path, out_dir: Path) -> Path:
    """AAC in m4a has a sample table, so the browser seeks exactly (webm recordings and VBR mp3 do not)."""
    m4a = out_dir / "playback.m4a"
    try:
        _ffmpeg("-i", str(src), "-vn", "-ac", "1", "-c:a", "aac", "-b:a", "64k", "-movflags", "+faststart", str(m4a))
        return m4a
    except (subprocess.CalledProcessError, OSError):
        m4a.unlink(missing_ok=True)
        return to_wav16k(src, out_dir / "playback.wav")


def wav_duration_ms(path: Path) -> int:
    with wave.open(str(path), "rb") as w:
        return int(w.getnframes() * 1000 / w.getframerate())


def duration_ms(path: Path) -> int:
    """Length of any audio file (0 if unknown)."""
    if path.suffix.lower() == ".wav":
        try:
            return wav_duration_ms(path)
        except (wave.Error, EOFError):
            pass
    r = subprocess.run([ffmpeg_exe(), "-hide_banner", "-i", str(path)], capture_output=True, text=True, timeout=60)
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", r.stderr)
    if not m:
        return 0
    h, mi, s = int(m.group(1)), int(m.group(2)), float(m.group(3))
    return int((h * 3600 + mi * 60 + s) * 1000)


def remove_tree(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=True)


def media_type(path: Path) -> str:
    return {".m4a": "audio/mp4", ".wav": "audio/wav", ".mp3": "audio/mpeg", ".webm": "audio/webm"}.get(
        path.suffix.lower(), "application/octet-stream")
