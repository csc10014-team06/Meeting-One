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
        by_speaker = {a.speaker_id: a for t in tasks for a in t.assignees}
        assert by_speaker["spk_03"].user_id == people["vy_user"]["user_id"]
        assert all(len(t.assignees) <= 1 for t in tasks)  # the AI gives 0 or 1 assignee (D17)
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


def upload_with_guests(c, guest_names, participant_ids=()):
    data = {"title": "Họp có khách", "meeting_date": "2026-11-16",
            "participant_ids": ",".join(str(i) for i in participant_ids)}
    return c.post(f"{A}/meetings", files={"file": ("hop.wav", wav_bytes(6), "audio/wav")},
                  data={**data, "guest_names": list(guest_names)})


def test_guests_at_upload_and_name_rules(app, people):
    """D16: guests are names only; unique in the meeting against participants' names, nicknames, full names."""
    host, vy_id = people["host"], people["vy_user"]["user_id"]
    r = upload_with_guests(host, ["  Cô   Hoa ", "Anh Tú", ""], [vy_id])
    assert r.status_code == 202, r.text
    mt = r.json()
    assert [g["display_name"] for g in mt["guests"]] == ["Cô Hoa", "Anh Tú"] and all(g["guest_id"] for g in mt["guests"])
    # Vietnamese case-insensitive: Vy's nickname "Vy Thái", the host's display name, Vy's full name, each other
    for bad in (["VY THÁI"], ["long"], ["vy full"], ["Khách", "khách"], ["x" * 61], [f"K{i}" for i in range(21)]):
        r = upload_with_guests(host, bad, [vy_id])
        assert r.status_code == 422 and r.json()["error"]["details"]["field"] == "guest_names", bad
    # N.Nhật and M.Nhật are different names
    nn = new_client(app)
    nn_id = signup(nn, "nn@b.vn", "N.Nhật")["user_id"]
    assert upload_with_guests(host, ["M.Nhật"], [nn_id]).status_code == 202
    assert upload_with_guests(host, ["n.nhật"], [nn_id]).status_code == 422
    app.state.jobs.wait_idle()


def test_guest_endpoints_and_no_access(app, people):
    host, vy, stranger = people["host"], people["vy"], people["stranger"]
    mid = upload_with_guests(host, ["Cô Hoa"], [people["vy_user"]["user_id"]]).json()["meeting_id"]
    app.state.jobs.wait_idle()
    assert vy.post(f"{A}/meetings/{mid}/guests", json={"display_name": "Tú"}).status_code == 403
    assert stranger.post(f"{A}/meetings/{mid}/guests", json={"display_name": "Tú"}).status_code == 404
    assert host.post(f"{A}/meetings/{mid}/guests", json={"display_name": "cô hoa"}).status_code == 422
    assert host.post(f"{A}/meetings/{mid}/guests", json={"display_name": "vy"}).status_code == 422
    assert host.post(f"{A}/meetings/{mid}/guests", json={"display_name": "  "}).status_code == 422
    assert host.post(f"{A}/meetings/{mid}/guests", json={"display_name": "Tú", "x": 1}).status_code == 422
    # a guest named like a signed-up stranger gives that account no access (names are never matched to accounts)
    r = host.post(f"{A}/meetings/{mid}/guests", json={"display_name": "Xa"})
    assert r.status_code == 201 and [g["display_name"] for g in r.json()["guests"]] == ["Cô Hoa", "Xa"]
    assert stranger.get(f"{A}/meetings/{mid}").status_code == 404
    assert stranger.get(f"{A}/meetings").json()["total"] == 0
    assert stranger.get(f"{A}/me/tasks").json()["items"] == []
    gid = {g["display_name"]: g["guest_id"] for g in r.json()["guests"]}

    # the pipeline gets guests as participants without a voice sample
    with app.state.db.session() as s:
        from backend.db import repo
        people_in = repo.pipeline_participants(s, s.get(m.Meeting, mid))
    assert {"display_name": "Cô Hoa", "aliases": [], "sample_paths": []} in people_in

    # a guest that names a speaker cannot be removed; renaming the speaker frees it
    r = host.put(f"{A}/meetings/{mid}/speakers/spk_03", json={"guest_id": gid["Cô Hoa"]})
    assert r.status_code == 200 and r.json()["display_name"] == "Cô Hoa" and r.json()["guest_id"] == gid["Cô Hoa"]
    assert r.json()["user_id"] is None
    assert host.put(f"{A}/meetings/{mid}/speakers/spk_03",
                    json={"guest_id": gid["Cô Hoa"], "user_id": people["h"]["user_id"]}).status_code == 422
    assert host.put(f"{A}/meetings/{mid}/speakers/spk_04", json={"guest_id": 9999}).status_code == 422
    r = host.delete(f"{A}/meetings/{mid}/guests/{gid['Cô Hoa']}")
    assert r.status_code == 409 and r.json()["error"]["details"] == {"task_ids": [], "speaker_ids": ["spk_03"]}
    assert host.put(f"{A}/meetings/{mid}/speakers/spk_03", json={"display_name": "Ai đó"}).json()["guest_id"] is None
    assert vy.delete(f"{A}/meetings/{mid}/guests/{gid['Cô Hoa']}").status_code == 403
    assert host.delete(f"{A}/meetings/{mid}/guests/{gid['Cô Hoa']}").status_code == 204
    assert host.delete(f"{A}/meetings/{mid}/guests/{gid['Cô Hoa']}").status_code == 404
    assert [g["display_name"] for g in host.get(f"{A}/meetings/{mid}").json()["guests"]] == ["Xa"]

    # read-only after confirm
    host.post(f"{A}/meetings/{mid}/speakers/confirm")
    app.state.jobs.wait_idle()
    for t in host.get(f"{A}/meetings/{mid}/tasks").json()["tasks"]:
        host.patch(f"{A}/meetings/{mid}/tasks/{t['task_id']}", json={"assignee": {"guest_id": gid["Xa"]}})
    assert host.post(f"{A}/meetings/{mid}/confirm", json={"approve_drafts": True}).status_code == 200
    assert host.post(f"{A}/meetings/{mid}/guests", json={"display_name": "Tú"}).status_code == 409
    assert host.delete(f"{A}/meetings/{mid}/guests/{gid['Xa']}").status_code == 409


