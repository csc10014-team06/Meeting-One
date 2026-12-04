"""PIPELINE=real through the backend: the real ai.pipeline runs (ffmpeg, diarization turns, ASR per turn, prompt,
validation), only the DeepInfra and Gemini HTTP calls are replaced (fixtures of ai/tests). This is the path the fake
adapter cannot cover: participants, voice samples without the [voice] extra, two phases, assignee by display name."""
import sys
import pytest
from fastapi.testclient import TestClient

from ai.tests.test_pipeline_api import fake_apis  # noqa: F401 (fixture)
from backend.app import create_app
from backend.db import models as m
from backend.services.pipeline_adapter import RealAdapter
from backend.tests.conftest import PASSWORD, wav_bytes

A = "/api/v1"


@pytest.fixture
def real_app(settings, monkeypatch, fake_apis):  # noqa: F811
    monkeypatch.setenv("DEEPINFRA_API_KEY", "test-key")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setitem(sys.modules, "speechbrain", None)  # the test must not depend on the optional [voice] extra
    settings.pipeline = "real"
    app = create_app(settings, RealAdapter(settings))
    return app, fake_apis


def _tone_meeting() -> bytes:
    """10 s: 5 s at 200 Hz then 5 s at 400 Hz (the fixture's diarization says speaker_0 then speaker_1)."""
    import io
    import wave
    a, b = wav_bytes(5, 200), wav_bytes(5, 400)
    out = io.BytesIO()
    with wave.open(io.BytesIO(a)) as wa, wave.open(io.BytesIO(b)) as wb, wave.open(out, "wb") as w:
        w.setparams(wa.getparams())
        w.writeframes(wa.readframes(wa.getnframes()) + wb.readframes(wb.getnframes()))
    return out.getvalue()


def test_real_pipeline_two_phases(real_app):
    app, calls = real_app
    with TestClient(app, base_url="http://127.0.0.1:8000") as host:
        host.post(f"{A}/auth/signup", json={"email": "long@b.vn", "password": PASSWORD, "full_name": "Long T", "display_name": "Long"})
        vy = TestClient(app, base_url="http://127.0.0.1:8000")
        vy_id = vy.post(f"{A}/auth/signup", json={"email": "vy@b.vn", "password": PASSWORD, "full_name": "Thái Vy",
                                                  "display_name": "Vy", "nicknames": ["Vy Thái"]}).json()["user_id"]
        # a voice sample exists, but without torch/speechbrain naming is skipped: the host names speakers
        assert vy.post(f"{A}/me/voice-sample", files={"file": ("v.wav", wav_bytes(21), "audio/wav")},
                       data={"consent": "true"}).status_code == 201
        mid = host.post(f"{A}/meetings", files={"file": ("hop.wav", _tone_meeting(), "audio/wav")},
                        data={"participant_ids": str(vy_id), "meeting_date": "2026-11-09"}).json()["meeting_id"]
        app.state.jobs.wait_idle()
        st = host.get(f"{A}/meetings/{mid}/status").json()
        assert st["status"] == "awaiting_speakers", st
        assert calls["diar"] == 1 and calls["clips"] == 1 and calls["llm"] == 0  # extraction waits for checkpoint 1
        tr = host.get(f"{A}/meetings/{mid}/transcript").json()
        assert len(tr["segments"]) == 2 and all(s["display_name"] is None for s in tr["speakers"])

        host.put(f"{A}/meetings/{mid}/speakers/spk_02", json={"user_id": vy_id})
        host.post(f"{A}/meetings/{mid}/speakers/confirm")
        app.state.jobs.wait_idle()
        assert host.get(f"{A}/meetings/{mid}/status").json()["status"] == "done"
        tasks = host.get(f"{A}/meetings/{mid}/tasks").json()
        t = tasks["tasks"][0]
        assert t["assignee"] == {"speaker_id": "spk_02", "display_name": "Vy", "user_id": vy_id, "guest_id": None}
        assert t["deadline"] == "2026-11-11T22:00" and t["status"] == "draft" and tasks["summary"] == "Họp ngắn."
        # the prompt was built from the meeting's participants, not the hard-coded team
        work = app.state.settings.data_dir / "meetings" / mid / "work"
        prompt = next(work.glob("*.prompt.txt")).read_text(encoding="utf-8")
        team = prompt.split("TEAM:\n", 1)[1].split("\n\n", 1)[0]
        assert team == "- Long (also called: Long T)\n- Vy (also called: Vy Thái, Thái Vy)"
        with app.state.db.session() as s:
            assert {r.step for r in s.query(m.PipelineRun).filter_by(meeting_id=mid, ok=1)} == {"speech", "llm"}

        # retry after an LLM failure re-uses the saved raw answers: no new paid calls
        host.post(f"{A}/meetings/{mid}/retry")  # 409: not failed
        assert calls["llm"] == 1
