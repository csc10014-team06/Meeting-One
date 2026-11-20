"""Upload -> speech job -> awaiting_speakers -> name speakers -> confirm -> llm job -> done (fake adapter).
Permissions (host / participant / stranger), audio Range, failure + retry, restart recovery."""
import pytest

from backend.app import create_app
from backend.db import models as m
from backend.services.pipeline_adapter import FakeAdapter
from backend.tests.conftest import new_client, signup, wav_bytes

A = "/api/v1"


def voice(c):
    assert c.post(f"{A}/me/voice-sample", files={"file": ("v.wav", wav_bytes(21), "audio/wav")},
                  data={"consent": "true"}).status_code == 201


def upload(c, participant_ids=(), seconds=6, name="hop.wav", data=None):
    return c.post(f"{A}/meetings", files={"file": (name, data if data is not None else wav_bytes(seconds), "audio/wav")},
                  data={"title": "Họp tuần 3", "meeting_date": "2026-11-16",
                        "participant_ids": ",".join(str(i) for i in participant_ids)})


@pytest.fixture
def people(app, client):
    host = client
    h = signup(host, "host@b.vn", "Long")
    vy_c = new_client(app)
    vy = signup(vy_c, "vy@b.vn", "Vy", ["Vy Thái"])
    stranger = new_client(app)
    signup(stranger, "x@b.vn", "Xa")
    voice(host)
    voice(vy_c)
    return {"host": host, "vy": vy_c, "stranger": stranger, "h": h, "vy_user": vy}


def test_upload_validation(client):
    signup(client, "a@b.vn", "An")
    r = client.post(f"{A}/meetings", files={"file": ("notes.txt", b"abc", "text/plain")})
    assert r.status_code == 415 and r.json()["error"]["code"] == "unsupported_media_type"
    assert upload(client, data=b"").status_code == 422
    assert upload(client, participant_ids=[999]).status_code == 422
    client.app.state.settings.max_upload_mb = 0
    r = upload(client)
    assert r.status_code == 413 and r.json()["error"]["code"] == "file_too_large"
    assert not list((client.app.state.settings.data_dir / "meetings").glob("*/original.*"))


def test_two_phase_flow(app, people):
    host, vy = people["host"], people["vy"]
    r = upload(host, [people["vy_user"]["user_id"]])
    assert r.status_code == 202, r.text
    mt = r.json()
    mid = mt["meeting_id"]
    assert mid.startswith("mtg_") and len(mid) == 16 and mt["my_role"] == "host"
    assert [p["display_name"] for p in mt["participants"]] == ["Long", "Vy"]
    app.state.jobs.wait_idle()

    st = host.get(f"{A}/meetings/{mid}/status").json()
    assert st["status"] == "awaiting_speakers" and st["review_state"] == "naming_speakers" and st["progress"] == 75
    sp = host.get(f"{A}/meetings/{mid}/speakers").json()["speakers"]
    # fake voice matching: participants with a sample name the first speakers, linked to their accounts
    assert [(s["display_name"], s["user_id"] is not None, s["named_by"]) for s in sp[:3]] == \
        [("Long", True, "voice_profile"), ("Vy", True, "voice_profile"), (None, False, None)]
    assert sp[0]["match_score"] and sp[0]["sample_segment"]["text"]
    tr = host.get(f"{A}/meetings/{mid}/transcript").json()
    assert tr["format_version"] == "1.0.0" and tr["segments"][-1]["end_ms"] <= 6000  # scaled to the real audio

    # participants can see but not name; strangers get 404
    assert vy.get(f"{A}/meetings/{mid}/transcript").status_code == 200
    assert vy.put(f"{A}/meetings/{mid}/speakers/spk_03", json={"display_name": "Khách"}).status_code == 403
    assert people["stranger"].get(f"{A}/meetings/{mid}").status_code == 404
    assert people["stranger"].get(f"{A}/meetings/{mid}/audio").status_code == 404
    assert [x["meeting_id"] for x in vy.get(f"{A}/meetings").json()["items"]] == [mid]
    assert people["stranger"].get(f"{A}/meetings").json()["total"] == 0

    # host names speakers: a participant account, a free-text guest, a non-participant is refused
    r = host.put(f"{A}/meetings/{mid}/speakers/spk_03", json={"user_id": people["vy_user"]["user_id"]})
    assert r.status_code == 200 and r.json()["display_name"] == "Vy" and r.json()["named_by"] == "reviewer"
    assert host.put(f"{A}/meetings/{mid}/speakers/spk_04", json={"display_name": "Khách mời"}).json()["user_id"] is None
    assert host.put(f"{A}/meetings/{mid}/speakers/spk_05", json={"user_id": 9999}).status_code == 422
    assert host.post(f"{A}/meetings/{mid}/speakers/confirm").status_code == 202
    app.state.jobs.wait_idle()

    st = host.get(f"{A}/meetings/{mid}/status").json()
    assert st["status"] == "done" and st["progress"] == 100 and st["review_state"] == "in_review"
    # the fake pipeline made this content: the UI must say it is sample data, not this audio
    assert host.get(f"{A}/meetings/{mid}").json()["simulated"] is True
    assert host.post(f"{A}/meetings/{mid}/speakers/confirm").status_code == 409
    with app.state.db.session() as s:
        tasks = s.query(m.Task).filter_by(meeting_id=mid).all()
        assert tasks and all(t.review_status == "draft" for t in tasks)  # rule 1
        by_speaker = {t.assignee_speaker_id: t for t in tasks}
        assert by_speaker["spk_03"].assignee_user_id == people["vy_user"]["user_id"]
        assert s.query(m.PipelineRun).filter_by(meeting_id=mid, ok=1).count() == 2