def test_guest_names_unicode_rules(app, people):
    """Names are stored NFC; a decomposed (NFD) spelling clashes with the precomposed one; zero-width / bidi
    characters or a name without a letter or digit -> 422."""
    import unicodedata
    host, vy_id = people["host"], people["vy_user"]["user_id"]
    for bad in (["Cô\u200bHoa"], ["\u200b"], ["\u202eHoa"], ["..."], ["Hoa", unicodedata.normalize("NFD", "hoa")]):
        r = upload_with_guests(host, bad, [vy_id])
        assert r.status_code == 422 and r.json()["error"]["details"]["field"] == "guest_names", bad
    nfd_vy = unicodedata.normalize("NFD", "VY THÁI")  # Vy's nickname, decomposed
    assert upload_with_guests(host, [nfd_vy], [vy_id]).status_code == 422
    r = upload_with_guests(host, [unicodedata.normalize("NFD", "Cô Hoa")], [vy_id])
    assert r.status_code == 202
    mid = r.json()["meeting_id"]
    assert r.json()["guests"][0]["display_name"] == unicodedata.normalize("NFC", "Cô Hoa")
    app.state.jobs.wait_idle()

    def add(name):
        return host.post(f"{A}/meetings/{mid}/guests", json={"display_name": name})
    for bad in ("Tú\u200b", "\u200b", "\u2067Tú", "-- --"):
        r = add(bad)
        assert r.status_code == 422 and r.json()["error"]["details"]["field"] == "display_name", bad
    r = add(unicodedata.normalize("NFD", "cô hoa"))
    assert r.status_code == 422 and r.json()["error"]["details"] == {"field": "display_name", "name": "cô hoa"}
    r = add(unicodedata.normalize("NFD", "Anh Tú"))
    assert r.status_code == 201 and r.json()["guests"][-1]["display_name"] == "Anh Tú"

    # free-text speaker names follow the same rules
    r = host.put(f"{A}/meetings/{mid}/speakers/spk_03", json={"display_name": "Ai\u200bđó"})
    assert r.status_code == 422 and r.json()["error"]["details"] == {"field": "display_name"}
    assert host.put(f"{A}/meetings/{mid}/speakers/spk_03", json={"display_name": "\u200b"}).status_code == 422
    r = host.put(f"{A}/meetings/{mid}/speakers/spk_03", json={"display_name": unicodedata.normalize("NFD", " Ai   đó ")})
    assert r.status_code == 200 and r.json()["display_name"] == "Ai đó"


def test_guest_limit_via_endpoint(app, people):
    host = people["host"]
    r = upload_with_guests(host, [f"Khách {i}" for i in range(20)])
    assert r.status_code == 202 and len(r.json()["guests"]) == 20
    mid = r.json()["meeting_id"]
    app.state.jobs.wait_idle()
    r = host.post(f"{A}/meetings/{mid}/guests", json={"display_name": "Khách 21"})
    assert r.status_code == 422 and r.json()["error"]["details"] == {"field": "display_name"}


def test_participant_renamed_to_a_guest_name_wins(app, people):
    """A participant renamed later to a guest's name: the pipeline gets the name once, and the name means the person."""
    from backend.db import repo
    host, vy_id = people["host"], people["vy_user"]["user_id"]
    mid = upload_with_guests(host, ["Cô Hoa"], [vy_id]).json()["meeting_id"]
    app.state.jobs.wait_idle()
    with app.state.db.session() as s:
        s.get(m.User, vy_id).display_name = "cô hoa"
        s.flush()
        mt = s.get(m.Meeting, mid)
        names = [repo.norm_name(p["display_name"]) for p in repo.pipeline_participants(s, mt)]
        assert names.count("cô hoa") == 1
        assert repo.guest_by_name(mt, "Cô Hoa") is None
        assert repo.participant_by_name(s, mt, "CÔ HOA").user_id == vy_id
        s.rollback()
