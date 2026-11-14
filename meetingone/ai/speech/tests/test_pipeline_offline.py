"""Offline tests: synthetic data only, no API key, audio, torch or network."""
import json

import jsonschema
import numpy as np
import pytest

from ai.speech import deepinfra, diarize, labeling, members, merge, report, transcript
from ai.speech.audio import plan_chunks
from ai.speech.deepinfra import AsrSegment
from ai.speech.diarize import Turn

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


# ---- chunking / ms conversion / stitching ----
def test_plan_chunks_short_and_long():
    assert len(plan_chunks(300_000)) == 1
    ch = plan_chunks(20 * 60_000, chunk_s=600, overlap_s=5)
    assert [(c.core_start_ms, c.core_end_ms) for c in ch] == [(0, 600_000), (600_000, 1_200_000)]
    assert ch[1].start_ms == 595_000 and ch[0].end_ms == 605_000


def test_parse_seconds_to_ms_and_words_fallback():
    segs = deepinfra.parse_response({"segments": [{"start": 1.2346, "end": 2.5, "text": " xin chào "}, {"start": 3, "end": 4, "text": " "}]})
    assert segs == [AsrSegment(1235, 2500, "xin chào")]
    words = [{"word": "a", "start": 0.0, "end": 0.3}, {"word": "b", "start": 0.4, "end": 0.6}, {"word": "c", "start": 3.0, "end": 3.2}]
    got = deepinfra.parse_response({"words": words})
    assert [(s.start_ms, s.end_ms, s.text) for s in got] == [(0, 600, "a b"), (3000, 3200, "c")]
    with pytest.raises(deepinfra.AsrFormatError):
        deepinfra.parse_response({"text": "only text"})


def test_stitch_offsets_and_dedups_overlap():
    ch = plan_chunks(1_200_000, 600, 5)
    c0 = [AsrSegment(10_000, 12_000, "a"), AsrSegment(602_000, 604_000, "dup")]  # 602 s is in chunk1's core
    c1 = [AsrSegment(7_000, 9_000, "dup"), AsrSegment(20_000, 22_000, "b")]  # chunk1 starts at 595 s
    out = deepinfra.stitch([(ch[0], c0), (ch[1], c1)])
    assert [(s.text, s.start_ms) for s in out] == [("a", 10_000), ("dup", 602_000), ("b", 615_000)]


# ---- merge ----
def test_merge_largest_overlap_and_note():
    turns = [Turn(0, 6000, 0), Turn(6000, 10_000, 1)]
    m = merge.merge([AsrSegment(1000, 5000, "x"), AsrSegment(4000, 8000, "y"), AsrSegment(12_000, 13_000, "z")], turns)
    assert [x.cluster for x in m] == [0, 0, 1]  # 'y': 2000 vs 2000 tie -> lowest cluster; 'z' -> nearest turn
    assert m[0].overlap_note is None
    assert m[1].overlap_note and m[1].overlap_note["other"] == 1
    m2 = merge.merge([AsrSegment(3000, 10_000, "w")], turns)  # 3000 ms with cluster 0, 4000 ms with cluster 1
    assert m2[0].cluster == 1 and m2[0].overlap_note["other"] == 0


# ---- diarization ----
def _two_speaker_embeddings(rng, n=20, dim=32):
    a, b = rng.normal(size=dim), rng.normal(size=dim)
    emb = np.stack([a + 0.05 * rng.normal(size=dim) for _ in range(n)] + [b + 0.05 * rng.normal(size=dim) for _ in range(n)])
    return emb, a, b


def test_clustering_finds_two_speakers_and_forced_k():
    emb, _, _ = _two_speaker_embeddings(np.random.default_rng(0))
    lab = diarize.cluster_embeddings(emb, threshold=0.5)
    assert len(set(lab[:20])) == 1 and len(set(lab[20:])) == 1 and lab[0] != lab[-1]
    assert len(set(diarize.cluster_embeddings(emb, num_speakers=3))) == 3


