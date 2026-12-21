"""MeetingOne AI pipeline: the ONE module the backend imports.

    from ai.pipeline import Config, process_meeting, PipelineError

    cfg = Config.from_env()                          # reads meetingone/.env
    result = process_meeting("upload.m4a", meeting_id="mtg_42", meeting_date="2026-11-09", config=cfg,
                             on_progress=lambda ev: save_status(ev.status, ev.progress, ev.message))
    result.transcript   # dict, docs/schemas/transcript.schema.json (format 1.0.0)
    result.tasks        # dict, docs/schemas/tasks.schema.json (format 2.0.0, incl. "summary")

All functions are blocking (minutes for a 15-20 min meeting): call them from a background worker/thread, never in
the request handler. Errors are PipelineError with `.code` from the API contract (`e.to_dict()` is the error body).
Progress events carry `status` (API contract values) and an overall `progress` 0..100 that never goes down.
See docs/ai-pipeline.md.
"""
from __future__ import annotations

import datetime
import json
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .config import Config
from .errors import (ASR_FAILED, DIARIZATION_FAILED, FILE_TOO_LARGE, INTERNAL_ERROR, INVALID_REQUEST, LLM_FAILED,
                     UNSUPPORTED_MEDIA_TYPE, PipelineError)
from .llm.pipeline import extract_tasks as _extract
from .speech import pipeline as _speech
from .speech.transcript import validate as _validate_transcript

__all__ = ["Config", "PipelineError", "ProgressEvent", "TranscriptResult", "TasksResult", "MeetingResult",
           "check_audio_file", "transcribe_meeting", "match_speakers", "extract_tasks", "process_meeting", "rename_speaker",
           "validate_transcript", "validate_tasks", "ALLOWED_AUDIO_EXTENSIONS",
           "INVALID_REQUEST", "UNSUPPORTED_MEDIA_TYPE", "FILE_TOO_LARGE", "DIARIZATION_FAILED", "ASR_FAILED",
           "LLM_FAILED", "INTERNAL_ERROR"]

ALLOWED_AUDIO_EXTENSIONS = (".wav", ".mp3", ".m4a", ".webm")

# fine-grained stage -> API contract status
_STATUS = {"converting": "diarizing", "diarizing": "diarizing", "transcribing": "transcribing",
           "naming_speakers": "transcribing", "summarizing": "summarizing", "done": "done"}
# overall progress range of each stage, per entry point (summarizing is one long LLM call: no finer progress)
_RANGES_FULL = {"converting": (0, 3), "diarizing": (3, 20), "transcribing": (20, 70), "naming_speakers": (70, 75),
                "summarizing": (75, 99)}
_RANGES_TRANSCRIBE = {"converting": (0, 4), "diarizing": (4, 27), "transcribing": (27, 93), "naming_speakers": (93, 99)}
_RANGES_EXTRACT = {"summarizing": (0, 99)}


@dataclass
class ProgressEvent:
    stage: str      # converting | diarizing | transcribing | naming_speakers | summarizing | done
    status: str     # API contract status: diarizing | transcribing | summarizing | done
    progress: int   # overall 0..100, never decreases
    stage_progress: int | None  # 0..100 inside the stage, if known
    message: str


@dataclass
class TranscriptResult:
    transcript: dict  # transcript.schema.json
    report: dict      # speakers, naming, talk time, timings, audio sent, estimated cost (for logs / debugging)


@dataclass
class TasksResult:
    tasks: dict       # tasks.schema.json (format 2.0.0) incl. "summary"
    info: dict        # model, issues (repairs/rejections of the model output), token usage, seconds


@dataclass
class MeetingResult:
    transcript: dict
    tasks: dict
    transcript_report: dict = field(default_factory=dict)
    tasks_info: dict = field(default_factory=dict)


ProgressCallback = Callable[[ProgressEvent], None]


