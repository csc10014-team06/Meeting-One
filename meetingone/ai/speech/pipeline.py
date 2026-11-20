"""Speech step as a library call: audio -> transcript JSON (format 1.0.0).

diarization model (whole meeting) -> transcribe each speaker turn -> optional naming from voice samples.
No prints, no sys.exit: errors are PipelineError (codes of the API contract), progress goes to a callback.
"""
from __future__ import annotations

import json
import tempfile
import time
from pathlib import Path
from typing import Callable

import numpy as np

from ..errors import ASR_FAILED, DIARIZATION_FAILED, INTERNAL_ERROR, INVALID_REQUEST, PipelineError
from . import audio, deepinfra, diarize, labeling, members, report, transcript

Progress = Callable[[str, float, str], None]  # (stage, fraction 0..1 inside the stage, message)


def _noop(stage: str, fraction: float, message: str) -> None:
    pass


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


_EMBEDDER = None


def embedder():
    """The ECAPA model, loaded once per process (a few seconds; torch/speechbrain only needed here)."""
    global _EMBEDDER
    if _EMBEDDER is None:
        from .embeddings import EcapaEmbedder
        _EMBEDDER = EcapaEmbedder()
    return _EMBEDDER


def name_speakers(wav: np.ndarray, turns: list[tuple[int, int, str]], sample_map: dict[str, list[Path]],
                  threshold: float = 0.35, emb=None):
    """ECAPA centroid per diarized speaker (2 s windows inside its turns) vs per member (voice samples), Hungarian 1:1,
    below threshold -> unknown (P02). turns = [(start_ms, end_ms, label)]. -> (labels, member names, sim, assignments)."""
    emb = emb or embedder()
    labels = list(dict.fromkeys(spk for _, _, spk in turns))
    names, mcent = member_centroids(emb, sample_map)
    wins = diarize.make_windows(turns)
    wemb = emb.embed([audio.slice_ms(wav, b, c) for _, b, c in wins])
    wlab = np.array([labels.index(spk) for spk, _, _ in wins])
    ccent = np.stack([labeling.centroid(wemb[wlab == i]) for i in range(len(labels))])
    sim = labeling.similarity_matrix(ccent, mcent)
    return labels, names, sim, labeling.assign(sim, names, threshold)


