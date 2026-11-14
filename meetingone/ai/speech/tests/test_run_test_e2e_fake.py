"""End-to-end glue test of run_test.main with a fake ASR + fake embedder on synthetic tones (needs ffmpeg, no network/torch)."""
import json
import shutil

import numpy as np
import pytest

from ai.speech import audio, deepinfra, embeddings, run_test
from ai.speech.deepinfra import AsrSegment

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
FREQS = [200, 400, 300]


def tone(f, sec):
    t = np.arange(int(sec * audio.SR)) / audio.SR
    return (0.3 * np.sin(2 * np.pi * f * t)).astype(np.float32)


class FakeEmbedder:
    def embed(self, waves):
        out = []
        for w in waves:
            f = np.argmax(np.abs(np.fft.rfft(w))) * audio.SR / len(w)
            v = np.zeros(8)
            v[int(np.argmin([abs(f - x) for x in FREQS]))] = 1
            out.append(v + 0.01)
        return embeddings.l2norm(np.stack(out))


def test_end_to_end(tmp_path, monkeypatch):
    samples = tmp_path / "samples"
    samples.mkdir()
    audio.write_wav(samples / "long_01.wav", tone(200, 4))
    audio.write_wav(samples / "vy_01.wav", tone(400, 4))
    meeting = tmp_path / "m.wav"
    audio.write_wav(meeting, np.concatenate([tone(200, 5), tone(400, 5), tone(300, 5)]))
    monkeypatch.setattr(embeddings, "EcapaEmbedder", FakeEmbedder)
    fake = [AsrSegment(0, 4900, "một"), AsrSegment(5100, 9900, "hai"), AsrSegment(10_100, 14_900, "ba")]
    monkeypatch.setattr(deepinfra, "transcribe", lambda wav, chunks, key, raw, mid, **kw: (fake, 15_000))
    monkeypatch.setenv("DEEPINFRA_API_KEY", "dummy")
    monkeypatch.chdir(tmp_path)
    out = tmp_path / "out"
    assert run_test.main(["--audio", str(meeting), "--samples", str(samples), "--out", str(out), "--meeting-id", "synthetic",
                          "--price-per-min", "0.01", "--min-cluster-s", "1", "--diarization", "ecapa"]) == 0
    doc = json.loads((out / "synthetic.transcript.json").read_text(encoding="utf-8"))
    names = {s["speaker_id"]: s["display_name"] for s in doc["speakers"]}
    assert [names[s["speaker_id"]] for s in doc["segments"]] == ["Long", "Vy", None]
    rep = json.loads((out / "synthetic.report.json").read_text(encoding="utf-8"))
    assert rep["estimated_api_cost_usd"] == 0.0025
    assert (out / "synthetic.report.md").exists()


@pytest.mark.parametrize("extra", [["--mode", "window"], ["--mode", "cluster", "--no-center"], ["--mode", "cluster", "--min-cluster-s", "1"], ["--num-speakers", "3"]])
def test_end_to_end_modes(tmp_path, monkeypatch, extra):
    samples = tmp_path / "samples"
    samples.mkdir()
    audio.write_wav(samples / "long_01.wav", tone(200, 4))
    audio.write_wav(samples / "vy_01.wav", tone(400, 4))
    meeting = tmp_path / "m.wav"
    audio.write_wav(meeting, np.concatenate([tone(200, 20), tone(400, 20), tone(300, 20)]))
    monkeypatch.setattr(embeddings, "EcapaEmbedder", FakeEmbedder)
    fake = [AsrSegment(0, 19_900, "một"), AsrSegment(20_100, 39_900, "hai"), AsrSegment(40_100, 59_900, "ba")]
    monkeypatch.setattr(deepinfra, "transcribe", lambda wav, chunks, key, raw, mid, **kw: (fake, 60_000))
    monkeypatch.setenv("DEEPINFRA_API_KEY", "dummy")
    monkeypatch.chdir(tmp_path)
    out = tmp_path / "out"
    assert run_test.main(["--audio", str(meeting), "--samples", str(samples), "--out", str(out), "--meeting-id", "s", "--diarization", "ecapa", *extra]) == 0
    doc = json.loads((out / "s.transcript.json").read_text(encoding="utf-8"))
    names = {s["speaker_id"]: s["display_name"] for s in doc["speakers"]}
    assert [names[s["speaker_id"]] for s in doc["segments"]] == ["Long", "Vy", None]