class _Progress:
    """Maps stage-local progress to one overall, monotonic 0..100 and swallows errors of the callback."""

    def __init__(self, cb: ProgressCallback | None, ranges: dict[str, tuple[int, int]]):
        self.cb, self.ranges, self.last = cb, ranges, 0

    def __call__(self, stage: str, fraction: float, message: str) -> None:
        fraction = max(0.0, min(1.0, fraction))
        if stage == "done":
            p, sp = 100, 100
        else:
            lo, hi = self.ranges[stage]
            p, sp = int(lo + (hi - lo) * fraction), int(fraction * 100)
        self.last = max(self.last, p)
        if self.cb:
            try:
                self.cb(ProgressEvent(stage, _STATUS[stage], self.last, sp, message))
            except Exception:  # a broken progress callback must not kill the pipeline
                pass


def check_audio_file(path: str | Path, max_upload_mb: int = 200) -> Path:
    """Validate an uploaded file before queueing it. Raises PipelineError (invalid_request / unsupported_media_type /
    file_too_large). Content is checked later by ffmpeg (corrupt file -> invalid_request)."""
    p = Path(path)
    if not p.is_file():
        raise PipelineError(INVALID_REQUEST, f"audio file not found: {p.name}")
    if p.suffix.lower() not in ALLOWED_AUDIO_EXTENSIONS:
        raise PipelineError(UNSUPPORTED_MEDIA_TYPE, f"{p.suffix or 'no extension'} is not supported",
                            {"allowed": list(ALLOWED_AUDIO_EXTENSIONS)})
    size_mb = p.stat().st_size / (1024 * 1024)
    if size_mb > max_upload_mb:
        raise PipelineError(FILE_TOO_LARGE, f"{size_mb:.0f} MB > {max_upload_mb} MB", {"max_mb": max_upload_mb})
    if p.stat().st_size == 0:
        raise PipelineError(INVALID_REQUEST, "audio file is empty")
    return p


def _date(meeting_date: str | None) -> str:
    d = meeting_date or datetime.date.today().isoformat()
    try:
        datetime.date.fromisoformat(d)
    except ValueError as e:
        raise PipelineError(INVALID_REQUEST, f"meeting_date must be YYYY-MM-DD, got {d!r}") from e
    return d


def _meeting_id(meeting_id: str) -> str:
    import re
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", meeting_id or ""):
        raise PipelineError(INVALID_REQUEST, "meeting_id may only contain letters, digits, '_', '.', '-'")
    return meeting_id


def transcribe_meeting(audio_path: str | Path, *, meeting_id: str, meeting_date: str | None = None,
                       config: Config | None = None, voice_samples: str | Path | None = None,
                       workdir: str | Path | None = None, reuse_raw: bool = False,
                       on_progress: ProgressCallback | None = None, _progress: _Progress | None = None,
                       participants: list[dict] | None = None) -> TranscriptResult:
    """Audio -> transcript (who said what, when). participants ([{display_name, aliases, sample_paths}], the
    meeting's accounts) name the speakers from their voice samples; voice_samples (a folder, CLI/test feature) does
    the same without accounts. Without either, every display_name is null and the reviewer names them.
    workdir keeps the working WAV and raw API responses (default: a temporary folder deleted afterwards)."""
    cfg = config or Config.from_env()
    path = check_audio_file(audio_path, cfg.max_upload_mb)
    prog = _progress or _Progress(on_progress, _RANGES_TRANSCRIBE)
    kw = dict(meeting_id=_meeting_id(meeting_id), meeting_date=_date(meeting_date), api_key=cfg.deepinfra_api_key,
              voice_samples=voice_samples, threshold=cfg.speaker_threshold, asr_model=cfg.asr_model,
              diar_model=cfg.diar_model, language=cfg.asr_language, workers=cfg.asr_workers, reuse_raw=reuse_raw,
              price_per_min=cfg.asr_price_per_min, progress=prog, participants=participants)
    if workdir:
        doc, rep = _speech.transcribe(path, workdir=workdir, **kw)
    else:
        with tempfile.TemporaryDirectory(prefix="meetingone_") as tmp:  # no copy of the audio left behind
            doc, rep = _speech.transcribe(path, workdir=tmp, **kw)
    if _progress is None:
        prog("done", 1.0, "transcript ready")
    return TranscriptResult(doc, rep)


