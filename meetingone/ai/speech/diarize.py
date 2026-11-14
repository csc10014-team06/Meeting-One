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


def center(emb: np.ndarray) -> np.ndarray:
    """Subtract the meeting-wide mean embedding and re-normalise. Removes what all windows share (same microphone,
    room, codec), so the clustering looks at differences between voices instead of the channel."""
    return l2norm(l2norm(emb) - l2norm(emb).mean(axis=0))


def relabel(labels: np.ndarray) -> np.ndarray:
    """Make labels contiguous 0..k-1, ordered by first appearance."""
    order: dict[int, int] = {}
    for x in labels.tolist():
        order.setdefault(x, len(order))
    return np.array([order[x] for x in labels.tolist()], dtype=int)


def merge_small_clusters(emb: np.ndarray, labels: np.ndarray, min_windows: int,
                         keep: set[int] | None = None) -> tuple[np.ndarray, list[dict]]:
    """Clusters with fewer than min_windows windows are folded into the most similar big cluster (cosine between
    centroids). Clusters in `keep` are never removed. Returns (new labels, list of merges for the report)."""
    labels = labels.copy()
    keep = keep or set()
    sizes = {c: int((labels == c).sum()) for c in np.unique(labels).tolist()}
    big = [c for c, n in sizes.items() if n >= min_windows or c in keep]
    if not big:  # everything is small: keep the largest one
        big = [max(sizes, key=sizes.get)]
    cent = {c: l2norm(l2norm(emb[labels == c]).mean(axis=0)) for c in sizes}
    merges = []
    for c, n in sorted(sizes.items(), key=lambda kv: kv[1]):
        if c in big:
            continue
        target = max(big, key=lambda b: float(cent[c] @ cent[b]))
        labels[labels == c] = target
        merges.append({"cluster": c, "windows": n, "into": target, "similarity": round(float(cent[c] @ cent[target]), 3)})
    return labels, merges


def cluster_to_k(emb: np.ndarray, k: int, min_windows: int, over: int = 3) -> tuple[np.ndarray, list[dict]]:
    """Forced number of speakers, robust to outliers: over-cluster into over*k groups, fold groups smaller than
    min_windows into their nearest big group, then repeatedly merge the two most similar groups until <= k remain."""
    labels = cluster_embeddings(emb, num_speakers=min(len(emb), over * k))
    labels, merges = merge_small_clusters(emb, labels, min_windows)
    while len(np.unique(labels)) > k:
        cs = np.unique(labels).tolist()
        cent = {c: l2norm(l2norm(emb[labels == c]).mean(axis=0)) for c in cs}
        best = max(((a, b) for i, a in enumerate(cs) for b in cs[i + 1:]), key=lambda p: float(cent[p[0]] @ cent[p[1]]))
        small, big = sorted(best, key=lambda c: int((labels == c).sum()))
        merges.append({"cluster": small, "windows": int((labels == small).sum()), "into": big,
                       "similarity": round(float(cent[small] @ cent[big]), 3), "why": "reduce_to_k"})
        labels[labels == small] = big
    return labels, merges


def link_chunk_speakers(win_labels: list[str], emb: np.ndarray, threshold: float = 0.3) -> np.ndarray:
    """API speaker labels look like 'c0:speaker_0', 'c1:speaker_0' when the audio was sent in several requests; ids are
    NOT comparable across requests. Link them with ECAPA: chunk by chunk, Hungarian-match each chunk's speakers to the
    global speakers seen so far by centroid similarity; a match below `threshold` becomes a new global speaker."""
    from scipy.optimize import linear_sum_assignment

    labs = np.array(win_labels)
    by_chunk: dict[str, list[str]] = {}
    for l in dict.fromkeys(win_labels):
        by_chunk.setdefault(l.split(":", 1)[0] if ":" in l else "c0", []).append(l)
    cent = lambda sel: l2norm(l2norm(emb[sel]).mean(axis=0))
    glob: list[np.ndarray] = []  # global centroids
    gsel: list[np.ndarray] = []
    to_global: dict[str, int] = {}
    for _, local in sorted(by_chunk.items(), key=lambda kv: int(kv[0][1:]) if kv[0][1:].isdigit() else 0):
        lc = [cent(labs == l) for l in local]
        if glob:
            sim = np.stack(lc) @ np.stack(glob).T
            rows, cols = linear_sum_assignment(-sim)
            for r, c in zip(rows, cols):
                if sim[r, c] >= threshold:
                    to_global[local[r]] = int(c)
        for i, l in enumerate(local):
            if l not in to_global:
                to_global[l] = len(glob)
                glob.append(lc[i])
                gsel.append(labs == l)
            else:
                g = to_global[l]
                gsel[g] = gsel[g] | (labs == l)
                glob[g] = cent(gsel[g])
    return np.array([to_global[l] for l in win_labels], dtype=int)


def turn_clips(turns: list[tuple[int, int, str]], dur_ms: int, merge_gap_ms: int = 500, max_ms: int = 30_000,
               pad_ms: int = 150, min_ms: int = 300) -> list[dict]:
    """Diarization turns -> audio clips to transcribe one by one ("diarize first, then ASR per turn").
    Consecutive turns of the same speaker with a gap <= merge_gap_ms are joined; clips longer than max_ms are split;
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
