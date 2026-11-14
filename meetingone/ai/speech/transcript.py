"""Build + validate the agreed transcript JSON (docs/schemas/transcript.schema.json, format_version 1.0.0)."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "docs" / "schemas" / "transcript.schema.json"


@dataclass
class Segment:
    start_ms: int
    end_ms: int
    text: str
    speaker: str  # diarization label, e.g. "speaker_0"


def build(segments: list[Segment], names: dict[str, str | None], *, meeting_id: str, meeting_date: str,
          file_name: str | None, duration_ms: int, language: str = "vi-VN",
          timezone: str = "Asia/Ho_Chi_Minh") -> tuple[dict, dict[str, str]]:
    """Segments sorted by time get seg_0001...; speaker_id = spk_01... in order of first appearance (per meeting,
    like the sample files). names: diarization label -> display_name or None. Returns (document, label -> speaker_id)."""
    segments = sorted(segments, key=lambda s: (s.start_ms, s.end_ms))
    ids: dict[str, str] = {}
    for s in segments:
        ids.setdefault(s.speaker, f"spk_{len(ids) + 1:02d}")
    segs = []
    for n, s in enumerate(segments, 1):
        start = max(0, int(s.start_ms))
        segs.append({"segment_id": f"seg_{n:04d}", "speaker_id": ids[s.speaker], "start_ms": start,
                     "end_ms": max(start, int(s.end_ms)), "text": s.text})
    doc = {
        "format_version": "1.0.0", "meeting_id": meeting_id, "meeting_date": meeting_date, "timezone": timezone,
        "audio": {"file_name": file_name, "duration_ms": int(duration_ms), "language": language},
        "speakers": [{"speaker_id": sid, "display_name": names.get(lab)} for lab, sid in ids.items()],
        "segments": segs,
    }
    return doc, ids


def validate(doc: dict, schema_path: Path = SCHEMA_PATH) -> None:
    """Raises jsonschema.ValidationError / ValueError (fail loudly): schema, declared speakers, time order."""
    import jsonschema

    jsonschema.validate(doc, json.loads(Path(schema_path).read_text(encoding="utf-8")))
    declared = {s["speaker_id"] for s in doc["speakers"]}
    missing = {s["speaker_id"] for s in doc["segments"]} - declared
    if missing:
        raise ValueError(f"segments use undeclared speaker_id: {sorted(missing)}")
    prev = -1
    for s in doc["segments"]:
        if s["end_ms"] < s["start_ms"]:
            raise ValueError(f"{s['segment_id']}: end_ms < start_ms")
        if s["start_ms"] < prev:
            raise ValueError(f"{s['segment_id']}: segments are not in time order")
        prev = s["start_ms"]
