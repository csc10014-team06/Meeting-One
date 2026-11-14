"""ECAPA speaker embeddings (speechbrain/spkrec-ecapa-voxceleb). torch/speechbrain are imported lazily so tests run without them."""
from __future__ import annotations

import numpy as np

from .audio import SR

MODEL = "speechbrain/spkrec-ecapa-voxceleb"


def l2norm(x: np.ndarray) -> np.ndarray:
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-9)


class EcapaEmbedder:
    def __init__(self, source: str = MODEL, savedir: str = "pretrained_models/spkrec-ecapa-voxceleb"):
        import torch

        try:
            from speechbrain.inference.speaker import EncoderClassifier
        except ImportError:  # speechbrain < 1.0
            from speechbrain.pretrained import EncoderClassifier
        self._torch = torch
        self._model = EncoderClassifier.from_hparams(source=source, savedir=savedir, run_opts={"device": "cpu"})

    def embed(self, waves: list[np.ndarray], min_samples: int = SR // 2) -> np.ndarray:
        """list of float32 mono 16 kHz arrays -> (n, 192) L2-normalised embeddings."""
        out = []
        for w in waves:
            if len(w) < min_samples:  # pad very short windows by repeating
                w = np.tile(w, int(np.ceil(min_samples / max(len(w), 1))))[:min_samples]
            with self._torch.no_grad():
                e = self._model.encode_batch(self._torch.from_numpy(w).unsqueeze(0)).squeeze().cpu().numpy()
            out.append(e)
        return l2norm(np.stack(out))


def windows(start_ms: int, end_ms: int, win_ms: int = 2000, hop_ms: int = 1000) -> list[tuple[int, int]]:
    """Sliding windows inside one span; a span shorter than a window gives a single window."""
    if end_ms - start_ms <= win_ms:
        return [(start_ms, end_ms)]
    out, s = [], start_ms
    while s + win_ms < end_ms:
        out.append((s, s + win_ms))
        s += hop_ms
    out.append((end_ms - win_ms, end_ms))
    return out
