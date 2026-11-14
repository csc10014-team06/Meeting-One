"""Speech pipeline test harness.  Usage (from the meetingone/ folder):
  python -m ai.speech.run_test --audio meeting.m4a --samples voice_samples/ --out ai/speech/out/run1
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

from . import audio, deepinfra, diarize, labeling, members, merge, report, transcript


def load_env(path: Path) -> None:
    """Tiny .env reader (no dependency); real environment variables win."""
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def member_centroids(embedder, sample_map: dict[str, list[Path]]) -> tuple[list[str], np.ndarray]:
    names, cents = [], []
    for member, files in sample_map.items():
        embs = []
        for f in files:
            with tempfile.TemporaryDirectory() as tmp:  # voice samples are biometric data: no copies left on disk
                wav = audio.read_wav(audio.to_working_wav(f, tmp))
            win = [(a, b) for a, b in diarize.windows(0, int(len(wav) / audio.SR * 1000), 4000, 2000)]
            embs.append(embedder.embed([audio.slice_ms(wav, a, b) for a, b in win]))
        names.append(member)
        cents.append(labeling.centroid(np.concatenate(embs)))
    return names, np.stack(cents)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--audio", required=True, help="meeting recording (wav/mp3/m4a/webm), read-only")
    ap.add_argument("--samples", required=True, help="voice samples dir: <member>/*.wav or <member>_NN.wav")
    ap.add_argument("--out", required=True, help="output folder (keep it git-ignored: contains real voices/text)")
    ap.add_argument("--meeting-id", default=None)
    ap.add_argument("--meeting-date", default=datetime.date.today().isoformat())
    ap.add_argument("--language", default="vi", help="ASR language hint (output field is vi-VN)")
    ap.add_argument("--threshold", type=float, default=0.35, help="min cosine similarity to name a speaker (else null)")
    ap.add_argument("--cluster-threshold", type=float, default=0.5, help="max cosine distance inside one cluster")
    ap.add_argument("--num-speakers", type=int, default=None, help="force the number of clusters (default: automatic)")
    ap.add_argument("--chunk-s", type=float, default=600)
    ap.add_argument("--overlap-s", type=float, default=5)
    ap.add_argument("--price-per-min", type=float, default=None, help="USD per audio minute (or env DEEPINFRA_PRICE_PER_MIN)")
    ap.add_argument("--model", default=deepinfra.MODEL)
    ap.add_argument("--reuse-raw", action="store_true", help="re-use saved raw API responses in --out instead of calling the API")
    a = ap.parse_args(argv)

    load_env(Path(".env"))
    key = os.environ.get("DEEPINFRA_API_KEY", "")
    if not key and not a.reuse_raw:
        sys.exit("DEEPINFRA_API_KEY is not set (put it in .env, never in Git)")
    price = a.price_per_min if a.price_per_min is not None else (
        float(os.environ["DEEPINFRA_PRICE_PER_MIN"]) if os.environ.get("DEEPINFRA_PRICE_PER_MIN") else None)

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    src = Path(a.audio)
    mid = a.meeting_id or src.stem
    T: dict[str, float] = {}
    t0 = time.time()

    def tick(name):
        nonlocal t0
        T[name] = time.time() - t0
        t0 = time.time()

    sample_map = members.collect_samples(a.samples)
    wav_path = audio.to_working_wav(src, out)
    wav = audio.read_wav(wav_path)
    dur = int(len(wav) / audio.SR * 1000)
    tick("convert_audio")

    chunks = audio.plan_chunks(dur, a.chunk_s, a.overlap_s)
    if a.reuse_raw:
        per = [(c, deepinfra.parse_response(json.loads((out / f"{mid}.raw.chunk{c.index:02d}.json").read_text(encoding="utf-8")))) for c in chunks]
        asr, sent = deepinfra.stitch(per), sum(c.end_ms - c.start_ms for c in chunks)
    else:
        asr, sent = deepinfra.transcribe(wav, chunks, key, out, mid, model=a.model, language=a.language)
    if not asr:
        sys.exit("ASR returned no segments")
    tick("asr")

    from .embeddings import EcapaEmbedder
    emb = EcapaEmbedder()
    names, mcent = member_centroids(emb, sample_map)
    tick("member_embeddings")

    spans = [(s.start_ms, s.end_ms) for s in asr]
    wins = diarize.make_windows(spans)
    wemb = emb.embed([audio.slice_ms(wav, b, c) for _, b, c in wins])
    tick("meeting_embeddings")
    if all(s.speaker is not None for s in asr):  # API gave speaker labels: use them
        uniq = sorted({s.speaker for s in asr})
        labels = np.array([uniq.index(asr[i].speaker) for i, _, _ in wins])
        method = "api_speaker_labels"
    else:
        labels = diarize.cluster_embeddings(wemb, a.cluster_threshold, a.num_speakers)
        method = "ecapa_window_clustering"
    turns = diarize.windows_to_turns(wins, labels, spans)
    tick("diarize")

    k = int(labels.max()) + 1
    ccent = np.stack([labeling.centroid(wemb[labels == c]) for c in range(k)])
    sim = labeling.similarity_matrix(ccent, mcent)
    assignments = labeling.assign(sim, names, a.threshold)
    cname = {x.cluster: x.member for x in assignments}
    merged = merge.merge(asr, turns)
    doc, ids = transcript.build(merged, cname, meeting_id=mid, meeting_date=a.meeting_date,
                                file_name=src.name, duration_ms=dur)
    transcript.validate(doc)  # fails loudly
    tick("label_merge_validate")

    (out / f"{mid}.transcript.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    notes = [{"segment_id": f"seg_{n:04d}", "start_ms": m.start_ms, "end_ms": m.end_ms, **m.overlap_note}
             for n, m in enumerate(merged, 1) if m.overlap_note]
    params = {"diarization": method, "threshold": a.threshold, "cluster_threshold": a.cluster_threshold,
              "num_speakers": a.num_speakers, "chunks": len(chunks), "chunk_s": a.chunk_s, "overlap_s": a.overlap_s,
              "model": a.model, "n_clusters": k}
    rep = report.build(doc, sim, names, ids, assignments, T, sent, price, notes, params)
    (out / f"{mid}.report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / f"{mid}.report.md").write_text(report.to_markdown(rep), encoding="utf-8")
    print(f"OK: {out / (mid + '.transcript.json')}  ({len(doc['segments'])} segments, {k} speakers, method={method})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
