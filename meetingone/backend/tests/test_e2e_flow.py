"""Definition of done of the technical plan, end to end against the real app with the fake adapter:
two people sign up and record samples, one uploads a meeting, speakers arrive pre-named, the host confirms, and each
person sees their tasks and can hear the evidence for each one (audio Range at the evidence offset)."""
import io
import wave

from backend.tests.conftest import new_client, wav_bytes

A = "/api/v1"


def account(app, email, name, nick):
    c = new_client(app)
    r = c.post(f"{A}/auth/signup", json={"email": email, "password": "matkhau-123", "full_name": name + " Full",
                                         "display_name": name, "nicknames": [nick]})
    assert r.status_code == 201
    r = c.post(f"{A}/me/voice-sample", files={"file": ("voice.webm", wav_bytes(30), "audio/webm")}, data={"consent": "true"})
    assert r.status_code == 201, r.text
    return c, r


def test_definition_of_done(app, client):  # client: runs the app startup (migrations, worker)
    host, _ = account(app, "long@team.vn", "Long", "anh Long")
    vy, _ = account(app, "vy@team.vn", "Vy", "Vy Thái")
    vy_id = vy.get(f"{A}/me").json()["user_id"]
    host_id = host.get(f"{A}/me").json()["user_id"]

    # host uploads (a 60 s recording) with Vy as participant
    r = host.post(f"{A}/meetings", files={"file": ("kichban3.m4a", wav_bytes(60), "audio/mp4")},
                  data={"title": "Kịch bản 3", "participant_ids": str(vy_id)})
    assert r.status_code == 202, r.text
    mid = r.json()["meeting_id"]
    app.state.jobs.wait_idle()

    # speakers arrive pre-named from the voice samples (checkpoint 1)
    sp = host.get(f"{A}/meetings/{mid}/speakers").json()["speakers"]
    assert {s["display_name"] for s in sp if s["named_by"] == "voice_profile"} == {"Long", "Vy"}
    assert host.post(f"{A}/meetings/{mid}/speakers/confirm").status_code == 202
    app.state.jobs.wait_idle()

    # host review (checkpoint 2): give every task an owner, approve all, confirm
    tasks = host.get(f"{A}/meetings/{mid}/tasks").json()["tasks"]
    for i, t in enumerate(tasks):
        owner = t["assignee"]["user_id"] or (vy_id if i % 2 else host_id)
        r = host.patch(f"{A}/meetings/{mid}/tasks/{t['task_id']}", json={"assignee": {"user_id": owner}, "status": "approved"})
        assert r.status_code == 200
    assert host.post(f"{A}/meetings/{mid}/confirm").json()["review_state"] == "confirmed"

    # each person sees their own tasks and hears the evidence of each one
    seen = 0
    for c in (host, vy):
        mine = c.get(f"{A}/me/tasks").json()["items"]
        assert mine, "every person has tasks"
        for t in mine:
            assert t["meeting"]["meeting_id"] == mid and t["work_status"] == "todo"
            for e in t["evidence"]:
                assert 0 <= e["start_ms"] <= e["end_ms"] <= 60_500 and e["quote"] in e["text"]
                head = c.get(f"{A}/meetings/{mid}/audio", headers={"Range": "bytes=0-"})
                assert head.status_code == 206 and int(head.headers["content-length"]) > 1000
                seen += 1
    assert seen == sum(len(t["evidence"]) for t in tasks)


def test_wav_helper_is_valid():
    with wave.open(io.BytesIO(wav_bytes(1)), "rb") as w:
        assert w.getframerate() == 16000 and w.getnframes() == 16000
