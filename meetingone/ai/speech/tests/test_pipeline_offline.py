"""Offline tests: synthetic data only, no API key, audio, torch or network."""
import io
import json
import sys
import types

import jsonschema
import numpy as np
import pytest

from ai.speech import deepinfra, diarize, labeling, members, report, transcript
from ai.speech.audio import SR, write_wav

SAMPLES = transcript.SCHEMA_PATH.parents[1] / "samples"


# ---- members ----
def test_member_names_and_nhat_rule():
    assert members.member_from_name("nnhat_01") == "N.Nhật"
    assert members.member_from_name("M.Nhat") == "M.Nhật"
    assert members.member_from_name("Truyền") == "Truyền"
    assert members.member_from_name("Diệu2") == "Diệu"
    with pytest.raises(ValueError, match="ambiguous"):
        members.member_from_name("Nhat_01")
    with pytest.raises(ValueError):
        members.member_from_name("stranger")


def test_collect_samples_layouts(tmp_path):
    (tmp_path / "Long").mkdir()
    (tmp_path / "Long" / "a.wav").write_bytes(b"x")
    (tmp_path / "Long" / "b.wav").write_bytes(b"x")
    (tmp_path / "vy_01.wav").write_bytes(b"x")
    (tmp_path / "vy_02.wav").write_bytes(b"x")
    got = members.collect_samples(tmp_path)
    assert {k: len(v) for k, v in got.items()} == {"Long": 2, "Vy": 2}


# ---- audio ----
def test_write_wav_to_memory_is_not_empty_and_creates_no_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    buf = io.BytesIO()
    write_wav(buf, np.zeros(SR, dtype=np.float32))
    assert buf.getbuffer().nbytes == 44 + 2 * SR and buf.getvalue()[:4] == b"RIFF"
    assert list(tmp_path.iterdir()) == []  # regression: used to create a file named "<_io.BytesIO object ...>"


# ---- diarization response ----
def test_parse_diarization_shapes():
    a = deepinfra.parse_diarization({"speaker_segments": [{"speaker": "speaker_1", "start": 19.36, "end": 30.61},
                                                          {"speaker": "speaker_0", "start": 1.05, "end": 18.27}],
                                     "segments": [], "words": []})
    assert a == [(1050, 18270, "speaker_0"), (19360, 30610, "speaker_1")]
    b = deepinfra.parse_diarization({"speakers": {"speaker_0": [{"start": 0, "end": 1}], "speaker_1": [{"start": 2, "end": 3}]}})
    assert [x[2] for x in b] == ["speaker_0", "speaker_1"]
    c = deepinfra.parse_diarization({"segments": [{"start": 0, "end": 5, "text": "x"}],
                                     "speaker_segments": [{"speaker": 0, "start_time": 1.0, "end_time": 2.0}]})
    assert c == [(1000, 2000, "0")]
    assert deepinfra.parse_diarization({"speaker_segments": [[0.5, 1.5, "speaker_3"]]}) == [(500, 1500, "speaker_3")]
    with pytest.raises(deepinfra.ApiFormatError, match="First item"):
        deepinfra.parse_diarization({"foo": 1, "segments": [{"start": 0, "end": 1}]})


# ---- turn clips ----
def test_turn_clips_join_split_drop_pad():
    turns = [(0, 4000, "a"), (4300, 6000, "a"), (6000, 6200, "b"), (7000, 80_000, "c")]
    clips = diarize.turn_clips(turns, dur_ms=80_000, max_ms=30_000, pad_ms=150, min_ms=300)
    assert (clips[0]["start_ms"], clips[0]["end_ms"], clips[0]["speaker"]) == (0, 6000, "a")  # joined (gap 300 ms)
    assert all(c["speaker"] != "b" for c in clips)  # 200 ms turn dropped
    c_clips = [c for c in clips if c["speaker"] == "c"]
    assert len(c_clips) == 3 and c_clips[0]["start_ms"] == 7000 and c_clips[-1]["end_ms"] == 80_000
    assert all(c["end_ms"] - c["start_ms"] <= 30_000 for c in clips)
    assert clips[0]["audio_start_ms"] == 0 and c_clips[-1]["audio_end_ms"] == 80_000 and c_clips[0]["audio_start_ms"] == 6850


def test_make_windows_inside_turns():
    wins = diarize.make_windows([(0, 5000, "a"), (6000, 7000, "b")])
    assert [w[0] for w in wins] == ["a", "a", "a", "a", "b"]
    assert all(s >= 0 and e <= 5000 for spk, s, e in wins if spk == "a")


# ---- transcription request ----
def test_response_text_prefers_top_level_text():
    assert deepinfra.response_text({"text": " Ê mọi người ", "segments": [{"text": "x"}]}) == "Ê mọi người"
    assert deepinfra.response_text({"text": "", "segments": [{"text": "a "}, {"text": "b"}]}) == "a b"


