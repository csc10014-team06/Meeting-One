"""Tests of the public interface ai.pipeline (what the backend uses). Fake API calls, synthetic audio, no network."""
import json
import shutil

import numpy as np
import pytest

from ai import pipeline
from ai.llm import gemini
from ai.pipeline import Config, PipelineError
from ai.speech import audio, deepinfra

needs_ffmpeg = pytest.mark.skipif(shutil.which(audio.ffmpeg_exe()) is None, reason="ffmpeg not installed")


def tone(f, sec):
    t = np.arange(int(sec * audio.SR)) / audio.SR
    return (0.3 * np.sin(2 * np.pi * f * t)).astype(np.float32)


@pytest.fixture
def meeting(tmp_path):
    p = tmp_path / "upload.wav"
    audio.write_wav(p, np.concatenate([tone(200, 5), tone(400, 5)]))
    return p


CFG = Config(deepinfra_api_key="dk", llm_api_key="lk", llm_model="test-model")
DIAR = {"speaker_segments": [{"speaker": "speaker_0", "start": 0.0, "end": 5.0},
                             {"speaker": "speaker_1", "start": 5.0, "end": 10.0}], "segments": [], "words": []}
TEXTS = {0: "Long nói: Vy gửi bảng đối chiếu trước 10 giờ tối ngày 11 nha", 5000: "Ừ được, t gửi trước 10 giờ tối ngày 11"}


def answer():
    return {"summary": "Họp ngắn.", "tasks": [
        {"title": "Gửi bảng đối chiếu", "assignee_name": "Vy", "deadline_date": "2026-11-11", "deadline_time": "22:00",
         "deadline_text": "trước 10 giờ tối ngày 11", "confidence": 0.9,
         "evidence": [{"segment_id": "seg_0002", "quote": "t gửi trước 10 giờ tối ngày 11"}]}]}


@pytest.fixture
def fake_apis(monkeypatch):
    calls = {"diar": 0, "clips": 0, "llm": 0}

    def diar(wav, key, model):
        calls["diar"] += 1
        return DIAR

    def clips(wav, cl, key, workers=4, on_clip=None, **kw):
        calls["clips"] += 1
        out = []
        for c in cl:
            out.append({"text": TEXTS[c["start_ms"]]})
            if on_clip:
                on_clip(len(out), len(cl))
        return out

    def llm(system, user, schema, key, model, timeout, thinking, retries):
        calls["llm"] += 1
        raw = {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": json.dumps(answer())}]}}],
               "usageMetadata": {"promptTokenCount": 100}}
        return answer(), raw

    monkeypatch.setattr(deepinfra, "diarize_audio", diar)
    monkeypatch.setattr(deepinfra, "transcribe_clips", clips)
    monkeypatch.setattr(gemini, "generate_json", llm)
    return calls


# ---- input checks ----
def test_check_audio_file(tmp_path):
    with pytest.raises(PipelineError) as e:
        pipeline.check_audio_file(tmp_path / "missing.wav")
    assert e.value.code == "invalid_request"
    (tmp_path / "a.txt").write_text("x")
    with pytest.raises(PipelineError) as e:
        pipeline.check_audio_file(tmp_path / "a.txt")
    assert e.value.code == "unsupported_media_type" and ".m4a" in e.value.details["allowed"]
    big = tmp_path / "big.mp3"
    big.write_bytes(b"0" * (2 * 1024 * 1024))
    with pytest.raises(PipelineError) as e:
        pipeline.check_audio_file(big, max_upload_mb=1)
    assert e.value.code == "file_too_large"
    assert e.value.to_dict() == {"code": "file_too_large", "message": "2 MB > 1 MB", "details": {"max_mb": 1}}


