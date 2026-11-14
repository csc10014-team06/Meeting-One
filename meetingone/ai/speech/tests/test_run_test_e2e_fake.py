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
                          "--price-per-min", "0.01", "--min-cluster-s", "1"]) == 0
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
    assert run_test.main(["--audio", str(meeting), "--samples", str(samples), "--out", str(out), "--meeting-id", "s", *extra]) == 0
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
    assert run_test.main(["--audio", str(meeting), "--samples", str(samples), "--out", str(out), "--meeting-id", "s"]) == 0
    doc = json.loads((out / "s.transcript.json").read_text(encoding="utf-8"))
    names = {s["speaker_id"]: s["display_name"] for s in doc["speakers"]}
    assert [names[s["speaker_id"]] for s in doc["segments"]] == ["Long", "Vy", None]
    rep = json.loads((out / "s.report.json").read_text(encoding="utf-8"))
    assert rep["params"]["diarization"] == "api_speaker_labels"
