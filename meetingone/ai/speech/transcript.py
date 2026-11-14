"""Build + validate the agreed transcript JSON (docs/schemas/transcript.schema.json, format_version 1.0.0)."""
from __future__ import annotations

import json
from pathlib import Path

from .merge import Merged

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "docs" / "schemas" / "transcript.schema.json"


def build(merged: list[Merged], cluster_names: dict[int, str | None], *, meeting_id: str, meeting_date: str,
          file_name: str | None, duration_ms: int, language: str = "vi-VN",
          timezone: str = "Asia/Ho_Chi_Minh") -> tuple[dict, dict[int, str]]:
    """speaker_id = spk_01.. in order of first appearance (ids are per-meeting, like the sample files).
    Returns (document, cluster -> speaker_id)."""
    ids: dict[int, str] = {}
    for m in merged:
        if m.cluster not in ids:
            ids[m.cluster] = f"spk_{len(ids) + 1:02d}"
    segs = []
    for n, m in enumerate(merged, 1):
        start = max(0, int(m.start_ms))
        segs.append({"segment_id": f"seg_{n:04d}", "speaker_id": ids[m.cluster], "start_ms": start,
                     "end_ms": max(start, int(m.end_ms)), "text": m.text})
    doc = {
        "format_version": "1.0.0", "meeting_id": meeting_id, "meeting_date": meeting_date, "timezone": timezone,
        "audio": {"file_name": file_name, "duration_ms": int(duration_ms), "language": language},
        "speakers": [{"speaker_id": sid, "display_name": cluster_names.get(c)} for c, sid in ids.items()],
        "segments": segs,
    }
    return doc, ids


def validate(doc: dict, schema_path: Path = SCHEMA_PATH) -> None:
    """Raises jsonschema.ValidationError (fail loudly) + checks that every segment speaker is declared."""
    import jsonschema

    jsonschema.validate(doc, json.loads(Path(schema_path).read_text(encoding="utf-8")))
    declared = {s["speaker_id"] for s in doc["speakers"]}
    missing = {s["speaker_id"] for s in doc["segments"]} - declared
    if missing:
        raise ValueError(f"segments use undeclared speaker_id: {sorted(missing)}")
    for s in doc["segments"]:
        if s["end_ms"] < s["start_ms"]:
            raise ValueError(f"{s['segment_id']}: end_ms < start_ms")