def test_windows_to_turns_merges_and_splits_at_midpoints():
    spans = [(0, 5000)]
    wins = diarize.make_windows(spans, 2000, 1000)  # windows at 0-2,1-3,2-4,3-5 s
    turns = diarize.windows_to_turns(wins, [0, 0, 1, 1], spans)
    assert [(t.start_ms, t.end_ms, t.cluster) for t in turns] == [(0, 2500, 0), (2500, 5000, 1)]  # border = midpoint of centres 2 s and 3 s
    assert turns[0].end_ms == turns[1].start_ms


# ---- labelling ----
def test_hungarian_assignment_with_threshold_and_extra_clusters():
    rng = np.random.default_rng(1)
    mem = np.eye(8)[:3]  # three orthogonal member profiles
    names = ["Long", "Vy", "Hân"]
    clusters = np.stack([mem[1] + 0.05 * rng.normal(size=8), mem[0] + 0.05 * rng.normal(size=8),
                         rng.normal(size=8), 0.6 * mem[1] + 0.8 * np.eye(8)[5]])  # last cluster partly looks like Vy
    sim = labeling.similarity_matrix(clusters, mem)
    got = labeling.assign(sim, names, threshold=0.5)
    assert [a.member for a in got[:2]] == ["Vy", "Long"]
    assert got[2].member is None
    # 4 clusters, 3 members: one leftover cluster has no member, the other got the 3rd member's slot but is below threshold
    assert sorted(a.reason for a in got[2:]) == ["below_threshold", "no_member_left"]
    assert got[3].member is None  # Vy is already taken (1:1) and the rest are below threshold -> unknown, never guess
    assert len({a.member for a in got if a.member}) == len([a for a in got if a.member])


def test_fewer_clusters_than_members():
    sim = np.array([[0.9, 0.1, 0.0], [0.0, 0.8, 0.2]])
    got = labeling.assign(sim, ["Long", "Vy", "Hân"], 0.3)
    assert [a.member for a in got] == ["Long", "Vy"]
    assert labeling.assign(np.array([[0.2, 0.1]]), ["A", "B"], 0.35)[0].member is None


def test_more_clusters_than_members_marks_leftovers():
    got = labeling.assign(np.array([[0.9], [0.8], [0.7]]), ["Long"], 0.3)
    assert [a.reason for a in got].count("no_member_left") == 2 and got[0].member == "Long"


# ---- transcript build + schema validation ----
def _doc():
    merged = [merge.Merged(0, 1500, "Xin chào", 3), merge.Merged(1600, 2000, "Chào bạn", 7), merge.Merged(2100, 3000, "Ừ", 3)]
    return transcript.build(merged, {3: "Long", 7: None}, meeting_id="t1", meeting_date="2026-11-14",
                            file_name="t1.wav", duration_ms=3000)


def test_build_matches_schema_and_conventions():
    doc, ids = _doc()
    transcript.validate(doc)
    assert ids == {3: "spk_01", 7: "spk_02"}
    assert [s["segment_id"] for s in doc["segments"]] == ["seg_0001", "seg_0002", "seg_0003"]
    assert doc["speakers"] == [{"speaker_id": "spk_01", "display_name": "Long"}, {"speaker_id": "spk_02", "display_name": None}]
    assert doc["audio"]["language"] == "vi-VN" and all(isinstance(s["start_ms"], int) for s in doc["segments"])


def test_validation_fails_loudly():
    doc, _ = _doc()
    bad = json.loads(json.dumps(doc))
    bad["segments"][0]["start_ms"] = 1.5  # not an integer
    with pytest.raises(jsonschema.ValidationError):
        transcript.validate(bad)
    bad = json.loads(json.dumps(doc))
    bad["segments"][0]["speaker_id"] = "spk_99"
    with pytest.raises(ValueError, match="undeclared"):
        transcript.validate(bad)
    bad = json.loads(json.dumps(doc))
    del bad["audio"]
    with pytest.raises(jsonschema.ValidationError):
        transcript.validate(bad)


