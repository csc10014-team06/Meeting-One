"""Speech pipeline test harness.  Usage (from the meetingone/ folder):
  python -m ai.speech.run_test --audio meeting.wav --samples voice_samples --out ai/speech/out/run1

Pipeline: diarization model on the whole meeting -> cut the audio at each speaker turn -> transcribe each turn
-> name each diarized speaker from the members' voice samples (ECAPA + Hungarian) -> schema-validated transcript.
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

from . import audio, deepinfra, diarize, labeling, members, report, transcript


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
            win = diarize.windows(0, int(len(wav) / audio.SR * 1000), 4000, 2000)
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
    ap.add_argument("--model", default=deepinfra.MODEL, help="transcription model")
    ap.add_argument("--diar-model", default=deepinfra.DIAR_MODEL, help="diarization model")
    ap.add_argument("--workers", type=int, default=4, help="parallel transcription requests (lower on HTTP 429)")
    ap.add_argument("--price-per-min", type=float, default=None,
                    help="USD per audio minute of the transcription model (or env DEEPINFRA_PRICE_PER_MIN)")
    ap.add_argument("--reuse-raw", action="store_true",
                    help="re-use the saved raw API responses in --out instead of calling the API again")
    a = ap.parse_args(argv)

    load_env(Path(".env"))
    key = os.environ.get("DEEPINFRA_API_KEY", "")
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

    def need_key(what):
        if not key:
            sys.exit(f"DEEPINFRA_API_KEY is not set (needed for {what}); put it in .env, never in Git")

    sample_map = members.collect_samples(a.samples)
    wav = audio.read_wav(audio.to_working_wav(src, out))
    dur = int(len(wav) / audio.SR * 1000)
    tick("convert_audio")

    # 1. diarization: who speaks when (one request for the whole meeting)
    diar_raw = out / f"{mid}.raw.diarization.json"
    if a.reuse_raw and diar_raw.exists():
        dresp = json.loads(diar_raw.read_text(encoding="utf-8"))
    else:
        need_key("diarization")
        dresp = deepinfra.diarize_audio(wav, key, a.diar_model)
        diar_raw.write_text(json.dumps(dresp, ensure_ascii=False, indent=2), encoding="utf-8")
    turns = deepinfra.parse_diarization(dresp)
    if not turns:
        sys.exit("diarization returned no turns")
    tick("diarization_api")

    # 2. transcription: one request per speaker turn; times come from the turns
    clips = diarize.turn_clips(turns, dur)
    turns_raw = out / f"{mid}.raw.turns.json"
    saved = json.loads(turns_raw.read_text(encoding="utf-8")) if (a.reuse_raw and turns_raw.exists()) else None
    if saved and [(c["start_ms"], c["end_ms"]) for c in saved] == [(c["start_ms"], c["end_ms"]) for c in clips]:
        resps = [c["response"] for c in saved]
    else:
        need_key("transcription")
        resps = deepinfra.transcribe_clips(wav, clips, key, workers=a.workers, model=a.model, language=a.language)
        turns_raw.write_text(json.dumps([{**c, "response": r} for c, r in zip(clips, resps)], ensure_ascii=False,
                                        indent=1), encoding="utf-8")
    segments = [transcript.Segment(c["start_ms"], c["end_ms"], deepinfra.response_text(r), c["speaker"])
                for c, r in zip(clips, resps)]
    segments = [s for s in segments if s.text]
    if not segments:
        sys.exit("no text in any turn")
    sent = sum(c["audio_end_ms"] - c["audio_start_ms"] for c in clips)
    tick("transcription_api")

    # 3. naming: ECAPA centroid per member (samples) and per diarized speaker (windows inside its turns), Hungarian
    from .embeddings import EcapaEmbedder
    emb = EcapaEmbedder()
    names, mcent = member_centroids(emb, sample_map)
    tick("member_embeddings")
    wins = diarize.make_windows(turns)
    wemb = emb.embed([audio.slice_ms(wav, b, c) for _, b, c in wins])
    labels = list(dict.fromkeys(spk for spk, _, _ in wins))
    wlab = np.array([labels.index(spk) for spk, _, _ in wins])
    ccent = np.stack([labeling.centroid(wemb[wlab == i]) for i in range(len(labels))])
    sim = labeling.similarity_matrix(ccent, mcent)
    assignments = labeling.assign(sim, names, a.threshold)
    label_names = {labels[x.cluster]: x.member for x in assignments}
    tick("speaker_naming")

    # 4. transcript JSON (schema-validated, fails loudly) + report
    doc, label_ids = transcript.build(segments, label_names, meeting_id=mid, meeting_date=a.meeting_date,
                                      file_name=src.name, duration_ms=dur)
    transcript.validate(doc)
    (out / f"{mid}.transcript.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    params = {"transcription_model": a.model, "diarization_model": a.diar_model, "threshold": a.threshold,
              "n_turns": len(turns), "n_clips": len(clips), "n_speakers": len(labels)}
    rep = report.build(doc, sim, names, labels, label_ids, assignments, T, sent, price, params)
    (out / f"{mid}.report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / f"{mid}.report.md").write_text(report.to_markdown(rep), encoding="utf-8")
    print(f"OK: {out / (mid + '.transcript.json')}  ({len(doc['segments'])} segments, {len(labels)} speakers)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
