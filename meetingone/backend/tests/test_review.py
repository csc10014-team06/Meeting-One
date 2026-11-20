"""Checkpoint 2 and My tasks: list/edit/approve/reject/add tasks, segment edit, confirm rules, read-only, delete."""
import json

import jsonschema
import pytest

from backend.settings import ROOT
from backend.tests.conftest import new_client, signup
from backend.tests.test_meetings_flow import upload, voice

A = "/api/v1"
SCHEMAS = ROOT / "docs" / "schemas"


@pytest.fixture
def done(app, client):
    """A processed meeting in review: host Long + participant Vy (both recognised by voice)."""
    host = client
    signup(host, "host@b.vn", "Long")
    vy = new_client(app)
    vy_user = signup(vy, "vy@b.vn", "Vy")
    voice(host)
    voice(vy)
    mid = upload(host, [vy_user["user_id"]]).json()["meeting_id"]
    app.state.jobs.wait_idle()
    host.post(f"{A}/meetings/{mid}/speakers/confirm")
    app.state.jobs.wait_idle()
    return {"host": host, "vy": vy, "mid": mid, "vy_id": vy_user["user_id"], "app": app}


def tasks(c, mid):
    r = c.get(f"{A}/meetings/{mid}/tasks")
    assert r.status_code == 200, r.text
    return r.json()


def test_tasks_document_follows_the_schemas(done):
    host, mid = done["host"], done["mid"]
    doc = tasks(host, mid)
    jsonschema.validate(doc, json.loads((SCHEMAS / "tasks.schema.json").read_text(encoding="utf-8")))
    tr = host.get(f"{A}/meetings/{mid}/transcript").json()
    jsonschema.validate(tr, json.loads((SCHEMAS / "transcript.schema.json").read_text(encoding="utf-8")))
    seg = {g["segment_id"]: g for g in tr["segments"]}
    for t in doc["tasks"]:
        assert t["status"] == "draft" and t["work_status"] is None and t["evidence"]
        for e in t["evidence"]:  # start/end for the player, quote is an exact substring
            assert e["start_ms"] == seg[e["segment_id"]]["start_ms"] and e["quote"] in seg[e["segment_id"]]["text"]
    assert host.get(f"{A}/meetings/{mid}/summary").json()["summary"]
    assert len(tasks(host, mid)["tasks"]) == len(tasks(done["vy"], mid)["tasks"])  # participants see them, read-only


def test_review_confirm_and_my_tasks(done):
    host, vy, mid, vy_id = done["host"], done["vy"], done["mid"], done["vy_id"]
    doc = tasks(host, mid)
    ids = [t["task_id"] for t in doc["tasks"]]
    assert vy.patch(f"{A}/meetings/{mid}/tasks/{ids[0]}", json={"status": "approved"}).status_code == 403
    assert host.post(f"{A}/meetings/{mid}/confirm").status_code == 409  # drafts left

    # approve the first, reassign it to Vy with a new deadline; reject the rest except one left unassigned
    r = host.patch(f"{A}/meetings/{mid}/tasks/{ids[0]}", json={"status": "approved", "assignee": {"user_id": vy_id},
                                                            "deadline": "2026-11-20T23:59", "title": "Gửi bảng đối chiếu"})
    assert r.status_code == 200 and r.json()["assignee"]["user_id"] == vy_id and r.json()["assignee"]["display_name"] == "Vy"
    assert host.patch(f"{A}/meetings/{mid}/tasks/{ids[0]}", json={"deadline": "20/11"}).status_code == 422
    assert host.patch(f"{A}/meetings/{mid}/tasks/{ids[0]}", json={"confidence": 1}).status_code == 422  # read-only
    for tid in ids[2:]:
        host.patch(f"{A}/meetings/{mid}/tasks/{tid}", json={"status": "rejected"})
    host.patch(f"{A}/meetings/{mid}/tasks/{ids[1]}", json={"status": "approved", "assignee": None})
    r = host.post(f"{A}/meetings/{mid}/confirm")
    assert r.status_code == 409 and r.json()["error"]["details"]["unassigned_task_ids"] == [ids[1]]
    host.patch(f"{A}/meetings/{mid}/tasks/{ids[1]}", json={"assignee": {"user_id": vy_id}})

    # a manual task needs evidence copied exactly from a segment
    tr = host.get(f"{A}/meetings/{mid}/transcript").json()
    g = tr["segments"][0]
    assert host.post(f"{A}/meetings/{mid}/tasks", json={"title": "X", "evidence": []}).status_code == 422
    assert host.post(f"{A}/meetings/{mid}/tasks", json={"title": "X", "evidence": [{"segment_id": g["segment_id"], "quote": "không có"}]}).status_code == 422
    r = host.post(f"{A}/meetings/{mid}/tasks", json={"title": "Đặt phòng họp", "assignee_user_id": vy_id,
                                                     "evidence": [{"segment_id": g["segment_id"]}]})
    assert r.status_code == 201 and r.json()["source"] == "manual" and r.json()["evidence"][0]["quote"] == g["text"]
    manual_id = r.json()["task_id"]

    # segment edit keeps the id; refused while a quote would break
    broken = host.patch(f"{A}/meetings/{mid}/segments/{g['segment_id']}", json={"text": "khác hẳn"})
    assert broken.status_code == 409 and manual_id in broken.json()["error"]["details"]["task_ids"]

    assert vy.post(f"{A}/meetings/{mid}/confirm").status_code == 403
    r = host.post(f"{A}/meetings/{mid}/confirm")
    assert r.status_code == 200 and r.json()["review_state"] == "confirmed" and r.json()["confirmed_at"]
    # read-only after confirm
    assert host.patch(f"{A}/meetings/{mid}/tasks/{ids[0]}", json={"title": "Y"}).status_code == 409
    assert host.put(f"{A}/meetings/{mid}/speakers/spk_01", json={"display_name": "Z"}).status_code == 409

    mine = vy.get(f"{A}/me/tasks").json()["items"]
    assert {t["task_id"] for t in mine} == {ids[0], ids[1], manual_id}
    assert all(t["work_status"] == "todo" and t["meeting"]["meeting_id"] == mid for t in mine)
    assert mine[0]["deadline"] == "2026-11-20T23:59" or mine[0]["deadline"] < "2026-11-20T23:59"  # sorted, nulls last
    assert host.get(f"{A}/me/tasks").json()["items"] == []
    assert host.post(f"{A}/meetings/{mid}/confirm", json={"approve_drafts": True}).status_code == 409  # already confirmed
    assert host.patch(f"{A}/me/tasks/{mid}/{ids[0]}", json={"work_status": "done"}).status_code == 404  # not assignee
    r = vy.patch(f"{A}/me/tasks/{mid}/{ids[0]}", json={"work_status": "in_progress"})
    assert r.status_code == 200 and r.json()["work_status"] == "in_progress"
    assert [t["task_id"] for t in vy.get(f"{A}/me/tasks", params={"status": "in_progress"}).json()["items"]] == [ids[0]]
    assert vy.patch(f"{A}/me/tasks/{mid}/{ids[0]}", json={"work_status": "blocked"}).status_code == 422


