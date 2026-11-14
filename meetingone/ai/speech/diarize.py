"""Diarization. APPROACH (explicit): the ASR spans act as the VAD (they only cover speech). Each span is cut into
2 s windows (1 s hop), every window gets an ECAPA embedding, and windows are clustered with average-linkage
agglomerative clustering on cosine distance -> anonymous speakers. If the API returned speaker labels per segment,
those labels are used instead of clustering. Windows -> speaker turns (adjacent same-speaker windows merged)."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.cluster.hierarchy import fcluster, linkage

from .embeddings import l2norm, windows


@dataclass
class Turn:
    start_ms: int
    end_ms: int
    cluster: int


def cluster_embeddings(emb: np.ndarray, threshold: float = 0.5, num_speakers: int | None = None) -> np.ndarray:
    """Cosine-distance average linkage. threshold = max cosine DISTANCE inside a cluster (1 - similarity)."""
    if len(emb) == 1:
        return np.zeros(1, dtype=int)
    z = linkage(l2norm(emb), method="average", metric="cosine")
    lab = fcluster(z, num_speakers, "maxclust") if num_speakers else fcluster(z, threshold, "distance")
    return lab - 1


def make_windows(spans: list[tuple[int, int]], win_ms: int = 2000, hop_ms: int = 1000):
    """-> list of (span_index, start_ms, end_ms)"""
    return [(i, a, b) for i, (s, e) in enumerate(spans) for a, b in windows(s, e, win_ms, hop_ms)]


def windows_to_turns(wins, labels, span_bounds: list[tuple[int, int]]) -> list[Turn]:
    """Inside a span, the border between two consecutive windows is the midpoint of their centres; the first window
    starts at the span start and the last ends at the span end. Touching windows of the same cluster are merged."""
    turns: list[Turn] = []
    n = len(wins)
    for k, ((i, a, b), lab) in enumerate(zip(wins, labels)):
        s0, e0 = span_bounds[i]
        c = (a + b) / 2
        prev_same = k > 0 and wins[k - 1][0] == i
        next_same = k + 1 < n and wins[k + 1][0] == i
        lo = int((((wins[k - 1][1] + wins[k - 1][2]) / 2) + c) / 2) if prev_same else s0
        hi = int((c + ((wins[k + 1][1] + wins[k + 1][2]) / 2)) / 2) if next_same else e0
        if hi <= lo:
            continue
        if turns and turns[-1].cluster == int(lab) and lo <= turns[-1].end_ms:
            turns[-1].end_ms = max(turns[-1].end_ms, hi)
        else:
            turns.append(Turn(lo, hi, int(lab)))
    return turns