def test_audio_range(app, people):
    host = people["host"]
    mid = upload(host).json()["meeting_id"]
    app.state.jobs.wait_idle()
    full = host.get(f"{A}/meetings/{mid}/audio")
    assert full.status_code == 200 and full.headers["content-type"] == "audio/mp4"
    assert full.headers.get("accept-ranges") == "bytes"
    part = host.get(f"{A}/meetings/{mid}/audio", headers={"Range": "bytes=100-"})
    assert part.status_code == 206
    assert part.headers["content-range"].startswith("bytes 100-") and len(part.content) == len(full.content) - 100
    assert host.get(f"{A}/meetings/{mid}").json()["audio"]["duration_ms"] in range(5800, 6300)


def test_failure_and_retry(app, people):
    app.state.adapter.fail = "llm"
    host = people["host"]
    mid = upload(host).json()["meeting_id"]
    app.state.jobs.wait_idle()
    assert people["vy"].post(f"{A}/meetings/{mid}/retry").status_code == 404  # not a participant
    host.post(f"{A}/meetings/{mid}/speakers/confirm")
    app.state.jobs.wait_idle()
    st = host.get(f"{A}/meetings/{mid}/status").json()
    assert st["status"] == "failed" and st["error"]["code"] == "llm_failed"
    r = host.post(f"{A}/meetings/{mid}/retry")
    assert r.status_code == 202 and r.json()["status"] == "summarizing"
    app.state.jobs.wait_idle()
    assert host.get(f"{A}/meetings/{mid}/status").json()["status"] == "done"
    assert host.post(f"{A}/meetings/{mid}/retry").status_code == 409


def test_corrupt_audio_fails_with_invalid_request(app, people):
    host = people["host"]
    mid = upload(host, data=b"not really audio at all").json()["meeting_id"]
    app.state.jobs.wait_idle()
    st = host.get(f"{A}/meetings/{mid}/status").json()
    assert st["status"] == "failed" and st["error"]["code"] == "invalid_request"


def test_restart_recovery(settings, client):
    signup(client, "a@b.vn", "An")
    with client.app.state.db.session() as s:
        s.add(m.Meeting(meeting_id="mtg_stuck", meeting_date="2026-11-16", audio_path="x", status="transcribing",
                        host_user_id=1, participants=[m.Participant(user_id=1, role="host")]))
    from fastapi.testclient import TestClient
    with TestClient(create_app(settings, FakeAdapter(delay=0)), base_url="http://127.0.0.1:8000") as c2:
        c2.post(f"{A}/auth/login", json={"email": "a@b.vn", "password": "matkhau-123"})
        st = c2.get(f"{A}/meetings/mtg_stuck/status").json()
        assert st["status"] == "failed" and st["error"]["code"] == "processing_failed"
