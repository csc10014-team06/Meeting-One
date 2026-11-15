"""Speech step CLI (test harness).  Usage (from the meetingone/ folder):
  python -m ai.speech.run_test --audio meeting.wav --out ai/speech/out/run1 [--samples voice_samples]

Pipeline: diarization model on the whole meeting -> cut the audio at each speaker turn -> transcribe each turn
-> (optional) name each diarized speaker from the members' voice samples -> schema-validated transcript.
The work is done by ai.speech.pipeline.transcribe (also used by ai.pipeline for the backend).
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
from pathlib import Path

from ..config import load_env
from ..errors import PipelineError
from . import deepinfra, report
from .pipeline import transcribe


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--audio", required=True, help="meeting recording (wav/mp3/m4a/webm), read-only")
    ap.add_argument("--samples", default=None, help="voice samples dir: <member>/*.wav or <member>_NN.wav (optional)")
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
    price = a.price_per_min if a.price_per_min is not None else (
        float(os.environ["DEEPINFRA_PRICE_PER_MIN"]) if os.environ.get("DEEPINFRA_PRICE_PER_MIN") else None)
    out = Path(a.out)
    mid = a.meeting_id or Path(a.audio).stem
    try:
        doc, rep = transcribe(a.audio, meeting_id=mid, meeting_date=a.meeting_date, workdir=out,
                              api_key=os.environ.get("DEEPINFRA_API_KEY", ""), voice_samples=a.samples,
                              threshold=a.threshold, asr_model=a.model, diar_model=a.diar_model, language=a.language,
                              workers=a.workers, reuse_raw=a.reuse_raw, price_per_min=price,
                              progress=lambda st, f, msg: print(f"[{st} {f:4.0%}] {msg}", file=sys.stderr))
    except PipelineError as e:
        sys.exit(f"FAILED {e}")
    (out / f"{mid}.transcript.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / f"{mid}.report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / f"{mid}.report.md").write_text(report.to_markdown(rep), encoding="utf-8")
    print(f"OK: {out / (mid + '.transcript.json')}  ({len(doc['segments'])} segments, {rep['params']['n_speakers']} speakers)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
