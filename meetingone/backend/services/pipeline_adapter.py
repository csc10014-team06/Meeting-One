"""The only module that imports ai.pipeline. The fake adapter (PIPELINE=fake, or auto without keys) replays data/samples so the whole app runs
without API keys or cost (labelled fallback for the demo, D07); PIPELINE=real calls DeepInfra + Gemini.

Both adapters have two phases (the host names speakers in between):
    transcribe(audio, ...) -> (transcript 1.0.0, report)      report["speakers"][i] = {speaker_id, similarity, ...}
    extract(transcript, ...) -> (tasks 2.0.0 incl. summary, info)
on_progress(status, progress 0..100 inside the phase, stage_progress, message). Errors: ai.errors.PipelineError."""
from __future__ import annotations

import copy
import json
import time
from pathlib import Path
from typing import Callable, Protocol

from ai.errors import ASR_FAILED, LLM_FAILED, PipelineError

from ..settings import ROOT, Settings

Progress = Callable[[str, int, "int | None", str], None]
SAMPLES = ROOT / "data" / "samples"


class PipelineAdapter(Protocol):
    name: str

    def transcribe(self, audio_path: Path, *, meeting_id: str, meeting_date: str, participants: list[dict],
                   workdir: Path, reuse_raw: bool, on_progress: Progress) -> tuple[dict, dict]: ...

    def extract(self, transcript: dict, *, meeting_date: str, participants: list[dict], workdir: Path,
                reuse_raw: bool, on_progress: Progress) -> tuple[dict, dict]: ...

    def match_speakers(self, audio_path: Path, segments: list[dict], participants: list[dict]) -> list[dict]: ...