def match_speakers(audio_path: str | Path, segments: list[dict], participants: list[dict],
                   config: Config | None = None) -> list[dict]:
    """Names the speakers of an existing transcript from the participants' voice samples, without calling any API
    (ECAPA + Hungarian on the local audio). segments: [{speaker_id, start_ms, end_ms}]; participants as in
    transcribe_meeting. -> [{speaker_id, assigned_to (display_name or None), similarity, reason}], one per speaker.
    reason: assigned | below_threshold | no_member_left | no_voice_samples. Needs the [voice] extra."""
    from .speech import audio as _audio
    from .speech import members as _members
    cfg = config or Config.from_env()
    labels = list(dict.fromkeys(s["speaker_id"] for s in segments))
    try:
        sample_map = _members.samples_from_participants(participants)
    except (OSError, ValueError) as e:
        raise PipelineError(INVALID_REQUEST, f"voice samples: {e}") from e
    if not sample_map:
        return [{"speaker_id": x, "assigned_to": None, "similarity": None, "reason": "no_voice_samples"} for x in labels]
    try:
        import speechbrain  # noqa: F401  (the [voice] extra)
    except ImportError as e:
        raise PipelineError(INTERNAL_ERROR, "voice matching needs the [voice] extra (pip install -e \".[voice]\")") from e
    turns = [(int(s["start_ms"]), int(s["end_ms"]), s["speaker_id"]) for s in segments if s["end_ms"] > s["start_ms"]]
    with tempfile.TemporaryDirectory(prefix="meetingone_") as tmp:
        try:
            wav = _audio.read_wav(_audio.to_working_wav(Path(audio_path), tmp))
        except Exception as e:
            raise PipelineError(INVALID_REQUEST, f"cannot read audio: {str(e)[:200]}") from e
    found, names, sim, assignments = _speech.name_speakers(wav, turns, sample_map, cfg.speaker_threshold)
    out = {x: {"speaker_id": x, "assigned_to": None, "similarity": None, "reason": "no_turns"} for x in labels}
    for a in assignments:
        out[found[a.cluster]] = {"speaker_id": found[a.cluster], "assigned_to": a.member,
                                 "similarity": None if a.similarity is None else round(a.similarity, 3),
                                 "reason": a.reason}
    return list(out.values())


def extract_tasks(transcript: dict, *, meeting_date: str | None = None, config: Config | None = None,
                  workdir: str | Path | None = None, reuse_raw: bool = False,
                  on_progress: ProgressCallback | None = None, _progress: _Progress | None = None,
                  participants: list[dict] | None = None) -> TasksResult:
    """Transcript -> meeting summary + task list (drafts for human review). meeting_date (YYYY-MM-DD) overrides the
    transcript's; relative deadlines ("thứ Năm", "mai") are resolved from it. participants replace the hard-coded
    team list (display_name + aliases); None keeps the team roster."""
    cfg = config or Config.from_env()
    prog = _progress or _Progress(on_progress, _RANGES_EXTRACT)
    prog("summarizing", 0.0, f"summary + tasks with {cfg.llm_model}")
    doc, info = _extract(transcript, api_key=cfg.llm_api_key, key_for=cfg.llm_key_for, model=cfg.llm_model,
                         fallback_models=cfg.llm_fallback_models, meeting_date=_date(meeting_date) if meeting_date else None,
                         thinking=cfg.llm_thinking, timeout=cfg.llm_timeout, retries=cfg.llm_retries,
                         workdir=workdir, reuse_raw=reuse_raw, participants=participants)
    if _progress is None:
        prog("done", 1.0, f"{len(doc['tasks'])} tasks")
    return TasksResult(doc, info)


