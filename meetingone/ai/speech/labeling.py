"""Voice-profile labelling: cosine similarity between diarized clusters and member centroids, 1:1 Hungarian assignment,
threshold -> unknown (never guess, P02). Handles more or fewer clusters than members."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.optimize import linear_sum_assignment

from .embeddings import l2norm


def centroid(emb: np.ndarray) -> np.ndarray:
    return l2norm(l2norm(emb).mean(axis=0))


def similarity_matrix(cluster_centroids: np.ndarray, member_centroids: np.ndarray) -> np.ndarray:
    """(n_clusters, n_members) cosine similarity."""
    return l2norm(cluster_centroids) @ l2norm(member_centroids).T


@dataclass
class Assignment:
    cluster: int
    member: str | None  # None = unknown -> speaker_id kept, display_name null
    similarity: float | None  # similarity with the assigned (or best-unassigned) member
    reason: str  # "assigned" | "below_threshold" | "no_member_left"


def assign(sim: np.ndarray, members: list[str], threshold: float = 0.35) -> list[Assignment]:
    n_c, n_m = sim.shape
    if n_m != len(members):
        raise ValueError("members does not match sim columns")
    rows, cols = linear_sum_assignment(-sim)  # maximise total similarity, each member used at most once
    chosen = dict(zip(rows.tolist(), cols.tolist()))
    out = []
    for c in range(n_c):
        if c not in chosen:
            out.append(Assignment(c, None, None, "no_member_left"))  # more clusters than members
            continue
        m = chosen[c]
        s = float(sim[c, m])
        out.append(Assignment(c, members[m], s, "assigned") if s >= threshold
                   else Assignment(c, None, s, "below_threshold"))
    return out


@dataclass
class WindowAssignment:
    labels: np.ndarray  # member index (0..n_members-1) or -1 = left for anonymous clustering
    best_sim: np.ndarray
    margin: np.ndarray  # best - second best


def assign_windows(win_emb: np.ndarray, member_centroids: np.ndarray, threshold: float = 0.35,
                   margin: float = 0.05) -> WindowAssignment:
    """Window mode: score every window directly against the member profiles. A window gets a member only if its best
    similarity is >= threshold AND beats the second best by >= margin; otherwise it stays unassigned (-1)."""
    sim = l2norm(win_emb) @ l2norm(member_centroids).T
    order = np.sort(sim, axis=1)
    best = order[:, -1]
    second = order[:, -2] if sim.shape[1] > 1 else np.full(len(sim), -1.0)
    lab = np.where((best >= threshold) & (best - second >= margin), sim.argmax(axis=1), -1)
    return WindowAssignment(lab.astype(int), best, best - second)
