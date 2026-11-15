"""participants argument (accounts from the backend) replaces the hard-coded ROSTER / voice-sample folder."""
import json

import pytest

from ai import pipeline
from ai.llm import extract, gemini, prompt
from ai.speech import audio, members
from ai.tests.test_pipeline_api import CFG, fake_apis, meeting, needs_ffmpeg  # noqa: F401 (fixtures)

PEOPLE = [
    {"display_name": "An", "aliases": ["An Trần", "an_t"], "sample_paths": []},
    {"display_name": "Vy", "aliases": ["Vy Thái"], "sample_paths": []},
    {"display_name": "N.Nhật", "aliases": ["Nhật Nguyễn", "Nhật"], "sample_paths": []},
    {"display_name": "M.Nhật", "aliases": ["Nhật Đặng", "Nhật"], "sample_paths": []},
]


def test_roster_from_participants_and_fallback():
    r = prompt.roster(PEOPLE)
    assert list(r) == ["An", "Vy", "N.Nhật", "M.Nhật"] and r["An"] == ["An Trần", "an_t"]
    assert prompt.roster(None) is prompt.ROSTER


def test_prompt_lists_participants_not_the_hard_coded_team():
    tr = json.loads((extract.SCHEMA_PATH.parents[2] / "data" / "samples" / "meetingone_demo_001.transcript.json")
                    .read_text(encoding="utf-8"))
    p = prompt.build_user_prompt(tr, participants=PEOPLE[:2])
    team = p.split("TEAM:\n", 1)[1].split("\n\n", 1)[0]
    assert team == "- An (also called: An Trần, an_t)\n- Vy (also called: Vy Thái)"
    assert "Truyền" not in team
    assert "Truyền" in prompt.build_user_prompt(tr).split("SPEAKERS", 1)[0]  # fallback roster


def test_canonical_name_with_participants():
    r = prompt.roster(PEOPLE)
    assert extract.canonical_name("an trần", r) == "An"
    assert extract.canonical_name("Nhật Đặng", r) == "M.Nhật"
    assert extract.canonical_name("Nhật", r) is None  # alias of two people: ambiguous, never guess
    assert extract.canonical_name("Long", r) is None  # not in this meeting
    assert extract.canonical_name("Long") == "Long"   # default roster unchanged


def test_samples_from_participants(tmp_path):
    f = tmp_path / "s.wav"
    f.write_bytes(b"x")
    got = members.samples_from_participants([{"display_name": "An", "sample_paths": [str(f)]},
                                             {"display_name": "Vy", "sample_paths": []}])
    assert got == {"An": [f]}
    with pytest.raises(ValueError):
        members.samples_from_participants([{"display_name": "An", "sample_paths": [str(tmp_path / "missing.wav")]}])
    with pytest.raises(ValueError):
        members.samples_from_participants([{"display_name": "An"}, {"display_name": "An"}])


def test_extract_tasks_uses_participants(monkeypatch):
    seen = {}

    def llm(system, user, schema, key, model, timeout, thinking, retries):
        seen["user"] = user
        ans = {"summary": "S", "tasks": [{"title": "Làm A", "assignee_name": "An Trần", "deadline_date": None,
                                          "deadline_time": None, "deadline_text": None, "confidence": 0.5,
                                          "evidence": [{"segment_id": "seg_0001", "quote": "Hôm nay"}]}]}
        return ans, {"candidates": [], "usageMetadata": {}}

    monkeypatch.setattr(gemini, "generate_json", llm)
    tr = {"format_version": "1.0.0", "meeting_id": "m1", "meeting_date": "2026-11-16", "timezone": "Asia/Ho_Chi_Minh",
          "audio": {"file_name": "a.wav", "duration_ms": 5000, "language": "vi-VN"},
          "speakers": [{"speaker_id": "spk_01", "display_name": "An"}],
          "segments": [{"segment_id": "seg_0001", "speaker_id": "spk_01", "start_ms": 0, "end_ms": 5000,
                        "text": "Hôm nay tui làm A."}]}
    r = pipeline.extract_tasks(tr, config=CFG, participants=PEOPLE)
    assert "- An (also called: An Trần, an_t)" in seen["user"]
    assert r.tasks["tasks"][0]["assignee"] == {"speaker_id": "spk_01", "display_name": "An"}


@needs_ffmpeg
def test_transcribe_with_participants_without_samples(meeting, fake_apis):  # noqa: F811
    r = pipeline.transcribe_meeting(meeting, meeting_id="mtg_x", config=CFG, participants=PEOPLE)
    assert all(s["display_name"] is None for s in r.transcript["speakers"])
    assert r.report["params"]["voice_samples"] is False


def test_ffmpeg_exe_prefers_env(monkeypatch):
    monkeypatch.setenv("FFMPEG_BINARY", "/opt/ff")
    assert audio.ffmpeg_exe() == "/opt/ff"