def test_agreed_sample_files_still_validate():
    for f in sorted(SAMPLES.glob("meetingone_demo_00*.transcript.json")):
        transcript.validate(json.loads(f.read_text(encoding="utf-8")))


# ---- report ----
def test_report_talk_time_cost_and_markdown():
    doc, ids = _doc()
    sim = np.array([[0.8, 0.1], [0.05, 0.1]])
    asg = labeling.assign(sim, ["Long", "Vy"], 0.35)
    r = report.build(doc, sim, ["Long", "Vy"], ids, asg, {"asr": 1.0}, 180_000, 0.01, [], {})
    assert r["estimated_api_cost_usd"] == 0.03 and report.estimate_cost(60_000, None) is None
    assert r["talk_time_s"]["spk_01 (Long)"] == 2.4
    assert "unknown (null)" in report.to_markdown(r)


def test_write_wav_to_memory_is_not_empty_and_creates_no_file(tmp_path, monkeypatch):
    import io

    from ai.speech.audio import SR, write_wav

    monkeypatch.chdir(tmp_path)
    buf = io.BytesIO()
    write_wav(buf, np.zeros(SR, dtype=np.float32))
    assert buf.getbuffer().nbytes == 44 + 2 * SR and buf.getvalue()[:4] == b"RIFF"
    assert list(tmp_path.iterdir()) == []  # regression: used to create a file named "<_io.BytesIO object ...>"


# ---- fixes for "one big cluster" (shared channel) ----
def _shared_channel_embeddings(rng, n_spk=4, n=30, dim=64, channel=3.0, noise=0.15):
    """Every window = strong common channel vector + small per-speaker vector + noise (one mic, one room)."""
    ch = rng.normal(size=dim)
    ch = channel * ch / np.linalg.norm(ch)
    spk = [v / np.linalg.norm(v) for v in rng.normal(size=(n_spk, dim))]
    emb = np.stack([ch + spk[s] + noise * rng.normal(size=dim) for s in range(n_spk) for _ in range(n)])
    return emb, np.repeat(np.arange(n_spk), n)


def _purity(labels, truth):
    return sum(np.bincount(truth[labels == c]).max() for c in np.unique(labels)) / len(truth)


def test_centering_separates_speakers_sharing_one_channel():
    emb, truth = _shared_channel_embeddings(np.random.default_rng(3))
    outliers = np.random.default_rng(9).normal(size=(3, emb.shape[1])) * 3  # a few odd windows (noise, laughter)
    emb, truth = np.concatenate([emb, outliers]), np.concatenate([truth, [0, 1, 2]])
    # reproduces the real run: one giant cluster + singleton outliers
    raw = diarize.cluster_embeddings(emb, num_speakers=4)
    assert sorted(np.bincount(raw).tolist()) == [1, 1, 1, 120]
    assert len(set(diarize.cluster_embeddings(emb, threshold=0.5))) <= 4 and _purity(raw, truth) < 0.3
    fixed, _ = diarize.cluster_to_k(diarize.center(emb), 4, min_windows=10)
    assert sorted(np.bincount(diarize.relabel(fixed)).tolist()) == [30, 30, 30, 33] and _purity(fixed, truth) > 0.97
    auto = diarize.cluster_embeddings(diarize.center(emb), threshold=0.9)
    auto, _ = diarize.merge_small_clusters(diarize.center(emb), auto, min_windows=10)
    assert len(set(auto.tolist())) == 4


def test_merge_small_clusters_folds_outliers_into_nearest():
    rng = np.random.default_rng(4)
    emb, _, _ = _two_speaker_embeddings(rng)
    labels = np.array([0] * 20 + [1] * 20)
    labels[3] = 2  # one stray window of speaker A in its own cluster
    labels[25] = 3  # one stray window of speaker B
    new, merges = diarize.merge_small_clusters(emb, labels, min_windows=5)
    assert set(new.tolist()) == {0, 1} and new[3] == 0 and new[25] == 1
    assert {m["cluster"] for m in merges} == {2, 3}
    kept, _ = diarize.merge_small_clusters(emb, labels, min_windows=5, keep={2})
    assert 2 in set(kept.tolist())
    assert diarize.relabel(np.array([5, 5, 2, 9, 2])).tolist() == [0, 0, 1, 2, 1]