def transcribe(audio_path: str | Path, *, meeting_id: str, meeting_date: str, workdir: str | Path, api_key: str,
               voice_samples: str | Path | None = None, threshold: float = 0.35,
               asr_model: str = deepinfra.MODEL, diar_model: str = deepinfra.DIAR_MODEL, language: str = "vi",
               workers: int = 4, reuse_raw: bool = False, price_per_min: float | None = None,
               progress: Progress = _noop, participants: list[dict] | None = None) -> tuple[dict, dict]:
    """-> (transcript document, report dict). workdir receives the working WAV and raw API responses (reuse_raw=True
    re-uses them). Without voice_samples every speaker has display_name null (the reviewer names them).
    participants ([{display_name, aliases, sample_paths}], from the backend) replace the voice_samples folder; when
    the [voice] extra (torch, speechbrain) is not installed, naming is skipped and the host names every speaker."""
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    src = Path(audio_path)
    T: dict[str, float] = {}
    t0 = time.time()

    def tick(name):
        nonlocal t0
        T[name] = time.time() - t0
        t0 = time.time()

    def need_key(what):
        if not api_key:
            raise PipelineError(INTERNAL_ERROR, f"DEEPINFRA_API_KEY is not set (needed for {what})")

    try:
        if participants is not None:
            sample_map = members.samples_from_participants(participants)
        else:
            sample_map = members.collect_samples(voice_samples) if voice_samples else {}
    except (OSError, ValueError) as e:
        raise PipelineError(INVALID_REQUEST, f"voice samples: {e}") from e
    naming_skipped = None
    if sample_map and participants is not None:
        try:
            import speechbrain  # noqa: F401  (the [voice] extra)
        except ImportError:
            sample_map, naming_skipped = {}, "voice extra not installed"

    progress("converting", 0.0, "converting audio to 16 kHz mono")
    try:
        wav = audio.read_wav(audio.to_working_wav(src, workdir))
    except Exception as e:  # ffmpeg failed: not an audio file or corrupt
        raise PipelineError(INVALID_REQUEST, f"cannot read audio {src.name}: {e}") from e
    dur = int(len(wav) / audio.SR * 1000)
    if dur == 0:
        raise PipelineError(INVALID_REQUEST, "audio is empty")
    tick("convert_audio")

    # 1. diarization: who speaks when (one request for the whole meeting)
    progress("diarizing", 0.0, f"diarization of {dur / 1000:.0f} s of audio")
    diar_raw = workdir / f"{meeting_id}.raw.diarization.json"
    try:
        if reuse_raw and diar_raw.exists():
            dresp = json.loads(diar_raw.read_text(encoding="utf-8"))
        else:
            need_key("diarization")
            dresp = deepinfra.diarize_audio(wav, api_key, diar_model)
            diar_raw.write_text(json.dumps(dresp, ensure_ascii=False, indent=2), encoding="utf-8")
        turns = deepinfra.parse_diarization(dresp)
    except PipelineError:
        raise
    except Exception as e:
        raise PipelineError(DIARIZATION_FAILED, str(e)[:500]) from e
    if not turns:
        raise PipelineError(DIARIZATION_FAILED, "diarization returned no speaker turns")
    tick("diarization_api")

    # 2. transcription: one request per speaker turn; times come from the turns
    clips = diarize.turn_clips(turns, dur)
    progress("transcribing", 0.0, f"transcribing {len(clips)} speaker turns")
    turns_raw = workdir / f"{meeting_id}.raw.turns.json"
    saved = json.loads(turns_raw.read_text(encoding="utf-8")) if (reuse_raw and turns_raw.exists()) else None
    try:
        if saved and [(c["start_ms"], c["end_ms"]) for c in saved] == [(c["start_ms"], c["end_ms"]) for c in clips]:
            resps = [c["response"] for c in saved]
        else:
            need_key("transcription")
            resps = deepinfra.transcribe_clips(
                wav, clips, api_key, workers=workers, model=asr_model, language=language,
                on_clip=lambda done, total: progress("transcribing", done / total, f"turn {done}/{total}"))
            turns_raw.write_text(json.dumps([{**c, "response": r} for c, r in zip(clips, resps)], ensure_ascii=False,
                                            indent=1), encoding="utf-8")
    except PipelineError:
        raise
    except Exception as e:
        raise PipelineError(ASR_FAILED, str(e)[:500]) from e
    segments = [transcript.Segment(c["start_ms"], c["end_ms"], deepinfra.response_text(r), c["speaker"])
                for c, r in zip(clips, resps)]
    segments = [s for s in segments if s.text]
    if not segments:
        raise PipelineError(ASR_FAILED, "no text in any speaker turn")
    sent = sum(c["audio_end_ms"] - c["audio_start_ms"] for c in clips)
    tick("transcription_api")

    # 3. optional naming from voice samples (test feature, out of MVP scope): ECAPA + Hungarian, threshold -> null
    labels = list(dict.fromkeys(spk for _, _, spk in turns))
    sim, names, assignments, label_names = None, [], [], {}
    if sample_map:
        progress("naming_speakers", 0.0, f"matching {len(labels)} speakers with {len(sample_map)} voice profiles")
        labels, names, sim, assignments = name_speakers(wav, turns, sample_map, threshold)
        label_names = {labels[x.cluster]: x.member for x in assignments}
        tick("speaker_naming")

    # 4. transcript JSON (schema-validated)
    doc, label_ids = transcript.build(segments, label_names, meeting_id=meeting_id, meeting_date=meeting_date,
                                      file_name=src.name, duration_ms=dur)
    try:
        transcript.validate(doc)
    except Exception as e:
        raise PipelineError(INTERNAL_ERROR, f"transcript failed validation: {e}") from e
    params = {"transcription_model": asr_model, "diarization_model": diar_model, "threshold": threshold,
              "voice_samples": bool(sample_map), "n_turns": len(turns), "n_clips": len(clips),
              "n_speakers": len(labels), "naming_skipped": naming_skipped}
    rep = report.build(doc, sim, names, labels, label_ids, assignments, T, sent, price_per_min, params)
    return doc, rep
