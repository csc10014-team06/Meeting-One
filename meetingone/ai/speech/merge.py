"""Merge ASR segments with speaker turns by time overlap (largest overlap wins) and build the transcript JSON."""
from __future__ import annotations

from dataclasses import dataclass

from .diarize import Turn


@dataclass
class Merged:
    start_ms: int
    end_ms: int
    text: str
    cluster: int
    overlap_note: dict | None = None  # set when a 2nd speaker covers a notable share of the segment


def _ov(a0, a1, b0, b1) -> int:
    return max(0, min(a1, b1) - max(a0, b0))


def merge(asr, turns: list[Turn], note_ratio: float = 0.25) -> list[Merged]:
    """asr: objects with start_ms/end_ms/text. Segment with no overlapping turn -> cluster of the nearest turn."""
    if not turns:
        raise ValueError("no speaker turns")
    out = []
    for s in asr:
        share: dict[int, int] = {}
        for t in turns:
            o = _ov(s.start_ms, s.end_ms, t.start_ms, t.end_ms)
            if o:
                share[t.cluster] = share.get(t.cluster, 0) + o
        if share:
            ranked = sorted(share.items(), key=lambda kv: (-kv[1], kv[0]))
            best = ranked[0][0]
            note = None
            dur = max(s.end_ms - s.start_ms, 1)
            if len(ranked) > 1 and ranked[1][1] / dur >= note_ratio:
                note = {"winner": best, "other": ranked[1][0],
                        "winner_share": round(ranked[0][1] / dur, 2), "other_share": round(ranked[1][1] / dur, 2)}
        else:
            mid = (s.start_ms + s.end_ms) / 2
            best = min(turns, key=lambda t: abs((t.start_ms + t.end_ms) / 2 - mid)).cluster
            note = None
        out.append(Merged(s.start_ms, s.end_ms, s.text, best, note))
    return out