def test_end_to_end_with_api_speaker_labels(tmp_path, monkeypatch):
    samples = tmp_path / "samples"
    samples.mkdir()
    audio.write_wav(samples / "long_01.wav", tone(200, 4))
    audio.write_wav(samples / "vy_01.wav", tone(400, 4))
    meeting = tmp_path / "m.wav"
    audio.write_wav(meeting, np.concatenate([tone(200, 5), tone(400, 5), tone(300, 5)]))
    monkeypatch.setattr(embeddings, "EcapaEmbedder", FakeEmbedder)
    fake = [AsrSegment(0, 4900, "một", "speaker_1"), AsrSegment(5100, 9900, "hai", "speaker_0"),
            AsrSegment(10_100, 14_900, "ba", "speaker_2")]
    monkeypatch.setattr(deepinfra, "transcribe", lambda wav, chunks, key, raw, mid, **kw: (fake, 15_000))
    monkeypatch.setenv("DEEPINFRA_API_KEY", "dummy")
    monkeypatch.chdir(tmp_path)
    out = tmp_path / "out"
    assert run_test.main(["--audio", str(meeting), "--samples", str(samples), "--out", str(out), "--meeting-id", "s",
                          "--diarization", "asr"]) == 0
    doc = json.loads((out / "s.transcript.json").read_text(encoding="utf-8"))
    names = {s["speaker_id"]: s["display_name"] for s in doc["speakers"]}
    assert [names[s["speaker_id"]] for s in doc["segments"]] == ["Long", "Vy", None]
    rep = json.loads((out / "s.report.json").read_text(encoding="utf-8"))
    assert rep["params"]["diarization"] == "api_speaker_labels"


def test_end_to_end_with_diarization_model_splits_mixed_segment(tmp_path, monkeypatch):
    """Default path: ASR (text + word times, no speakers) + dedicated diarization model, merged word by word.
    One ASR segment spans Long and Vy: it must be split into two segments."""
    samples = tmp_path / "samples"
    samples.mkdir()
    audio.write_wav(samples / "long_01.wav", tone(200, 4))
    audio.write_wav(samples / "vy_01.wav", tone(400, 4))
    meeting = tmp_path / "m.wav"
    audio.write_wav(meeting, np.concatenate([tone(200, 6), tone(400, 6), tone(300, 6)]))
    monkeypatch.setattr(embeddings, "EcapaEmbedder", FakeEmbedder)
    raw = {"text": "", "segments": [{"start": 0.0, "end": 11.5, "text": "xin chào mọi người ừ chào"},
                                    {"start": 12.2, "end": 17.5, "text": "ba bốn"}],
           "words": [{"word": w, "start": a, "end": b} for w, a, b in
                     [("xin", 0.2, 1.0), ("chào", 1.1, 2.0), ("mọi", 2.1, 3.0), ("người", 3.1, 5.5),
                      ("ừ", 6.3, 7.0), ("chào", 7.1, 11.5), ("ba", 12.2, 14.0), ("bốn", 14.1, 17.5)]]}

    def fake_transcribe(wav, chunks, key, raw_dir, mid, **kw):
        assert kw["diarize"] is False  # ASR is not asked to diarize in this mode
        (raw_dir / f"{mid}.raw.chunk00.json").write_text(json.dumps(raw), encoding="utf-8")
        return deepinfra.stitch([(chunks[0], deepinfra.parse_response(raw))]), 18_000

    diar = {"segments": [{"speaker": "speaker_0", "start": 0.0, "end": 6.0},
                         {"speaker": "speaker_1", "start": 6.0, "end": 12.0},
                         {"speaker": "speaker_2", "start": 12.0, "end": 18.0}]}
    monkeypatch.setattr(deepinfra, "transcribe", fake_transcribe)
    monkeypatch.setattr(deepinfra, "diarize_audio", lambda wav, key, model: diar)
    monkeypatch.setenv("DEEPINFRA_API_KEY", "dummy")
    monkeypatch.chdir(tmp_path)
    out = tmp_path / "out"
    assert run_test.main(["--audio", str(meeting), "--samples", str(samples), "--out", str(out), "--meeting-id", "s",
                          "--text-source", "asr"]) == 0
    doc = json.loads((out / "s.transcript.json").read_text(encoding="utf-8"))
    names = {s["speaker_id"]: s["display_name"] for s in doc["speakers"]}
    assert [(names[s["speaker_id"]], s["text"]) for s in doc["segments"]] == [
        ("Long", "xin chào mọi người"), ("Vy", "ừ chào"), (None, "ba bốn")]
    assert (out / "s.raw.diarization.json").exists()
    rep = json.loads((out / "s.report.json").read_text(encoding="utf-8"))
    assert rep["params"]["diarization"].startswith("diarization_model") and rep["params"]["merge_level"] == "word"
    # --reuse-raw re-uses both raw files, no API call
    monkeypatch.setattr(deepinfra, "diarize_audio", lambda *a, **k: pytest.fail("API called"))
    monkeypatch.delenv("DEEPINFRA_API_KEY")
    assert run_test.main(["--audio", str(meeting), "--samples", str(samples), "--out", str(out), "--meeting-id", "s",
                          "--reuse-raw", "--text-source", "asr"]) == 0


