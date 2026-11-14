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
    ap.add_argument("--cluster-threshold", type=float, default=0.8,
                    help="max cosine distance inside one cluster (only without --num-speakers; centering makes distances larger)")
    ap.add_argument("--num-speakers", type=int, default=None,
                    help="max number of speakers (over-cluster, drop tiny clusters, merge down to this; recommended)")
    ap.add_argument("--mode", choices=["cluster", "window"], default="cluster",
                    help="cluster: diarize anonymously, then name clusters (Hungarian). "
                         "window: score each window against the member profiles, cluster only the leftovers")
    ap.add_argument("--no-center", action="store_true", help="do not subtract the meeting mean embedding before clustering")
    ap.add_argument("--min-cluster-s", type=float, default=15,
                    help="anonymous clusters with less speech than this are merged into the nearest bigger one")
    ap.add_argument("--window-threshold", type=float, default=0.30, help="window mode: min similarity to a member")
    ap.add_argument("--window-margin", type=float, default=0.05, help="window mode: best must beat 2nd best by this")
    ap.add_argument("--api", choices=["native", "openai"], default="native",
                    help="native: /v1/inference/<model> with diarize=true (speaker labels from the API). "
                         "openai: OpenAI-compatible endpoint, no speaker labels -> ECAPA clustering")
    ap.add_argument("--diarization", choices=["model", "asr", "ecapa"], default="model",
                    help="model (default): dedicated nvidia/Nemotron-3-Diarization call, merged with the ASR words by time. "
                         "asr: speaker labels of the transcription model's diarize=true. ecapa: our own ECAPA clustering")
    ap.add_argument("--text-source", choices=["per-turn", "asr", "diarization"], default="per-turn",
                    help="per-turn (default with --diarization model): cut the audio at the diarization turns and "
                         "transcribe each turn separately (the Transcribe model's own timestamps are unreliable). "
                         "asr: one Transcribe call, matched to speakers by its timestamps. "
                         "diarization: text returned by the diarization model itself (empty for Nemotron-3-Diarization)")
    ap.add_argument("--workers", type=int, default=4, help="parallel requests for --text-source per-turn")
    ap.add_argument("--diar-model", default=None, help="diarization model (default nvidia/Nemotron-3-Diarization)")
    ap.add_argument("--no-api-diarize", action="store_true", help="do not use API speaker labels (request without diarize=true, and ignore them in --reuse-raw files): ECAPA clustering")
    ap.add_argument("--chunk-level", default="segment", help="native API chunk_level (segment or word)")
    ap.add_argument("--link-threshold", type=float, default=0.3,
                    help="several requests: min similarity (centered ECAPA) to link API speakers across chunks")
    ap.add_argument("--chunk-s", type=float, default=1500,
                    help="max audio per request in seconds (default 25 min: a 13-20 min meeting is one request, so API "
                         "speaker ids stay consistent; lower it if the API rejects the size)")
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

    if a.no_api_diarize:
        a.diarization = "ecapa"
    diar_turns, dresp = None, None
    if a.diarization == "model" and a.mode == "cluster":
        diar_raw = out / f"{mid}.raw.diarization.json"
        if a.reuse_raw and diar_raw.exists():
            dresp = json.loads(diar_raw.read_text(encoding="utf-8"))
        else:
            if not key:
                sys.exit("DEEPINFRA_API_KEY is needed for the diarization call (no saved raw.diarization.json)")
            dresp = deepinfra.diarize_audio(wav, key, a.diar_model or deepinfra.DIAR_MODEL)
            diar_raw.write_text(json.dumps(dresp, ensure_ascii=False, indent=2), encoding="utf-8")
        diar_turns = deepinfra.parse_diarization(dresp)
        if not diar_turns:
            sys.exit("diarization returned no turns")
        tick("diarization_api")

    if a.text_source == "per-turn" and not diar_turns:
        a.text_source = "asr"  # needs the diarization model's turns
    clips: list[dict] = []
    if a.text_source == "per-turn":
        clips = diarize.turn_clips(diar_turns, dur)
        turns_raw = out / f"{mid}.raw.turns.json"
        saved = json.loads(turns_raw.read_text(encoding="utf-8")) if (a.reuse_raw and turns_raw.exists()) else None
        if saved and [(c["start_ms"], c["end_ms"]) for c in saved] == [(c["start_ms"], c["end_ms"]) for c in clips]:
            resps = [c["response"] for c in saved]
        else:
            if not key:
                sys.exit("DEEPINFRA_API_KEY is needed to transcribe the turns (no matching raw.turns.json)")
            resps = deepinfra.transcribe_clips(wav, clips, key, workers=a.workers, model=a.model,
                                               language=a.language, chunk_level=a.chunk_level)
            turns_raw.write_text(json.dumps([{**c, "response": r} for c, r in zip(clips, resps)], ensure_ascii=False,
                                            indent=1), encoding="utf-8")
        asr = [deepinfra.AsrSegment(c["start_ms"], c["end_ms"], deepinfra.response_text(r), c["speaker"])
               for c, r in zip(clips, resps)]
        asr = [x for x in asr if x.text]
        words: list = []
        chunks = audio.plan_chunks(dur, dur / 1000 + 1, 0)
        sent = sum(c["audio_end_ms"] - c["audio_start_ms"] for c in clips)
        if not asr:
            sys.exit("no text in any turn")
    elif a.text_source == "asr":
        meta_path = out / f"{mid}.raw.meta.json"
        if a.reuse_raw and meta_path.exists():  # use the chunk plan of the run that produced the raw files
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            a.chunk_s, a.overlap_s = meta["chunk_s"], meta["overlap_s"]
        chunks = audio.plan_chunks(dur, a.chunk_s, a.overlap_s)
        if a.reuse_raw:
            n_raw = len(list(out.glob(f"{mid}.raw.chunk*.json")))
            if n_raw != len(chunks):
                sys.exit(f"--reuse-raw: found {n_raw} raw files but the chunk plan has {len(chunks)} chunks; "
                         f"pass the --chunk-s used for that run (older runs used 600)")
            per = [(c, deepinfra.parse_response(json.loads((out / f"{mid}.raw.chunk{c.index:02d}.json").read_text(encoding="utf-8")))) for c in chunks]
            asr, sent = deepinfra.stitch(per), sum(c.end_ms - c.start_ms for c in chunks)
        else:
            for old in out.glob(f"{mid}.raw.chunk*.json"):  # do not mix raw files of an earlier run
                old.unlink()
            asr, sent = deepinfra.transcribe(wav, chunks, key, out, mid, model=a.model, language=a.language, api=a.api,
                                             diarize=a.diarization == "asr", chunk_level=a.chunk_level)
            meta_path.write_text(json.dumps({"chunk_s": a.chunk_s, "overlap_s": a.overlap_s, "api": a.api,
                                             "diarize": a.diarization == "asr", "model": a.model}, indent=2), encoding="utf-8")
        if not asr:
            sys.exit("ASR returned no segments")
        if a.diarization != "asr":  # ignore ASR speaker labels (also those in reused raw files)
            for seg in asr:
                seg.speaker = None
        raw_files = sorted(out.glob(f"{mid}.raw.chunk*.json"))
        words = deepinfra.stitch_words([(c, deepinfra.parse_words(json.loads(f.read_text(encoding="utf-8"))))
                                        for c, f in zip(chunks, raw_files)])
    else:  # text + words straight from the diarization model's response (same clock as its speaker turns)
        if dresp is None:
            sys.exit("--text-source diarization needs --diarization model")
        chunks = audio.plan_chunks(dur, dur / 1000 + 1, 0)  # one request (the diarization call)
        if not dresp.get("segments") and not dresp.get("words"):
            sys.exit("--text-source diarization: this diarization response contains no text (segments/words are empty); "
                     "use the default --text-source asr")
        asr, sent = deepinfra.parse_response(dresp), dur
        for seg in asr:
            seg.speaker = None
        words = deepinfra.parse_words(dresp)
        if not asr:
            sys.exit("the diarization response has no text segments")
    # always chronological, whatever order the API used (the diarization response groups text by speaker)
    asr = sorted(asr, key=lambda x: (x.start_ms, x.end_ms))
    words = sorted(words, key=lambda x: (x.start_ms, x.end_ms))
    tick("asr")


    from .embeddings import EcapaEmbedder
    emb = EcapaEmbedder()
    names, mcent = member_centroids(emb, sample_map)
    tick("member_embeddings")

    # embedding windows: inside the diarization turns (model mode) or inside the ASR segments (others)
    spans = [(t0_, t1_) for t0_, t1_, _ in diar_turns] if diar_turns else [(s.start_ms, s.end_ms) for s in asr]
    wins = diarize.make_windows(spans)
    wemb = emb.embed([audio.slice_ms(wav, b, c) for _, b, c in wins])
    tick("meeting_embeddings")
    hop_ms = 1000
    min_windows = max(1, int(np.ceil(a.min_cluster_s * 1000 / hop_ms)))
    cemb = wemb if a.no_center else diarize.center(wemb)
    merges: list[dict] = []
    preset: dict[int, labeling.Assignment] = {}  # window mode: clusters already named from the windows
    if diar_turns:  # dedicated diarization model: each window takes the label of its turn
        uniq = list(dict.fromkeys(spk for _, _, spk in diar_turns))
        labels = np.array([uniq.index(diar_turns[i][2]) for i, _, _ in wins])
        method = "diarization_model:" + (a.diar_model or deepinfra.DIAR_MODEL)
    elif a.mode == "cluster" and a.diarization == "asr" and all(s.speaker is not None for s in asr):
        win_lab = [asr[i].speaker for i, _, _ in wins]
        if len(chunks) > 1:
            labels = diarize.link_chunk_speakers(win_lab, cemb, a.link_threshold)
            method = "api_speaker_labels+ecapa_chunk_linking"
        else:
            uniq = sorted(set(win_lab))
            labels = np.array([uniq.index(x) for x in win_lab])
            method = "api_speaker_labels"
    elif a.mode == "cluster":
        if a.num_speakers:
            labels, merges = diarize.cluster_to_k(cemb, a.num_speakers, min_windows)
        else:
            labels = diarize.cluster_embeddings(cemb, a.cluster_threshold)
            labels, merges = diarize.merge_small_clusters(cemb, labels, min_windows)
        method = "ecapa_window_clustering" + ("" if a.no_center else "+centered")
    else:
        wa = labeling.assign_windows(wemb, mcent, a.window_threshold, a.window_margin)
        labels = wa.labels.copy()
        left = labels < 0
        if left.sum() >= 2:
            anon = diarize.cluster_embeddings(cemb[left], a.cluster_threshold)
            labels[left] = len(names) + anon
        elif left.any():
            labels[left] = len(names)
        member_labels = set(range(len(names))) & set(labels.tolist())
        labels, merges = diarize.merge_small_clusters(cemb, labels, min_windows, keep=member_labels)
        for c in set(labels.tolist()):
            sel = labels == c
            if c < len(names):
                preset[c] = labeling.Assignment(c, names[c], round(float(wa.best_sim[sel].mean()), 3), "window_match")
            else:
                preset[c] = labeling.Assignment(c, None, round(float(wa.best_sim[sel].mean()), 3), "unmatched_windows")
        method = "window_profiles+leftover_clustering"
    # contiguous ids 0..k-1 in order of first appearance
    remap: dict[int, int] = {}
    for x in labels.tolist():
        remap.setdefault(x, len(remap))
    labels = np.array([remap[x] for x in labels.tolist()], dtype=int)
    if diar_turns:
        turns = [diarize.Turn(t0_, t1_, remap[uniq.index(spk)]) for t0_, t1_, spk in diar_turns
                 if uniq.index(spk) in remap]
    else:
        turns = diarize.windows_to_turns(wins, labels, spans)
    tick("diarize")

    k = int(labels.max()) + 1
    ccent = np.stack([labeling.centroid(wemb[labels == c]) for c in range(k)])
    sim = labeling.similarity_matrix(ccent, mcent)
    if preset:
        assignments = [labeling.Assignment(remap[old], x.member, x.similarity, x.reason) for old, x in preset.items()]
        assignments.sort(key=lambda x: x.cluster)
    else:
        assignments = labeling.assign(sim, names, a.threshold)
    cname = {x.cluster: x.member for x in assignments}
    if a.text_source == "per-turn":  # each segment already belongs to one diarization speaker
        lab = {spk: remap[uniq.index(spk)] for spk in uniq if uniq.index(spk) in remap}
        merged = [merge.Merged(x.start_ms, x.end_ms, x.text, lab[x.speaker]) for x in asr if x.speaker in lab]
        merge_level = "per_turn_asr"
    elif words and a.diarization != "asr":  # split ASR text at speaker changes using word timestamps
        merged = merge.merge_words(words, turns, segments=asr)
        merge_level = "word"
    else:
        merged = merge.merge(asr, turns)
        merge_level = "segment"
    merged.sort(key=lambda m: (m.start_ms, m.end_ms))
    doc, ids = transcript.build(merged, cname, meeting_id=mid, meeting_date=a.meeting_date,
                                file_name=src.name, duration_ms=dur)
    transcript.validate(doc)  # fails loudly
    tick("label_merge_validate")

    (out / f"{mid}.transcript.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    notes = [{"segment_id": f"seg_{n:04d}", "start_ms": m.start_ms, "end_ms": m.end_ms, **m.overlap_note}
             for n, m in enumerate(merged, 1) if m.overlap_note]
    params = {"diarization": method, "threshold": a.threshold, "cluster_threshold": a.cluster_threshold,
              "num_speakers": a.num_speakers, "chunks": len(chunks), "chunk_s": a.chunk_s, "overlap_s": a.overlap_s,
              "model": a.model, "api": a.api, "merge_level": merge_level, "text_source": a.text_source, "n_clips": len(clips), "n_words": len(words), "api_diarize": not a.no_api_diarize, "n_clusters": k, "mode": a.mode, "centered": not a.no_center,
              "min_cluster_s": a.min_cluster_s, "window_threshold": a.window_threshold, "window_margin": a.window_margin,
              "n_windows": len(wins), "small_cluster_merges": merges}
    rep = report.build(doc, sim, names, ids, assignments, T, sent, price, notes, params)
    (out / f"{mid}.report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / f"{mid}.report.md").write_text(report.to_markdown(rep), encoding="utf-8")
    print(f"OK: {out / (mid + '.transcript.json')}  ({len(doc['segments'])} segments, {k} speakers, method={method})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