class FakeAdapter:
    """Replays data/samples/<sample>.transcript.json + .tasks.json. Segment times are scaled to the real length of
    the upload so evidence playback lands inside the audio. Speakers are 'recognised' in order for the participants
    that recorded a voice sample (like the real voice matching would). Tasks follow the names the host gave."""
    name = "fake"

    def __init__(self, sample: str = "meetingone_demo_001", delay: float = 0.4, fail: str = ""):
        self.sample, self.delay, self.fail = sample, delay, fail

    def _load(self, kind: str) -> dict:
        return json.loads((SAMPLES / f"{self.sample}.{kind}.json").read_text(encoding="utf-8"))

    def _steps(self, on_progress: Progress, steps: list[tuple[str, int, str]]) -> None:
        for status, p, msg in steps:
            on_progress(status, p, None, msg)
            if self.delay:
                time.sleep(self.delay)

    def transcribe(self, audio_path, *, meeting_id, meeting_date, participants, workdir, reuse_raw, on_progress,
                   duration_ms: int | None = None):
        self._steps(on_progress, [("diarizing", 5, "fake: diarization"), ("transcribing", 40, "fake: transcribing"),
                                  ("transcribing", 90, "fake: naming speakers")])
        if self.fail == "speech" and not reuse_raw:
            raise PipelineError(ASR_FAILED, "fake ASR failure (FAKE_FAIL=speech); press Retry")
        tr = self._load("transcript")
        tr["meeting_id"], tr["meeting_date"] = meeting_id, meeting_date
        tr["audio"]["file_name"] = Path(audio_path).name
        src_ms = tr["audio"]["duration_ms"]
        if duration_ms and duration_ms > 0:
            k = duration_ms / src_ms
            for s in tr["segments"]:
                s["start_ms"] = int(s["start_ms"] * k)
                s["end_ms"] = max(s["start_ms"], int(s["end_ms"] * k))
            tr["audio"]["duration_ms"] = duration_ms
        with_samples = [p for p in participants if p.get("sample_paths")]
        report_speakers = []
        for i, sp in enumerate(tr["speakers"]):
            if i < len(with_samples):
                sp["display_name"] = with_samples[i]["display_name"]
                report_speakers.append({"speaker_id": sp["speaker_id"], "assigned_to": sp["display_name"],
                                        "similarity": round(0.82 - 0.04 * i, 3), "reason": "assigned"})
            else:
                sp["display_name"] = None
                report_speakers.append({"speaker_id": sp["speaker_id"], "assigned_to": None, "similarity": None,
                                        "reason": "no_voice_samples"})
        return tr, {"params": {"pipeline": "fake", "sample": self.sample}, "speakers": report_speakers}

    def extract(self, transcript, *, meeting_date, participants, workdir, reuse_raw, on_progress):
        self._steps(on_progress, [("summarizing", 10, "fake: summary + tasks"), ("summarizing", 80, "fake: checking")])
        if self.fail == "llm" and not reuse_raw:
            raise PipelineError(LLM_FAILED, "fake Gemini 503 (FAKE_FAIL=llm); press Retry")
        tk = self._load("tasks")
        tk["meeting_id"] = transcript["meeting_id"]
        names = {s["speaker_id"]: s["display_name"] for s in transcript["speakers"]}
        seg = {s["segment_id"]: s["text"] for s in transcript["segments"]}
        for t in tk["tasks"]:
            sid = t["assignee"]["speaker_id"]
            name = names.get(sid) if sid else None
            t["assignee"] = {"speaker_id": sid if name else None, "display_name": name}
            t["evidence"] = [e for e in t["evidence"] if e["quote"] in seg.get(e["segment_id"], "")]
        tk["tasks"] = [t for t in tk["tasks"] if t["evidence"]]
        if not tk.get("summary"):  # demo_001 has no minutes: build them from the tasks, labelled as test data
            lines = [f"{t['assignee']['display_name'] or 'Chưa rõ người phụ trách'}: {t['title']}"
                     + (f" ({t['deadline_text']})" if t.get("deadline_text") else "") + "." for t in tk["tasks"]]
            tk["summary"] = ("[Dữ liệu thử, AI giả lập] Nhóm họp để chốt hướng làm MeetingOne và phân công công việc. "
                             + " ".join(lines))
        return tk, {"model": "fake", "issues": [], "usage": {}, "seconds": 0}

    def match_speakers(self, audio_path, segments, participants):
        """Same rule as transcribe: speakers in order of first appearance go to the participants with a sample."""
        labels = list(dict.fromkeys(s["speaker_id"] for s in segments))
        with_samples = [p["display_name"] for p in participants if p.get("sample_paths")]
        out = []
        for i, sid in enumerate(labels):
            if not with_samples:
                out.append({"speaker_id": sid, "assigned_to": None, "similarity": None, "reason": "no_voice_samples"})
            elif i < len(with_samples):
                out.append({"speaker_id": sid, "assigned_to": with_samples[i], "similarity": round(0.82 - 0.04 * i, 3),
                            "reason": "assigned"})
            else:
                out.append({"speaker_id": sid, "assigned_to": None, "similarity": None, "reason": "no_member_left"})
        return out


class RealAdapter:
    name = "real"

    def __init__(self, settings: Settings):
        self.settings = settings

    def _config(self):
        from ai.pipeline import Config
        return Config.from_env(self.settings.env_file)

    @staticmethod
    def _cb(on_progress: Progress):
        return lambda ev: on_progress(ev.status, ev.progress, ev.stage_progress, ev.message)

    def transcribe(self, audio_path, *, meeting_id, meeting_date, participants, workdir, reuse_raw, on_progress,
                   duration_ms: int | None = None):
        from ai import pipeline
        r = pipeline.transcribe_meeting(audio_path, meeting_id=meeting_id, meeting_date=meeting_date,
                                        config=self._config(), workdir=workdir, reuse_raw=reuse_raw,
                                        on_progress=self._cb(on_progress), participants=participants)
        return r.transcript, r.report

    def extract(self, transcript, *, meeting_date, participants, workdir, reuse_raw, on_progress):
        from ai import pipeline
        r = pipeline.extract_tasks(copy.deepcopy(transcript), meeting_date=meeting_date, config=self._config(),
                                   workdir=workdir, reuse_raw=reuse_raw, on_progress=self._cb(on_progress),
                                   participants=participants)
        return r.tasks, r.info

    def match_speakers(self, audio_path, segments, participants):
        from ai import pipeline
        return pipeline.match_speakers(audio_path, segments, participants, config=self._config())


def make_adapter(settings: Settings) -> PipelineAdapter:
    if settings.pipeline == "real":
        return RealAdapter(settings)
    return FakeAdapter(delay=settings.fake_delay, fail=settings.fake_fail)