def test_text_source_diarization_needs_no_asr(tmp_path, monkeypatch):
    samples = tmp_path / "samples"
    samples.mkdir()
    audio.write_wav(samples / "long_01.wav", tone(200, 4))
    audio.write_wav(samples / "vy_01.wav", tone(400, 4))
    meeting = tmp_path / "m.wav"
    audio.write_wav(meeting, np.concatenate([tone(200, 6), tone(400, 6)]))
    monkeypatch.setattr(embeddings, "EcapaEmbedder", FakeEmbedder)
    monkeypatch.setattr(deepinfra, "transcribe", lambda *a, **k: pytest.fail("ASR should not be called"))
    diar = {"text": "xin chào ừ", "num_speakers": 2,
            "segments": [{"start": 0.1, "end": 5.5, "text": "xin chào"}, {"start": 6.2, "end": 11.0, "text": "ừ"}],
            "speaker_segments": [{"speaker": "speaker_0", "start": 0.0, "end": 6.0},
                                 {"speaker": "speaker_1", "start": 6.0, "end": 12.0}],
            "words": [{"word": "xin", "start": 0.1, "end": 2.0}, {"word": "chào", "start": 2.1, "end": 5.5},
                      {"word": "ừ", "start": 6.2, "end": 11.0}]}
    monkeypatch.setattr(deepinfra, "diarize_audio", lambda wav, key, model: diar)
    monkeypatch.setenv("DEEPINFRA_API_KEY", "dummy")
    monkeypatch.chdir(tmp_path)
    out = tmp_path / "out"
    assert run_test.main(["--audio", str(meeting), "--samples", str(samples), "--out", str(out), "--meeting-id", "s",
                          "--text-source", "diarization"]) == 0
    doc = json.loads((out / "s.transcript.json").read_text(encoding="utf-8"))
    names = {s["speaker_id"]: s["display_name"] for s in doc["speakers"]}
    assert [(names[s["speaker_id"]], s["text"]) for s in doc["segments"]] == [("Long", "xin chào"), ("Vy", "ừ")]


def test_text_source_diarization_out_of_order_response_is_sorted(tmp_path, monkeypatch):
    """The diarization response may list text grouped by speaker: the transcript must still be in time order."""
    samples = tmp_path / "samples"
    samples.mkdir()
    audio.write_wav(samples / "long_01.wav", tone(200, 4))
    audio.write_wav(samples / "vy_01.wav", tone(400, 4))
    meeting = tmp_path / "m.wav"
    audio.write_wav(meeting, np.concatenate([tone(200, 4), tone(400, 4), tone(200, 4)]))
    monkeypatch.setattr(embeddings, "EcapaEmbedder", FakeEmbedder)
    diar = {"segments": [{"start": 0.1, "end": 3.9, "text": "một"}, {"start": 8.1, "end": 11.9, "text": "ba"},
                         {"start": 4.1, "end": 7.9, "text": "hai"}],  # grouped by speaker, not by time
            "speaker_segments": [{"speaker": "speaker_0", "start": 0.0, "end": 4.0},
                                 {"speaker": "speaker_0", "start": 8.0, "end": 12.0},
                                 {"speaker": "speaker_1", "start": 4.0, "end": 8.0}],
            "words": [{"word": "một", "start": 0.1, "end": 3.9}, {"word": "ba", "start": 8.1, "end": 11.9},
                      {"word": "hai", "start": 4.1, "end": 7.9}]}
    monkeypatch.setattr(deepinfra, "diarize_audio", lambda wav, key, model: diar)
    monkeypatch.setenv("DEEPINFRA_API_KEY", "dummy")
    monkeypatch.chdir(tmp_path)
    out = tmp_path / "out"
    assert run_test.main(["--audio", str(meeting), "--samples", str(samples), "--out", str(out), "--meeting-id", "s",
                          "--text-source", "diarization"]) == 0
    doc = json.loads((out / "s.transcript.json").read_text(encoding="utf-8"))
    assert [s["text"] for s in doc["segments"]] == ["một", "hai", "ba"]
    assert [s["start_ms"] for s in doc["segments"]] == sorted(s["start_ms"] for s in doc["segments"])