def process_meeting(audio_path: str | Path, *, meeting_id: str, meeting_date: str | None = None,
                    config: Config | None = None, voice_samples: str | Path | None = None,
                    workdir: str | Path | None = None, reuse_raw: bool = False,
                    on_progress: ProgressCallback | None = None,
                    participants: list[dict] | None = None) -> MeetingResult:
    """Audio -> transcript + summary + tasks. The whole flow behind POST /meetings."""
    cfg = config or Config.from_env()
    prog = _Progress(on_progress, _RANGES_FULL)
    tr = transcribe_meeting(audio_path, meeting_id=meeting_id, meeting_date=meeting_date, config=cfg,
                            voice_samples=voice_samples, workdir=workdir, reuse_raw=reuse_raw, _progress=prog,
                            participants=participants)
    tk = extract_tasks(tr.transcript, config=cfg, workdir=workdir, reuse_raw=reuse_raw, _progress=prog,
                       participants=participants)
    prog("done", 1.0, f"{len(tr.transcript['segments'])} segments, {len(tk.tasks['tasks'])} tasks")
    return MeetingResult(tr.transcript, tk.tasks, tr.report, tk.info)


def rename_speaker(transcript: dict, tasks: dict | None, speaker_id: str, display_name: str | None) -> None:
    """PUT /meetings/{id}/speakers/{speaker_id}: set the display_name of one speaker IN PLACE in the transcript and in
    every task assigned to that speaker_id. speaker_id never changes. display_name None clears the name."""
    sp = next((s for s in transcript["speakers"] if s["speaker_id"] == speaker_id), None)
    if sp is None:
        raise PipelineError(INVALID_REQUEST, f"unknown speaker_id {speaker_id!r}")
    sp["display_name"] = display_name
    for t in (tasks or {}).get("tasks", []):
        if t["assignee"]["speaker_id"] == speaker_id:
            t["assignee"]["display_name"] = display_name


def validate_transcript(doc: dict) -> None:
    """Raises if the transcript does not follow transcript.schema.json (+ declared speakers, time order)."""
    _validate_transcript(doc)


def validate_tasks(doc: dict, transcript: dict | None = None) -> None:
    """Raises if the tasks do not follow tasks.schema.json; with the transcript, also checks every evidence quote."""
    from .llm import extract
    import jsonschema
    if transcript is not None:
        extract.validate(doc, transcript)
    else:
        jsonschema.validate(doc, json.loads(extract.SCHEMA_PATH.read_text(encoding="utf-8")))


def _cli(argv=None) -> int:
    import argparse
    import sys

    ap = argparse.ArgumentParser(description="Audio -> transcript + summary + tasks (whole MeetingOne AI pipeline).")
    ap.add_argument("--audio", required=True)
    ap.add_argument("--out", required=True, help="output folder (git-ignored: real meeting content)")
    ap.add_argument("--meeting-id", default=None)
    ap.add_argument("--meeting-date", default=None, help="YYYY-MM-DD the meeting took place (default today)")
    ap.add_argument("--samples", default=None, help="voice samples folder (optional test feature)")
    ap.add_argument("--reuse-raw", action="store_true", help="re-use raw API responses saved in --out")
    a = ap.parse_args(argv)
    out = Path(a.out)
    mid = a.meeting_id or Path(a.audio).stem
    try:
        r = process_meeting(a.audio, meeting_id=mid, meeting_date=a.meeting_date, voice_samples=a.samples,
                            workdir=out, reuse_raw=a.reuse_raw,
                            on_progress=lambda e: print(f"[{e.progress:3d}% {e.status:<12}] {e.message}", file=sys.stderr))
    except PipelineError as e:
        print(json.dumps({"error": e.to_dict()}, ensure_ascii=False, indent=1), file=sys.stderr)
        return 1
    (out / f"{mid}.transcript.json").write_text(json.dumps(r.transcript, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / f"{mid}.tasks.json").write_text(json.dumps(r.tasks, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"OK: {out}/{mid}.transcript.json + {mid}.tasks.json ({len(r.transcript['segments'])} segments, "
          f"{len(r.tasks['tasks'])} tasks)")
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())