def test_transcribe_clip_request(monkeypatch):
    calls = []

    class R:
        def __init__(self, code, body):
            self.status_code, self._b, self.text = code, body, json.dumps(body)

        def json(self):
            return self._b

    def post(url, headers, data, files, timeout):
        calls.append((url, dict(data), list(files)))
        return R(422, {"detail": "language not supported"}) if "language" in data else R(200, {"text": "ok"})

    monkeypatch.setitem(sys.modules, "requests", types.SimpleNamespace(post=post))
    assert deepinfra.transcribe_clip(np.ones(16000, dtype=np.float32) * 0.1, "k") == {"text": "ok"}
    assert calls[0][0] == "https://api.deepinfra.com/v1/inference/nvidia/NVIDIA-Nemotron-3.5-Transcribe-30B-A4B"
    assert calls[0][2] == ["audio"] and "diarize" not in calls[0][1]
    assert "language" not in calls[1][1]  # retried without language after the 4xx


# ---- labelling ----
def test_hungarian_assignment_with_threshold_and_extra_speakers():
    rng = np.random.default_rng(1)
    mem = np.eye(8)[:3]  # three orthogonal member profiles
    names = ["Long", "Vy", "Hân"]
    spk = np.stack([mem[1] + 0.05 * rng.normal(size=8), mem[0] + 0.05 * rng.normal(size=8),
                    rng.normal(size=8), 0.6 * mem[1] + 0.8 * np.eye(8)[5]])  # last one partly looks like Vy
    got = labeling.assign(labeling.similarity_matrix(spk, mem), names, threshold=0.5)
    assert [a.member for a in got[:2]] == ["Vy", "Long"]
    assert got[2].member is None and got[3].member is None  # never guess: Vy is taken (1:1), rest below threshold
    assert sorted(a.reason for a in got[2:]) == ["below_threshold", "no_member_left"]


def test_fewer_speakers_than_members():
    sim = np.array([[0.9, 0.1, 0.0], [0.0, 0.8, 0.2]])
    assert [a.member for a in labeling.assign(sim, ["Long", "Vy", "Hân"], 0.3)] == ["Long", "Vy"]
    assert labeling.assign(np.array([[0.2, 0.1]]), ["A", "B"], 0.35)[0].member is None


# ---- transcript build + schema validation ----
def _doc():
    segs = [transcript.Segment(2100, 3000, "Ừ", "speaker_3"), transcript.Segment(0, 1500, "Xin chào", "speaker_3"),
            transcript.Segment(1600, 2000, "Chào bạn", "speaker_7")]  # out of order on purpose
    return transcript.build(segs, {"speaker_3": "Long", "speaker_7": None}, meeting_id="t1",
                            meeting_date="2026-11-14", file_name="t1.wav", duration_ms=3000)


def test_build_matches_schema_and_conventions():
    doc, ids = _doc()
    transcript.validate(doc)
    assert ids == {"speaker_3": "spk_01", "speaker_7": "spk_02"}
    assert [s["text"] for s in doc["segments"]] == ["Xin chào", "Chào bạn", "Ừ"]  # sorted by time
    assert [s["segment_id"] for s in doc["segments"]] == ["seg_0001", "seg_0002", "seg_0003"]
    assert doc["speakers"] == [{"speaker_id": "spk_01", "display_name": "Long"}, {"speaker_id": "spk_02", "display_name": None}]
    assert doc["audio"]["language"] == "vi-VN"


def test_validation_fails_loudly():
    doc, _ = _doc()
    for mutate, err in [(lambda d: d["segments"][0].update(start_ms=1.5), jsonschema.ValidationError),
                        (lambda d: d["segments"][0].update(speaker_id="spk_99"), ValueError),
                        (lambda d: d.pop("audio"), jsonschema.ValidationError),
                        (lambda d: d["segments"].reverse(), ValueError)]:
        bad = json.loads(json.dumps(doc))
        mutate(bad)
        with pytest.raises(err):
            transcript.validate(bad)


def test_agreed_sample_files_still_validate():
    for f in sorted(SAMPLES.glob("meetingone_demo_00*.transcript.json")):
        transcript.validate(json.loads(f.read_text(encoding="utf-8")))


# ---- report ----
def test_report_talk_time_cost_and_markdown():
    doc, ids = _doc()
    sim = np.array([[0.8, 0.1], [0.05, 0.1]])
    asg = labeling.assign(sim, ["Long", "Vy"], 0.35)
    r = report.build(doc, sim, ["Long", "Vy"], ["speaker_3", "speaker_7"], ids, asg, {"asr": 1.0}, 180_000, 0.01, {})
    assert r["estimated_asr_cost_usd"] == 0.03 and report.estimate_cost(60_000, None) is None
    assert r["talk_time_s"]["spk_01 (Long)"] == 2.4
    assert "unknown (null)" in report.to_markdown(r)