def test_per_turn_asr_is_default_and_ignores_asr_timestamps(tmp_path, monkeypatch):
    """Default path: diarization turns -> one ASR request per turn. The text of each turn comes from the response's
    top-level `text`, whatever (wrong) timestamps its segments carry."""
    samples = tmp_path / "samples"
    samples.mkdir()
    audio.write_wav(samples / "long_01.wav", tone(200, 4))
    audio.write_wav(samples / "vy_01.wav", tone(400, 4))
    meeting = tmp_path / "m.wav"
    audio.write_wav(meeting, np.concatenate([tone(200, 5), tone(400, 5), tone(200, 5)]))
    monkeypatch.setattr(embeddings, "EcapaEmbedder", FakeEmbedder)
    monkeypatch.setattr(deepinfra, "transcribe", lambda *a, **k: pytest.fail("whole-file ASR should not be called"))
    diar = {"speaker_segments": [{"speaker": "speaker_0", "start": 0.0, "end": 5.0},
                                 {"speaker": "speaker_1", "start": 5.0, "end": 10.0},
                                 {"speaker": "speaker_0", "start": 10.0, "end": 15.0}], "segments": [], "words": []}
    monkeypatch.setattr(deepinfra, "diarize_audio", lambda wav, key, model: diar)
    texts = iter(["Ê mọi người có mặt đủ chưa", "Ừ t thấy nên cho người khác thử", "Rồi bắt đầu nha"])
    calls = []

    def fake_chunk(wav, api_key, diarize=True, **kw):
        calls.append((len(wav), diarize))
        return {"text": next(texts), "segments": [{"start": 99.0, "end": 100.0, "text": "garbage time"}]}

    monkeypatch.setattr(deepinfra, "transcribe_chunk", fake_chunk)
    monkeypatch.setenv("DEEPINFRA_API_KEY", "dummy")
    monkeypatch.chdir(tmp_path)
    out = tmp_path / "out"
    args = ["--audio", str(meeting), "--samples", str(samples), "--out", str(out), "--meeting-id", "s", "--workers", "1"]
    assert run_test.main(args) == 0
    doc = json.loads((out / "s.transcript.json").read_text(encoding="utf-8"))
    names = {s["speaker_id"]: s["display_name"] for s in doc["speakers"]}
    assert [(names[s["speaker_id"]], s["start_ms"], s["end_ms"], s["text"]) for s in doc["segments"]] == [
        ("Long", 0, 5000, "Ê mọi người có mặt đủ chưa"), ("Vy", 5000, 10000, "Ừ t thấy nên cho người khác thử"),
        ("Long", 10000, 15000, "Rồi bắt đầu nha")]
    assert len(calls) == 3 and not any(d for _, d in calls)
    rep = json.loads((out / "s.report.json").read_text(encoding="utf-8"))
    assert rep["params"]["merge_level"] == "per_turn_asr"
    # --reuse-raw: no new API calls
    monkeypatch.setattr(deepinfra, "transcribe_chunk", lambda *a, **k: pytest.fail("API called"))
    monkeypatch.setattr(deepinfra, "diarize_audio", lambda *a, **k: pytest.fail("API called"))
    assert run_test.main(args + ["--reuse-raw"]) == 0