# ---- full flow ----
@needs_ffmpeg
def test_process_meeting_without_voice_samples(meeting, fake_apis, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    events = []
    r = pipeline.process_meeting(meeting, meeting_id="mtg_1", meeting_date="2026-11-09", config=CFG,
                                 on_progress=events.append)
    pipeline.validate_transcript(r.transcript)
    pipeline.validate_tasks(r.tasks, r.transcript)
    assert [s["display_name"] for s in r.transcript["speakers"]] == [None, None]  # no samples -> reviewer names them
    assert [s["text"] for s in r.transcript["segments"]] == [TEXTS[0], TEXTS[5000]]
    t = r.tasks["tasks"][0]
    assert t["assignee"] == {"speaker_id": None, "display_name": "Vy"}  # Vy is not a named speaker yet
    assert t["deadline"] == "2026-11-11T22:00" and r.tasks["summary"] == "Họp ngắn."
    # progress: monotonic, ends at 100, statuses in API order
    ps = [e.progress for e in events]
    assert ps == sorted(ps) and ps[-1] == 100
    statuses = list(dict.fromkeys(e.status for e in events))
    assert statuses == ["diarizing", "transcribing", "summarizing", "done"]
    assert any(e.stage == "transcribing" and e.stage_progress == 100 for e in events)
    assert fake_apis == {"diar": 1, "clips": 1, "llm": 1}
    assert list(tmp_path.iterdir()) == [meeting]  # no workdir -> nothing left on disk (temp folder removed)


@needs_ffmpeg
def test_workdir_and_reuse_raw(meeting, fake_apis, tmp_path, monkeypatch):
    wd = tmp_path / "work"
    pipeline.process_meeting(meeting, meeting_id="mtg_2", meeting_date="2026-11-09", config=CFG, workdir=wd)
    assert {"mtg_2.raw.diarization.json", "mtg_2.raw.turns.json", "mtg_2.llm_raw.json"} <= {p.name for p in wd.iterdir()}
    monkeypatch.setattr(deepinfra, "diarize_audio", lambda *a, **k: pytest.fail("API called"))
    monkeypatch.setattr(deepinfra, "transcribe_clips", lambda *a, **k: pytest.fail("API called"))
    monkeypatch.setattr(gemini, "generate_json", lambda *a, **k: pytest.fail("API called"))
    r = pipeline.process_meeting(meeting, meeting_id="mtg_2", meeting_date="2026-11-09", config=Config(), workdir=wd,
                                 reuse_raw=True)
    assert len(r.tasks["tasks"]) == 1


@needs_ffmpeg
def test_transcribe_and_extract_separately(meeting, fake_apis):
    ev1, ev2 = [], []
    tr = pipeline.transcribe_meeting(meeting, meeting_id="mtg_3", meeting_date="2026-11-09", config=CFG,
                                     on_progress=ev1.append)
    tk = pipeline.extract_tasks(tr.transcript, config=CFG, on_progress=ev2.append)
    assert ev1[-1].progress == 100 and ev1[-1].status == "done" and ev1[0].progress == 0
    assert ev2[0].progress == 0 and ev2[0].status == "summarizing" and ev2[-1].progress == 100
    assert tr.report["params"]["voice_samples"] is False and tk.info["model"] == "test-model"


# ---- error codes ----
@needs_ffmpeg
@pytest.mark.parametrize("target,code", [("diarize_audio", "diarization_failed"), ("transcribe_clips", "asr_failed")])
def test_speech_api_errors_have_contract_codes(meeting, fake_apis, monkeypatch, target, code):
    def boom(*a, **k):
        raise RuntimeError("DeepInfra request failed: HTTP 500")
    monkeypatch.setattr(deepinfra, target, boom)
    with pytest.raises(PipelineError) as e:
        pipeline.process_meeting(meeting, meeting_id="m", meeting_date="2026-11-09", config=CFG)
    assert e.value.code == code and "HTTP 500" in e.value.message


@needs_ffmpeg
def test_llm_error_and_missing_keys(meeting, fake_apis, monkeypatch):
    def overloaded(*a, **k):
        raise gemini.GeminiError("HTTP 503: high demand")
    monkeypatch.setattr(gemini, "generate_json", overloaded)
    with pytest.raises(PipelineError) as e:
        pipeline.process_meeting(meeting, meeting_id="m", meeting_date="2026-11-09",
                                 config=Config(deepinfra_api_key="dk", llm_api_key="lk", llm_fallback_models=["b"]))
    assert e.value.code == "llm_failed" and len(e.value.details["errors"]) == 2  # main + fallback both tried
    with pytest.raises(PipelineError) as e:
        pipeline.process_meeting(meeting, meeting_id="m", meeting_date="2026-11-09", config=Config(llm_api_key="lk"))
    assert e.value.code == "internal_error" and "DEEPINFRA_API_KEY" in e.value.message


@needs_ffmpeg
def test_bad_inputs(tmp_path, fake_apis):
    bad = tmp_path / "corrupt.m4a"
    bad.write_bytes(b"this is not audio")
    for kwargs, code in [({"audio_path": bad, "meeting_id": "m"}, "invalid_request"),
                         ({"audio_path": bad, "meeting_id": "m/../x"}, "invalid_request")]:
        with pytest.raises(PipelineError) as e:
            pipeline.process_meeting(config=CFG, meeting_date="2026-11-09", **kwargs)
        assert e.value.code == code
    with pytest.raises(PipelineError) as e:
        pipeline.extract_tasks({"not": "a transcript"}, config=CFG)
    assert e.value.code == "invalid_request"


@needs_ffmpeg
def test_broken_progress_callback_does_not_break_pipeline(meeting, fake_apis):
    def bad_cb(ev):
        raise ValueError("db down")
    r = pipeline.process_meeting(meeting, meeting_id="m", meeting_date="2026-11-09", config=CFG, on_progress=bad_cb)
    assert r.tasks["tasks"]


# ---- speaker naming by the reviewer ----
def test_rename_speaker_updates_transcript_and_tasks():
    tr = {"speakers": [{"speaker_id": "spk_01", "display_name": None}, {"speaker_id": "spk_02", "display_name": None}]}
    tk = {"tasks": [{"assignee": {"speaker_id": "spk_02", "display_name": None}},
                    {"assignee": {"speaker_id": None, "display_name": "Long"}}]}
    pipeline.rename_speaker(tr, tk, "spk_02", "Vy")
    assert tr["speakers"][1]["display_name"] == "Vy" and tk["tasks"][0]["assignee"]["display_name"] == "Vy"
    assert tk["tasks"][1]["assignee"]["display_name"] == "Long"
    with pytest.raises(PipelineError):
        pipeline.rename_speaker(tr, tk, "spk_99", "X")


# ---- config ----
def test_config_from_env_file(tmp_path, monkeypatch):
    for k in ("DEEPINFRA_API_KEY", "LLM_API_KEY", "GEMINI_API_KEY", "LLM_MODEL", "LLM_FALLBACK_MODELS", "ASR_WORKERS",
              "LLM_THINKING"):
        monkeypatch.delenv(k, raising=False)
    env = tmp_path / ".env"
    env.write_text("DEEPINFRA_API_KEY=abc\nGEMINI_API_KEY='g'\nLLM_FALLBACK_MODELS=a, b\nASR_WORKERS=2\n# comment\n")
    c = Config.from_env(env)
    assert (c.deepinfra_api_key, c.llm_api_key, c.llm_fallback_models, c.asr_workers) == ("abc", "g", ["a", "b"], 2)
    assert c.llm_model == "deepseek-ai/DeepSeek-V4.1-Flash-1017" and c.llm_thinking is None and c.max_upload_mb == 200