def test_assign_windows_threshold_and_margin():
    mem = np.eye(8)[:3]
    wins = np.stack([mem[0], mem[1] + 0.05 * np.eye(8)[7], 0.7 * mem[0] + 0.7 * mem[1], np.eye(8)[6]])
    wa = labeling.assign_windows(wins, mem, threshold=0.3, margin=0.05)
    assert wa.labels.tolist() == [0, 1, -1, -1]  # 3rd: tie between two members, 4th: matches nobody


# ---- native DeepInfra API (diarize=true) ----
NATIVE_EXAMPLE = {  # shape from the DeepInfra model page (API tab)
    "text": "", "language": "en", "input_length_ms": 0,
    "segments": [{"end": 1.0, "id": 0, "speaker": "speaker_0", "start": 0.0, "text": "Hello"},
                 {"end": 5.0, "id": 1, "speaker": "speaker_1", "start": 4.0, "text": "World"}],
    "words": [{"end": 1.0, "speaker": "speaker_0", "start": 0.0, "word": "Hello"}],
}


def test_parse_native_response_keeps_speakers():
    segs = deepinfra.parse_response(NATIVE_EXAMPLE)
    assert segs == [AsrSegment(0, 1000, "Hello", "speaker_0"), AsrSegment(4000, 5000, "World", "speaker_1")]


def test_stitch_prefixes_speaker_ids_per_chunk():
    ch = plan_chunks(1_200_000, 600, 5)
    out = deepinfra.stitch([(ch[0], [AsrSegment(0, 1000, "a", "speaker_0")]),
                            (ch[1], [AsrSegment(10_000, 11_000, "b", "speaker_0")])])
    assert [s.speaker for s in out] == ["c0:speaker_0", "c1:speaker_0"]
    single = deepinfra.stitch([(plan_chunks(60_000)[0], [AsrSegment(0, 1000, "a", "speaker_0")])])
    assert single[0].speaker == "speaker_0"


def test_native_request_form(monkeypatch):
    import sys
    import types

    calls = []

    class R:
        def __init__(self, code, body):
            self.status_code, self._b, self.text = code, body, json.dumps(body)

        def json(self):
            return self._b

    def post(url, headers, data, files, timeout):
        calls.append((url, dict(data), list(files)))
        return R(422, {"detail": "language not supported"}) if "language" in data else R(200, NATIVE_EXAMPLE)

    monkeypatch.setitem(sys.modules, "requests", types.SimpleNamespace(post=post))
    resp = deepinfra.transcribe_chunk(np.ones(16000, dtype=np.float32) * 0.1, "k")
    assert resp == NATIVE_EXAMPLE
    assert calls[0][0] == "https://api.deepinfra.com/v1/inference/nvidia/NVIDIA-Nemotron-3.5-Transcribe-30B-A4B"
    assert calls[0][1]["diarize"] == "true" and calls[0][2] == ["audio"]
    assert "language" not in calls[1][1]  # retried without language after the 4xx


def test_link_chunk_speakers_across_requests():
    rng = np.random.default_rng(5)
    a, b = rng.normal(size=16), rng.normal(size=16)
    noisy = lambda v: v + 0.1 * rng.normal(size=16)
    # chunk 0: speaker_0 = A, speaker_1 = B ; chunk 1: ids swapped (speaker_0 = B) + a new person C
    c = rng.normal(size=16)
    labs = ["c0:speaker_0"] * 5 + ["c0:speaker_1"] * 5 + ["c1:speaker_0"] * 5 + ["c1:speaker_1"] * 5 + ["c1:speaker_2"] * 5
    emb = np.stack([noisy(a) for _ in range(5)] + [noisy(b) for _ in range(5)] + [noisy(b) for _ in range(5)]
                   + [noisy(a) for _ in range(5)] + [noisy(c) for _ in range(5)])
    g = diarize.link_chunk_speakers(labs, emb, threshold=0.5)
    assert g[0] == g[15] and g[5] == g[10] and g[0] != g[5] and len(set(g[20:])) == 1 and g[20] not in (g[0], g[5])


