"""End-to-end test of run_test.main with fake API calls + fake embedder on synthetic tones (needs ffmpeg, no network/torch)."""
import json
import shutil

import numpy as np
import pytest

from ai.speech import audio, deepinfra, embeddings, run_test

pytestmark = pytest.mark.skipif(shutil.which(audio.ffmpeg_exe()) is None, reason="ffmpeg not installed")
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


def test_pipeline_end_to_end(tmp_path, monkeypatch):
    """Long (200 Hz) - Vy (400 Hz) - Long - unknown person (300 Hz). The transcription responses carry WRONG segment
    timestamps on purpose: only their `text` may be used, times must come from the diarization turns."""
    samples = tmp_path / "samples"
    samples.mkdir()
    audio.write_wav(samples / "long_01.wav", tone(200, 4))
    audio.write_wav(samples / "vy_01.wav", tone(400, 4))
    meeting = tmp_path / "m.wav"
    audio.write_wav(meeting, np.concatenate([tone(200, 5), tone(400, 5), tone(200, 5), tone(300, 5)]))
    monkeypatch.setattr(embeddings, "EcapaEmbedder", FakeEmbedder)
    diar = {"speaker_segments": [{"speaker": "speaker_0", "start": 0.0, "end": 5.0},
                                 {"speaker": "speaker_1", "start": 5.0, "end": 10.0},
                                 {"speaker": "speaker_0", "start": 10.0, "end": 15.0},
                                 {"speaker": "speaker_2", "start": 15.0, "end": 20.0}], "segments": [], "words": []}
    monkeypatch.setattr(deepinfra, "diarize_audio", lambda wav, key, model: diar)
    texts = {0: "Ê mọi người có mặt đủ chưa", 5000: "Ừ t thấy nên cho người khác thử", 10000: "Rồi bắt đầu nha",
             15000: "Chào cả nhóm"}
    calls = []

    def fake_clips(wav, clips, key, workers, **kw):
        calls.extend(clips)
        assert all(len(audio.slice_ms(wav, c["audio_start_ms"], c["audio_end_ms"])) > 0 for c in clips)
        return [{"text": texts[c["start_ms"]], "segments": [{"start": 99.0, "end": 100.0, "text": "garbage time"}]}
                for c in clips]

    monkeypatch.setattr(deepinfra, "transcribe_clips", fake_clips)
    monkeypatch.setenv("DEEPINFRA_API_KEY", "dummy")
    monkeypatch.chdir(tmp_path)
    out = tmp_path / "out"
    args = ["--audio", str(meeting), "--samples", str(samples), "--out", str(out), "--meeting-id", "s",
            "--price-per-min", "0.01"]
    assert run_test.main(args) == 0
    doc = json.loads((out / "s.transcript.json").read_text(encoding="utf-8"))
    names = {s["speaker_id"]: s["display_name"] for s in doc["speakers"]}
    assert [(names[s["speaker_id"]], s["start_ms"], s["end_ms"], s["text"]) for s in doc["segments"]] == [
        ("Long", 0, 5000, texts[0]), ("Vy", 5000, 10000, texts[5000]), ("Long", 10000, 15000, texts[10000]),
        (None, 15000, 20000, texts[15000])]
    assert len(calls) == 4
    rep = json.loads((out / "s.report.json").read_text(encoding="utf-8"))
    assert rep["params"]["n_speakers"] == 3 and rep["estimated_asr_cost_usd"] is not None
    assert (out / "s.report.md").exists() and (out / "s.raw.turns.json").exists() and (out / "s.raw.diarization.json").exists()

    # --reuse-raw: no API calls, same result
    monkeypatch.setattr(deepinfra, "transcribe_clips", lambda *a, **k: pytest.fail("API called"))
    monkeypatch.setattr(deepinfra, "diarize_audio", lambda *a, **k: pytest.fail("API called"))
    monkeypatch.delenv("DEEPINFRA_API_KEY")
    assert run_test.main(args + ["--reuse-raw"]) == 0
    assert json.loads((out / "s.transcript.json").read_text(encoding="utf-8")) == doc


def test_missing_key_fails_clearly(tmp_path, monkeypatch):
    samples = tmp_path / "samples"
    samples.mkdir()
    audio.write_wav(samples / "long_01.wav", tone(200, 2))
    meeting = tmp_path / "m.wav"
    audio.write_wav(meeting, tone(200, 2))
    monkeypatch.delenv("DEEPINFRA_API_KEY", raising=False)
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit, match="DEEPINFRA_API_KEY"):
        run_test.main(["--audio", str(meeting), "--samples", str(samples), "--out", str(tmp_path / "o")])