def test_tasks_not_ready_before_done(app, client):
    signup(client, "a@b.vn", "An")
    mid = upload(client).json()["meeting_id"]
    app.state.jobs.wait_idle()
    assert client.get(f"{A}/meetings/{mid}/tasks").status_code == 409
    assert client.get(f"{A}/meetings/{mid}/summary").json()["error"]["code"] == "not_ready"


def test_delete_meeting(done):
    host, vy, mid, app = done["host"], done["vy"], done["mid"], done["app"]
    folder = app.state.settings.data_dir / "meetings" / mid
    assert folder.exists()
    assert vy.delete(f"{A}/meetings/{mid}").status_code == 403
    assert host.delete(f"{A}/meetings/{mid}").status_code == 204
    assert not folder.exists()
    assert host.get(f"{A}/meetings/{mid}").status_code == 404


def test_confirm_approves_kept_drafts(done):
    """v2 review (D13): the host removes what is wrong, assigns the rest, and confirming approves the kept drafts."""
    host, vy, mid, vy_id = done["host"], done["vy"], done["mid"], done["vy_id"]
    ids = [t["task_id"] for t in tasks(host, mid)["tasks"]]
    host.patch(f"{A}/meetings/{mid}/tasks/{ids[0]}", json={"status": "rejected"})
    for tid in ids[1:]:
        host.patch(f"{A}/meetings/{mid}/tasks/{tid}", json={"assignee": None})
    r = host.post(f"{A}/meetings/{mid}/confirm", json={"approve_drafts": True})
    assert r.status_code == 409 and r.json()["error"]["details"]["draft_task_ids"] == []
    assert r.json()["error"]["details"]["unassigned_task_ids"] == ids[1:]
    for tid in ids[1:]:
        host.patch(f"{A}/meetings/{mid}/tasks/{tid}", json={"assignee": {"user_id": vy_id}})
    assert vy.post(f"{A}/meetings/{mid}/confirm", json={"approve_drafts": True}).status_code == 403
    assert host.post(f"{A}/meetings/{mid}/confirm", json={"unknown": 1}).status_code == 422
    r = host.post(f"{A}/meetings/{mid}/confirm", json={"approve_drafts": True})
    assert r.status_code == 200 and r.json()["review_state"] == "confirmed"
    after = {t["task_id"]: t for t in tasks(host, mid)["tasks"]}
    assert after[ids[0]]["status"] == "rejected" and after[ids[0]]["work_status"] is None
    assert all(after[t]["status"] == "approved" and after[t]["work_status"] == "todo" for t in ids[1:])
    assert {t["task_id"] for t in vy.get(f"{A}/me/tasks").json()["items"]} == set(ids[1:])