# ---- dedicated diarization model ----
def test_parse_diarization_shapes():
    a = deepinfra.parse_diarization({"segments": [{"speaker": "speaker_1", "start": 19.36, "end": 30.61},
                                                  {"speaker": "speaker_0", "start": 1.05, "end": 18.27}]})
    assert a == [(1050, 18270, "speaker_0"), (19360, 30610, "speaker_1")]
    b = deepinfra.parse_diarization({"speakers": {"speaker_0": [{"start": 0, "end": 1}], "speaker_1": [{"start": 2, "end": 3}]}})
    assert [x[2] for x in b] == ["speaker_0", "speaker_1"]
    # real response keys: speaker_segments preferred over (ASR-like) segments without speakers
    c = deepinfra.parse_diarization({"segments": [{"start": 0, "end": 5, "text": "x"}],
                                     "speaker_segments": [{"speaker": 0, "start_time": 1.0, "end_time": 2.0}], "words": []})
    assert c == [(1000, 2000, "0")]
    assert deepinfra.parse_diarization({"speaker_segments": [[0.5, 1.5, "speaker_3"]]}) == [(500, 1500, "speaker_3")]
    with pytest.raises(deepinfra.AsrFormatError, match="First item"):
        deepinfra.parse_diarization({"foo": 1, "segments": [{"start": 0, "end": 1}]})


def test_merge_words_splits_at_speaker_change_and_segment_boundary():
    W = deepinfra.AsrWord
    words = [W(0, 500, "a"), W(600, 1000, "b"), W(1100, 1500, "c"), W(2600, 3000, "d"), W(3100, 3500, "e")]
    turns = [Turn(0, 1050, 0), Turn(1050, 4000, 1)]
    assert [(x.text, x.cluster) for x in merge.merge_words(words, turns)] == [("a b", 0), ("c d e", 1)]
    # a pause longer than max_gap_ms starts a new segment
    assert [x.text for x in merge.merge_words(words, turns, max_gap_ms=1000)] == ["a b", "c", "d e"]
    # an ASR segment boundary also starts a new segment (keeps sentence-sized segments)
    segs = [AsrSegment(0, 1500, "a b c"), AsrSegment(2600, 3500, "d e")]
    m = merge.merge_words(words, turns, segments=segs)
    assert [(x.text, x.cluster, x.start_ms, x.end_ms) for x in m] == [("a b", 0, 0, 1000), ("c", 1, 1100, 1500), ("d e", 1, 2600, 3500)]



def test_turn_clips_join_split_drop_pad():
    turns = [(0, 4000, "a"), (4300, 6000, "a"), (6000, 6200, "b"), (7000, 80_000, "c")]
    clips = diarize.turn_clips(turns, dur_ms=80_000, max_ms=30_000, pad_ms=150, min_ms=300)
    assert [(c["start_ms"], c["end_ms"], c["speaker"]) for c in clips][:1] == [(0, 6000, "a")]  # joined (gap 300 ms)
    assert all(c["speaker"] != "b" for c in clips)  # 200 ms turn dropped
    c_clips = [c for c in clips if c["speaker"] == "c"]
    assert len(c_clips) == 3 and c_clips[0]["start_ms"] == 7000 and c_clips[-1]["end_ms"] == 80_000
    assert all(c["end_ms"] - c["start_ms"] <= 30_000 for c in clips)
    assert clips[0]["audio_start_ms"] == 0 and c_clips[-1]["audio_end_ms"] == 80_000 and c_clips[0]["audio_start_ms"] == 6850


def test_response_text_prefers_top_level_text():
    assert deepinfra.response_text({"text": " Ê mọi người ", "segments": [{"text": "x"}]}) == "Ê mọi người"
    assert deepinfra.response_text({"text": "", "segments": [{"text": "a "}, {"text": "b"}]}) == "a b"
