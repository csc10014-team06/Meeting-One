"""Diarization turns -> clips to transcribe, and ECAPA windows inside the turns (for speaker naming)."""
from __future__ import annotations

import numpy as np

from .embeddings import windows


def turn_clips(turns: list[tuple[int, int, str]], dur_ms: int, merge_gap_ms: int = 500, max_ms: int = 30_000,
               pad_ms: int = 150, min_ms: int = 300) -> list[dict]:
    """Consecutive turns of the same speaker with a gap <= merge_gap_ms are joined; clips longer than max_ms are split;
    clips shorter than min_ms are dropped. Audio is padded by pad_ms on both sides (the output keeps the turn times)."""
    joined: list[list] = []
    for a, b, spk in sorted(turns):
        if joined and joined[-1][2] == spk and a - joined[-1][1] <= merge_gap_ms:
            joined[-1][1] = max(joined[-1][1], b)
        else:
            joined.append([a, b, spk])
    clips = []
    for a, b, spk in joined:
        n = max(1, int(np.ceil((b - a) / max_ms)))
        step = (b - a) / n
        for i in range(n):
            s, e = int(a + i * step), int(a + (i + 1) * step) if i < n - 1 else b
            if e - s >= min_ms:
                clips.append({"start_ms": s, "end_ms": e, "speaker": spk,
                              "audio_start_ms": max(0, s - pad_ms), "audio_end_ms": min(dur_ms, e + pad_ms)})
    return clips


def make_windows(turns: list[tuple[int, int, str]], win_ms: int = 2000, hop_ms: int = 1000):
    """-> list of (speaker_label, start_ms, end_ms): 2 s windows inside every turn (ECAPA input)."""
    return [(spk, a, b) for s, e, spk in turns for a, b in windows(s, e, win_ms, hop_ms)]
