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
